# Calidad y versiones

## Analizar la calidad

En el detalle de una serie identificada, *Analizar calidad* pasa `ffprobe` por los vídeos de la
obra y de todas sus variantes y guarda:

- resolución y etiqueta (`2160p`, `1080p`, `720p`, `480p`…);
- códec de vídeo (HEVC, H.264, AV1, MPEG-4…) y tasa de bits;
- duración;
- pistas de audio y de subtítulos, con su idioma.

`ffprobe` solo lee la cabecera del fichero y nunca lo modifica, pero **despierta el disco** donde
esté. No se repite si el fichero no ha cambiado (mismo tamaño y fecha); para forzarlo, vuelve a
lanzarlo con *forzar*.

## Comparar variantes

La tabla *Por episodio* pone las variantes una al lado de otra:

- marca con ★ la mejor versión de cada episodio (primero la resolución, después la tasa de bits);
- muestra qué episodios faltan en cada variante.

Sirve para decidir si te quedas con una sola variante, si las juntas como versiones o si las
mantienes separadas.

## Layout de versiones

Con el layout **variantes como versiones** (ver [plan](plan.md#layouts)) todas las variantes de una
obra van a la misma carpeta, y cada vídeo lleva su etiqueta:

```text
Dragon Ball Z S01E01 - 1080p.mkv
Dragon Ball Z S01E01 - 480p.avi
```

Jellyfin las muestra como **versiones** del mismo episodio y deja elegir cuál reproducir.

- La etiqueta es la calidad medida; sin análisis, la variante (`HD`, `SD`).
- Si dos vídeos del mismo episodio tienen la misma etiqueta, se les añade la variante para que no
  choquen.
- Las ediciones distintas (Z y Kai, un montaje del director) son obras distintas en TMDB/TheTVDB y
  nunca se juntan.
