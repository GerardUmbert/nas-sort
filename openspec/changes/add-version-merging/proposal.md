# Proposal

## Why

Con el layout `split` (D-002), cada variante (HD, SD…) es una serie aparte en Jellyfin. Cuando dos
variantes son la misma edición, lo natural es verlas como versiones del mismo episodio. Para
decidirlo hace falta saber qué calidad tiene cada fichero, y hoy solo se conoce por el nombre de
la carpeta.

## What Changes

- Análisis de calidad con `ffprobe` bajo demanda, de una serie o de un origen entero:
  - Se guarda la resolución, el códec, la duración, la tasa de bits y las pistas de audio y de
    subtítulos.
  - No se vuelve a analizar un fichero con el mismo tamaño y `mtime`.
  - Solo lee; puede despertar discos, y la interfaz lo avisa.
- Comparación de variantes, episodio a episodio: calidad de cada versión, la mejor, y los
  episodios que solo están en una.
- Layout `versions`: una carpeta por obra, con las variantes de una misma identificación como
  versiones de Jellyfin (`Título SxxEyy - 1080p.mkv`). Los subtítulos siguen a su versión. Las
  ediciones distintas (Z y Kai) nunca se fusionan, porque tienen identificaciones distintas.
- La imagen incluye `ffprobe`.

Decisiones nuevas: D-040, D-041, D-042.

## Capabilities

### New Capabilities
- `media-quality`: análisis con `ffprobe` y comparación de variantes.

### Modified Capabilities
- `organization-plan`: layout `versions`.

## Impact

- Código: `services/mediainfo.py`, `planner.py`, `plans.py`, migración 7 de `library.db`, API y
  detalle de serie.
- Disco: solo lectura de los vídeos (`ffprobe`); ninguna escritura nueva.
- Imagen: se añade `ffmpeg` de Debian (solo se usa `ffprobe`).
