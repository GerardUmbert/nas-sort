# Design

## Context

La agrupación (fase 2) ya separa las variantes y la identificación (fase 3) une las que son la
misma obra. Falta saber la calidad real de cada fichero y un layout que las junte.

## Decisions

### D-040: `ffprobe` bajo demanda, en caché por tamaño y mtime
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:** `ffprobe` se ejecuta solo cuando el usuario lo pide, para una serie o un origen,
  como trabajo de lectura, con la pausa de escaneo entre ficheros.
  - Se invoca como `ffprobe -v error -print_format json -show_format -show_streams -i file:<ruta>`,
    con tiempo máximo de espera, sin shell y fuera de cualquier transacción.
  - El resultado se guarda en `media_info` con el tamaño y el `mtime` del fichero. Si no han
    cambiado, no se repite.
  - Antes de analizar un fichero se comprueba que su tamaño y su `mtime` siguen siendo los del
    escaneo; si no, se salta y se pide reescanear.
  - Si `ffprobe` no está instalado, el trabajo falla con un mensaje claro.
- **Alternativas:** analizar durante el escaneo. Se descarta porque leería la cabecera de cada
  vídeo y despertaría todos los discos en cada escaneo.

### D-041: Etiqueta de calidad por resolución, con anchura para formatos panorámicos
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:** la etiqueta sale de la resolución:
  - 2160p si la anchura es ≥ 3200 o la altura ≥ 1800;
  - 1080p si la anchura es ≥ 1800 o la altura ≥ 1000;
  - 720p si la anchura es ≥ 1200 o la altura ≥ 700;
  - 576p si la altura es ≥ 560;
  - 480p si la altura es ≥ 440;
  - si no, `<altura>p`.
  Así, 1920×800 es 1080p. La mejor versión de un episodio es la de mayor resolución y, a igual
  resolución, la de más tasa de bits.

### D-042: Layout `versions` solo dentro de una misma identificación
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:** con `versions`, las variantes que comparten identificación (proveedor, id y
  ordenación) van a una sola carpeta sin sufijo.
  - Cada vídeo se llama `Título SxxEyy - <etiqueta>.ext`. La etiqueta es la de calidad (D-041) o,
    sin análisis, la de la variante (HD, SD).
  - Si dos versiones de un episodio coinciden en etiqueta, se añade la de la variante (y, en el
    último caso, el id del grupo), para que nunca colisionen.
  - Los subtítulos toman el nombre de su versión.
  - Un solo `tvshow.nfo` por carpeta, y las carátulas de la primera variante que las tenga.
  - Con una sola variante, el resultado es igual que con `split`.
  - Ediciones distintas (otra identificación) nunca se mezclan.
- **Consecuencias:** hay que validar con un piloto en Jellyfin (una serie con HD y SD) que
  agrupa las versiones del episodio.

## Esquema (migración 7)

- `media_info(file_id PK, size, mtime_ns, width, height, vcodec, duration, bitrate, audio_json,
  subs_json, error, probed_at)`.
