# Proposal

## Why

La librería de symlinks deja ver a Jellyfin una estructura ordenada, pero los originales siguen
desordenados. Cuando alguien ya ha comprobado con los symlinks que la ordenación es buena, quiere
poder aplicarla también a sus ficheros reales: que las carpetas de verdad queden igual que las
que ve Jellyfin.

## What Changes

- Modo nuevo `NASSORT_MODE=reorganize`, que el usuario activa a propósito junto con montar el
  origen con escritura. En `readonly` y `write` no cambia nada: los originales siguen en solo
  lectura.
- Plan de reorganización de una raíz de origen, calculado a partir de los enlaces ya aplicados:
  - Cada original se mueve a `<origen>/<subcarpeta>/<misma ruta que su enlace>`.
  - Se mueven también los originales de los subtítulos e imágenes que se copiaron.
  - Se puede limitar a una carpeta de la librería, para probar con una sola serie.
  - Vista previa con conflictos y carpetas que quedarán vacías.
- Aplicar la reorganización:
  - Solo con `rename` dentro del mismo origen. Si un movimiento cambiaría de disco o de share, se
    para; nunca se copia y se borra.
  - Nunca se sobrescribe, y cada movimiento se verifica (mismo inode y tamaño).
  - Los symlinks de la librería se reapuntan en la misma ejecución, así que Jellyfin no nota nada.
  - Los ficheros mantienen su identidad en la base de datos: grupos, identificaciones, episodios
    y calidad no se pierden.
  - Las carpetas viejas solo se borran si quedan vacías.
- Deshacer una reorganización: cada fichero vuelve a su sitio, los enlaces vuelven a apuntar
  donde estaban y se recrean las carpetas borradas.
- Recuperación tras una caída, como en aplicar.
- Pantalla *Reorganizar originales* y permiso MCP `mcp_allow_reorganize`, apagado por defecto.

Decisiones nuevas: D-047 (sustituye a D-018 solo en el modo `reorganize`), D-048 y D-049.

## Capabilities

### New Capabilities
- `source-reorganization`: modo, plan, aplicar, deshacer y recuperar la reorganización de
  originales.

### Modified Capabilities
- `mcp-server`: nivel `reorganize`.

## Impact

- FS Guard: operaciones nuevas `mkdir_source`, `rename_source`, `rmdir_empty_source` y
  `relink_own_symlink`. Solo funcionan en modo `reorganize`, y es la primera vez que el FS Guard
  escribe en un origen.
- BD: migración 9 de `library.db` (`reorg_plans`, `reorg_ops`) y migración 3 de `journal.db`
  (`runs.kind`).
- Código: `services/reorganize.py`, `api/reorganize.py`, la pantalla nueva y las herramientas MCP.
- Plantilla de Unraid: sin cambios por defecto. El README explica cómo activar el modo y volver
  a solo lectura después.
