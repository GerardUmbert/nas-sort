# Changelog

Las versiones siguen [SemVer](https://semver.org/lang/es/). Cada tag `vX.Y.Z` publica su sección
como notas de la GitHub Release.

## [0.1.0]

- Contenedor para Unraid con interfaz web, en modo solo lectura por defecto. Los originales se
  montan siempre en solo lectura, y solo el FS Guard escribe fuera de `/config`.
- Orígenes: escaneo de carpetas montadas (solo lectura, sin despertar discos de más) o
  importación de un `inventario.tsv` de texto, con explorador de la librería.
- Análisis de nombres y agrupación en series y variantes (HD/SD, ediciones, carpetas hermanas),
  con reglas genéricas y edición manual.
- Identificación en TMDB y TheTVDB (títulos en catalán y otros idiomas, ordenaciones
  alternativas), pistas desde Jellyfin (JSON exportado desde la web o sincronización), mapeo de
  episodios con matriz por variante, y propuestas para revisar.
- Plan de organización con vista previa, conflictos, y exportación en CSV, JSON y script `sh`.
- Publicación por tags (`vX.Y.Z` y `dev-vX.Y.Z`) en GHCR; icono servido por el contenedor;
  funciona a través de la integración de Tailscale de Unraid.
