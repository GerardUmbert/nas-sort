# Tasks

> Tests con un `ffprobe` falso (JSON grabado) y árboles sintéticos; nunca ficheros reales.

## 1. Calidad

- [x] 1.1 Migración 7 (`media_info`) y parseo de la salida de `ffprobe`; tests
- [x] 1.2 Trabajo `probe` con caché por tamaño y mtime y fallo claro sin `ffprobe`; tests
- [x] 1.3 Comparación de variantes por episodio; tests

## 2. Layout versions

- [x] 2.1 `build_plan(layout="versions")` con etiquetas sin colisiones; tests
- [x] 2.2 Plan `versions` desde la API y aplicación de principio a fin; tests

## 3. Interfaz e imagen

- [x] 3.1 Versiones en el detalle de serie y elección de layout al generar el plan
- [x] 3.2 `ffprobe` en la imagen (se comprueba en la prueba del contenedor del release)

## 4. Cierre

- [x] 4.1 `openspec validate add-version-merging --strict`
- [ ] 4.2 Piloto en Jellyfin con una serie HD+SD: confirmar que agrupa las versiones del episodio
  (lo hace el mantenedor en su NAS)
