# Tasks

> Tests con un `/proc/mounts` sintético y carpetas en `tmp_path`.

## 1. Backend

- [x] 1.1 `nassort/roots.py`: leer los montajes (escapes, `ro`/`rw`, filtros del sistema)
- [x] 1.2 `RootsService.suggestions()`: sin registradas, con tipo propuesto y aviso de solape
- [x] 1.3 API `GET /api/roots/suggestions`; tests

## 2. Interfaz

- [x] 2.1 *Fuentes*: tabla de carpetas montadas con tipo elegible y botón *Añadir*

## 3. Cierre

- [x] 3.1 Tests, `ruff`, build del frontend y `openspec validate add-mount-suggestions --strict`
- [x] 3.2 Guía (*Fuentes*, instalación con varias carpetas), API técnica y CHANGELOG
- [x] 3.3 D-057 en `openspec/decisions.md`
