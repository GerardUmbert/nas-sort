# Tasks

> Todo test usa árboles sintéticos en `tmp_path` (AGENTS.md, regla 1).

## 1. Modelo de datos

- [x] 1.1 Migración 2 de `library.db`: `roots.origin`, `files.parent`, `files.nlink`, tabla `dirs`, índices; test de migración desde la versión 1

## 2. Raíces

- [x] 2.1 Servicio de raíces (registrar, listar, validar solapamiento contra las registradas); tests de escenarios
- [x] 2.2 `GET/POST /api/roots`; tests de contrato (`409` en solapamiento)

## 3. Escaneo

- [x] 3.1 Recorrido con `scandir` sin seguir enlaces, lotes de 1000, pausa configurable, cancelación entre carpetas; test con árbol sintético y snapshot del origen intacto
- [x] 3.2 Incremental (sin cambios, cambiados, nuevos, `gone`); test
- [x] 3.3 Resumen `dirs` al final; test de totales
- [x] 3.4 `POST /api/scans` → trabajo; test de SSE y resultado
- [x] 3.5 Prueba `stress`: 200 000 ficheros con lecturas concurrentes

## 4. Inventario

- [x] 4.1 Importador TSV al modelo (`origin = inventory`), rechazo de líneas mal formadas; tests
- [x] 4.2 `POST /api/inventory` (subida) → trabajo; `409` al escanear una raíz `inventory`; tests

## 5. Explorador

- [x] 5.1 `GET /api/roots/{id}/tree` con paginación por clave; tests
- [x] 5.2 Página Fuentes en el frontend (raíces, escanear, subir inventario, explorar)

## 6. Cierre

- [x] 6.1 `openspec validate add-library-inventory --strict`
