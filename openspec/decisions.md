# Registro de decisiones

Índice de todas las decisiones del proyecto. El detalle (contexto, alternativas,
consecuencias) vive en el `design.md` del cambio que la introdujo.

## Reglas

- IDs globales y correlativos: `D-001`, `D-002`, …
- Una decisión **aceptada no se edita ni se borra**. Para cambiarla se crea una
  nueva que la reemplaza; la antigua pasa a `reemplazada por D-XXX`.
- La columna *Cambio* apunta a `openspec/changes/<cambio>/design.md` mientras el
  cambio está en curso, y a `openspec/changes/archive/<fecha>-<cambio>/design.md`
  cuando se archiva.
- Fecha = día en que se acordó (no el día en que se escribió el código).

Estados: `propuesta` · `aceptada` · `reemplazada por D-XXX` · `retirada`

## Índice

| ID | Fecha | Decisión | Estado | Cambio |
|---|---|---|---|---|
| D-001 | 2026-12-31 | Los originales nunca se mueven, renombran ni borran; la librería ordenada es paralela y hecha con hardlinks | reemplazada por D-017 | add-foundations |
| D-002 | 2026-12-31 | Fase inicial: cada variante (HD, SD, Kai…) en su propia carpeta de serie; fusionar como versiones de Jellyfin queda para más adelante | aceptada | add-foundations |
| D-003 | 2026-12-31 | Herramienta propia (Docker + GUI web) en vez de FileBot / tinyMediaManager | aceptada | add-foundations |
| D-004 | 2026-12-31 | Desarrollo y pruebas solo con árboles sintéticos; nunca contra carpetas reales ni el NAS | aceptada | add-foundations |
| D-005 | 2026-12-31 | Solo lectura por defecto; escribir exige montaje rw + modo escritura + confirmación del plan | aceptada | add-foundations |
| D-006 | 2026-12-31 | Sonarr no gestiona la librería ordenada | aceptada | add-foundations |
| D-007 | 2026-12-31 | Stack: Python 3.14 + FastAPI en un único proceso; React + TypeScript + Vite | aceptada | add-foundations |
| D-008 | 2026-12-31 | SQLite en WAL con un único hilo escritor por fichero y conexiones de lectura propias | aceptada | add-foundations |
| D-009 | 2026-12-31 | Tres bases de datos separadas: library.db, cache.db, journal.db (+ espejo JSONL del journal) | aceptada | add-foundations |
| D-010 | 2026-12-31 | Escrituras con BEGIN IMMEDIATE, por lotes cortos y sin E/S dentro de la transacción | aceptada | add-foundations |
| D-011 | 2026-12-31 | Las BD viven en /config, mapeado a un pool/caché local (no /mnt/user ni red) | aceptada | add-foundations |
| D-012 | 2026-12-31 | Origen y destino deben estar dentro del mismo bind mount del contenedor | reemplazada por D-018 | add-foundations |
| D-013 | 2026-12-31 | Modo inventario: importar un TSV generado con `find` sin montar nada | aceptada | add-foundations |
| D-014 | 2026-12-31 | Metadatos: TMDB y TheTVDB con claves del usuario; Jellyfin solo en lectura | aceptada | add-foundations |
| D-015 | 2026-12-31 | Nombre provisional del proyecto y del contenedor: `nas-sort` | aceptada | add-foundations |
| D-016 | 2026-12-31 | Decisiones registradas con OpenSpec: `design.md` de cada cambio + este índice | aceptada | add-foundations |
| D-017 | 2027-01-01 | Los originales nunca se mueven, renombran, modifican ni borran; la librería paralela vive en un SSD/pool y sus vídeos son symlinks absolutos a las rutas de share (`/mnt/user/…`); subtítulos y NFO son ficheros reales en el SSD. Reemplaza D-001 | aceptada | add-foundations |
| D-018 | 2027-01-01 | Los originales se montan siempre en solo lectura, también al aplicar; el destino es un montaje aparte en lectura-escritura. Aplicar se niega si algún origen es escribible. Reemplaza D-012 | sustituida por D-047 (solo en modo reorganize) | add-foundations |
| D-019 | 2027-01-01 | Los originales se montan en nas-sort y en Jellyfin en la misma ruta absoluta que en el host, para que los symlinks resuelvan igual en todas partes | aceptada | add-foundations |
| D-020 | 2027-01-01 | Hardlinks fuera de la primera versión; el FS Guard trabaja solo con symlinks, copias de ficheros pequeños y NFO | aceptada | add-foundations |
| D-021 | 2027-01-01 | Servidor MCP (fase 7) para que una IA lea y proponga cambios; nunca aplica ni deshace; las propuestas esperan aceptación humana en la UI | sustituida por D-046 | add-foundations |
| D-022 | 2027-01-01 | Reglas y memoria del proyecto en el repo (`AGENTS.md`, importado por `CLAUDE.md`), para cualquier persona o IA que colabore por git | aceptada | add-foundations |
| D-023 | 2027-01-01 | El escaneo solo lee metadatos (`scandir`/`lstat`), nunca abre ficheros ni sigue enlaces de carpeta | aceptada | add-library-inventory |
| D-024 | 2027-01-01 | Las raíces importadas de un inventario TSV son de solo consulta: no se escanean ni sirven para aplicar | aceptada | add-library-inventory |
| D-025 | 2027-01-01 | Escaneo en lotes de 1000 filas y tabla `dirs` de resumen reconstruida al final de cada escaneo | aceptada | add-library-inventory |
| D-026 | 2027-01-01 | Parser de nombres propio con reglas priorizadas y versionadas (`PARSER_VERSION`) en lugar de guessit | aceptada | add-media-parsing |
| D-027 | 2027-01-01 | Agrupación determinista por clave natural; las correcciones del usuario quedan fijadas (`pinned`/`edited`) y sobreviven a reanálisis | aceptada | add-media-parsing |
| D-028 | 2027-01-01 | Los vídeos sin episodio son películas y forman grupos propios por título y año | aceptada | add-media-parsing |
| D-029 | 2027-01-01 | Cliente HTTP síncrono en el hilo del trabajo, caché en `cache.db` sin claves, límite de ritmo por proveedor y reintentos en 429/5xx | aceptada | add-metadata-identification |
| D-030 | 2027-01-01 | Jellyfin es una pista con ventaja fija, no la verdad; se acepta el JSON de `/Items` descargado por cualquier usuario | aceptada | add-metadata-identification |
| D-031 | 2027-01-01 | Las variantes hermanas comparten identificación; el catálogo de episodios vive en `library.db` | aceptada | add-metadata-identification |
| D-032 | 2027-01-01 | Orden de episodios por serie (emisión, DVD, absoluto, grupo de TMDB); mapeo por número, absoluto y título; el manual nunca se pisa | aceptada | add-metadata-identification |
| D-033 | 2027-01-01 | Por debajo del umbral o sin margen, propuesta para revisar en vez de identificación | aceptada | add-metadata-identification |
| D-034 | 2027-01-01 | Nombres al estilo Jellyfin con `[tmdbid-N]`/`[tvdbid-N]` en la carpeta; sufijo de variante solo si hay más de una | aceptada | add-organization-plan |
| D-035 | 2027-01-01 | Saneado de nombres y límites por bytes (255 por nombre, 4096 por ruta) | aceptada | add-organization-plan |
| D-036 | 2027-01-01 | Plan determinista con hash; las colisiones bloquean el plan | aceptada | add-organization-plan |
| D-037 | 2027-01-01 | Aplicar sobre el FS Guard y el journal en lotes durables de 100 (`pending` con fsync antes de tocar el disco), con verificación, original cambiado y ENOSPC | aceptada | add-link-execution |
| D-038 | 2027-01-01 | Deshacer y reparar solo lo que sigue siendo nuestro (mismo objetivo, mismo hash, carpeta vacía); reparar es una ejecución más | aceptada | add-link-execution |
| D-039 | 2027-01-01 | Recuperación al arrancar mirando el disco, sin repetir nada; las ejecuciones en marcha pasan a `interrupted` | aceptada | add-link-execution |
| D-040 | 2027-01-01 | `ffprobe` bajo demanda (serie u origen), sin shell ni transacción abierta, en caché por tamaño y mtime | aceptada | add-version-merging |
| D-041 | 2027-01-01 | Etiqueta de calidad por resolución con anchura para panorámicos; mejor versión = más resolución y luego más tasa de bits | aceptada | add-version-merging |
| D-042 | 2027-01-01 | Layout `versions` solo dentro de una misma identificación, con `SxxEyy - <etiqueta>` sin colisiones | aceptada | add-version-merging |
| D-043 | 2027-01-01 | MCP propio (JSON-RPC 2.0 por `POST /mcp`, sin sesiones ni dependencias nuevas); el paquete solo importa servicios | aceptada | add-mcp-server |
| D-044 | 2027-01-01 | MCP con token Bearer obligatorio; sin `mcp_token` está apagado; `Origin` de otro host rechazado | aceptada | add-mcp-server |
| D-045 | 2027-01-01 | Lista cerrada de herramientas: leer y proponer (autor `ai`, pendiente); aceptar lo hace el usuario con autor `user` | sustituida por D-046 | add-mcp-server |
| D-046 | 2027-01-01 | Niveles de permisos del MCP: leer y proponer siempre; trabajos y decidir propuestas con `mcp_allow_jobs`; aplicar, deshacer y reparar con `mcp_allow_apply` (mismas comprobaciones que la UI); todo con autor `ai` | aceptada | add-mcp-actions |
| D-047 | 2027-01-01 | Modo `reorganize` (origen montado rw): el único en que el FS Guard escribe en los originales, y solo con `mkdir_source`, `rename_source` (sin sobrescribir, misma raíz), `rmdir_empty_source` y `relink_own_symlink`. Por MCP necesita `mcp_allow_reorganize`. Sustituye D-018 solo en ese modo | aceptada | add-source-reorganization |
| D-048 | 2027-01-01 | Reorganizar = llevar cada original a la ruta de su enlace bajo `<raíz>/<subcarpeta>`, con `rename` en la misma raíz; conflictos bloquean; `EXDEV` para sin copiar; confirmación = número de movimientos | aceptada | add-source-reorganization |
| D-049 | 2027-01-01 | Los enlaces (journal) y la BD (mismo `id`, nuevo `relpath`) siguen a los ficheros; deshacer devuelve todo; la recuperación mira el disco | aceptada | add-source-reorganization |
| D-050 | 2027-01-01 | Web (`docs/site`) y documentación MkDocs (`docs/wiki`) en GitHub Pages, construidas con `docs/build.py --strict` y publicadas solo con tags `v*.*.*` desde `release.yml` | aceptada | add-docs-site |
| D-051 | 2027-01-01 | Comprobación de enlaces programada: `link_check_auto` (apagada por defecto) y `link_check_cron` (cron de 5 campos, hora del contenedor); lanza `link_check` con autor `auto`, salta si ya hay una, no recupera horas perdidas, solo comprueba y avisa en la cabecera | aceptada | add-link-check-schedule |
| D-052 | 2027-01-01 | Número inicial por consenso de carpeta (≥ 3 vídeos, ≥ 80 % de números iniciales distintos) para las lecturas de número suelto; los sufijos de copia ` (N)` y `_N` no cuentan si queda otro número | aceptada | fix-organized-library-analysis |
| D-053 | 2027-01-01 | Un número con `.5` es un especial sin número (temporada 0, regla `decimal`), a mapear por título o a mano | aceptada | fix-organized-library-analysis |
| D-054 | 2027-01-01 | Extras de Jellyfin (carpetas `Extras`, `Featurettes`, `Trailers`… y `NCOP`/`NCED`/`Creditless`): rol `extra` en el grupo de su serie, sin identificar ni mapear, enlazados en `extras/` con su nombre; `Extras` deja de ser la temporada 0. Acota D-028 | aceptada | fix-organized-library-analysis |
| D-055 | 2027-01-01 | La separación por título solo mira los vídeos sueltos de la carpeta; los de sus subcarpetas de temporada y especiales son de la serie de la carpeta | aceptada | fix-organized-library-analysis |
| D-056 | 2027-01-01 | Dos carpetas con la misma temporada en una serie: la que lleva etiquetas aporta una variante; una temporada sola con etiquetas no | aceptada | fix-organized-library-analysis |
| D-057 | 2027-01-01 | Propuestas de raíces leídas de `/proc/mounts` (sin montajes del sistema ni `/config` ni las registradas; `ro` → originales, `rw` → librería ordenada, aviso de solape); nunca se registran solas | aceptada | add-mount-suggestions |
| D-058 | 2027-01-01 | Bibliotecas de destino como reglas ordenadas (`libraries`: carpeta relativa, tipo y condiciones y: origen, resolución, anime, etiqueta de variante) en la única raíz de destino; gana la primera, `Series` y `Movies` son las finales implícitas; carpetas de tipos distintos no pueden contenerse. Amplía D-034 | aceptada | add-destination-libraries |
| D-059 | 2027-01-01 | Resolución de un grupo: la mayoritaria de sus vídeos, medida con ffprobe o, si no, por etiqueta; bandas `sd` < 720, `hd` 720–1080, `4k` ≥ 1440 (la anchura cubre los panorámicos); `versions` solo junta variantes de la misma biblioteca | aceptada | add-destination-libraries |
| D-060 | 2027-01-01 | Anime según el proveedor: TMDB género 16 e idioma original `ja`; TheTVDB género *Anime*, o *Animation* con `jpn`; sin datos, no es anime | aceptada | add-destination-libraries |
| D-061 | 2027-01-01 | Lo infantil lo separa el control parental de Jellyfin: `<mpaa>` con la calificación de `rating_country` (ES) o de US, con prefijo de país (`ES-7`, `US-TV-Y7`; tal cual si lleva `/`), nada si no hay, y nunca deducida del género | aceptada | add-destination-libraries |
