# Proposal

## Why

Los nombres reales mezclan catalán y castellano (`Capítol 12`, `Bola de Drac Z 001`), numeración
absoluta de anime, variantes en carpetas (`HD/`, `SD/`) o en carpetas hermanas
(`dragonball HD`, `dragonball SD`) y ediciones distintas (Z, Kai 2009, Kai 2014). Jellyfin y Sonarr
fallan con esto. Antes de identificar nada hay que interpretar cada nombre y agrupar los ficheros
en series y variantes, de forma explicable y corregible. Ver PLAN §7.3 y §7.4.

## What Changes

- Parser de nombres propio y versionado (`parser_version`): temporada, episodio, rangos,
  absoluto, año, título, etiquetas de variante, idioma del subtítulo y regla ganadora.
- Contexto de carpetas: temporada (`Temporada 2`, `Season 02`), carpetas de variante (`HD`, `SD`,
  `1080p`) y carpetas de contexto (`anime catala`).
- Agrupación determinista en series × variantes; películas como grupos propios.
- Reagrupar tras un reescaneo respeta las correcciones del usuario.
- Bandeja de series (`GET /api/groups`), detalle, corrección (`PATCH`: nombre, variante, estado,
  unir, separar) y página Series en la interfaz.
- Tras cada escaneo o importación se lanza el análisis automáticamente.

Fuera de alcance: identificación en TMDB/TVDB y mapeo a episodios (fase 3).

Decisiones nuevas: D-026, D-027, D-028.

## Capabilities

### New Capabilities
- `media-parsing`: interpretación de nombres de fichero y de carpeta.
- `series-grouping`: agrupación en series y variantes, y su corrección manual.

### Modified Capabilities

Ninguna.

## Impact

- Código: `services/parser.py`, `services/grouping.py`, `services/groups.py`, rutas en `api/`,
  migración 3 de `library.db`, página Series.
- Disco: solo lee la BD; no accede a las raíces. No usa el FS Guard.
