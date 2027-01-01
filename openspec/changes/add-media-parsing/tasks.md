# Tasks

> Sin rutas reales: el corpus son nombres inventados que imitan los patrones reales.

## 1. Parser

- [x] 1.1 Parser de nombres con reglas priorizadas, regla ganadora y confianza; tests de cada escenario
- [x] 1.2 Etiquetas (resolución, fuente, idioma, edición, códec) e idioma de subtítulos; tests
- [x] 1.3 Contexto de carpeta (temporada, variante, contexto); tests
- [x] 1.4 Corpus de nombres (≥ 80) con resultado esperado y umbral ≥ 95 %

## 2. Agrupación

- [x] 2.1 Migración 3 (`parses`, `groups`, `group_files` ampliadas); test de migración
- [x] 2.2 Agrupación determinista (reglas del design); tests con `dragon-ball.yaml`, `flat-movies.yaml`, `edge-cases.yaml`
- [x] 2.3 Reagrupar respetando correcciones (`pinned`, `edited`); test
- [x] 2.4 Trabajo `analyze` encadenado tras escaneo e inventario; test

## 3. Bandeja y correcciones

- [x] 3.1 `GET /api/groups` (keyset, filtros) y `GET /api/groups/{id}`; tests
- [x] 3.2 `PATCH /api/groups/{id}` (nombre, variante, estado, unir, separar) con autor; tests
- [x] 3.3 Página Series (bandeja, detalle, correcciones)

## 4. Cierre

- [x] 4.1 `openspec validate add-media-parsing --strict`
