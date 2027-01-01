# Proposal

## Why

Los grupos de la fase 2 tienen un nombre sacado de carpetas y ficheros (`Bola de Drac Z`,
`dragonball HD`), no una serie identificada. Para generar una librería que Jellyfin entienda hay
que saber qué obra es cada grupo en TMDB o TheTVDB, con qué orden de episodios, y a qué episodio
corresponde cada fichero. Ver PLAN §7.5 y §7.6.

## What Changes

- Clientes de TMDB (v3) y TheTVDB (v4) con las claves del usuario, límite de ritmo por proveedor,
  reintentos y caché en `cache.db`. Las claves nunca se guardan en la caché ni se registran.
- Identificación automática por grupo: búsqueda en los idiomas configurados, puntuación por
  similitud de título (títulos alternativos incluidos), año y número de episodios. Por encima del
  umbral se identifica; por debajo se crea una propuesta para revisar.
- Las variantes hermanas (misma clave de serie) comparten identificación.
- Identificación manual (buscar y fijar proveedor, ID y orden) y aceptación o rechazo de propuestas.
- Catálogo de episodios por serie y orden (emisión, DVD, absoluto, grupo de episodios de TMDB).
- Mapeo de ficheros a episodios: por número, por absoluto, por título; mapeo manual que nunca se
  pisa.
- Matriz episodios × variantes con estados `present`, `missing`, `duplicate`, `conflict`, `low`.
- Jellyfin en solo lectura como pista: importación del JSON de `/Items` descargado por cualquier
  usuario desde su navegador, o consulta directa con URL y token. Sus IDs son candidatos con
  ventaja, no verdades.
- Páginas: identificación en el detalle de la serie, matriz, propuestas y Jellyfin en Fuentes.

Fuera de alcance: plan y escritura en disco (fases 4 y 5).

Decisiones nuevas: D-029, D-030, D-031, D-032, D-033.

## Capabilities

### New Capabilities
- `metadata-identification`: proveedores, caché, identificación automática, manual y propuestas.
- `episode-mapping`: catálogo de episodios, mapeo de ficheros y matriz.
- `jellyfin-hints`: importación y consulta de Jellyfin en solo lectura.

### Modified Capabilities

Ninguna.

## Impact

- Código: `services/metadata/` (http, tmdb, tvdb, jellyfin), `services/identify.py`,
  `services/mapping.py`, `services/proposals.py`, rutas en `api/`, migración 4 de `library.db`,
  páginas en el frontend.
- Red: solo salida HTTPS a TMDB/TVDB y HTTP de lectura a Jellyfin, si se configuran.
- Disco: no accede a las raíces. No usa el FS Guard.
- Dependencias: `httpx` pasa a ser de ejecución; se añade `rapidfuzz`.
