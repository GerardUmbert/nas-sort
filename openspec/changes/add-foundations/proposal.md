# Proposal

## Why

Vamos a construir una herramienta que trabajará sobre una librería multimedia grande e
irreemplazable. Antes de escribir una sola línea que lea o enlace ficheros, hace falta una base
que haga imposible tocar los originales por accidente y una persistencia que no se bloquee
(en otros proyectos ya hubo bloqueos de hilos con la BD). Ver [docs/PLAN.md](../../../docs/PLAN.md) §2, §5 y §6.

## What Changes

- Esqueleto del proyecto: backend Python/FastAPI en un solo proceso, frontend React vacío servido
  como estático, imagen Docker no root y plantilla de Unraid `my-nas-sort.xml`.
- Modo de ejecución `readonly` (por defecto) / `write`, con detección de si cada raíz montada es
  escribible, expuesto en `/api/status`.
- FS Guard: único punto con permiso para escribir en disco, con lista cerrada de operaciones y
  validación de rutas. En esta fase solo se usa en tests; ninguna funcionalidad lo invoca aún.
- Capa de persistencia: tres BD SQLite (library, cache, journal) en WAL, un hilo escritor por BD,
  lectores con conexión propia, migraciones versionadas y métricas de bloqueo.
- Gestor de trabajos de fondo con progreso por SSE y cancelación.
- Generador de árboles sintéticos para pruebas (desde YAML o desde un `inventario.tsv`).
- Batería de estrés de BD y lint de seguridad en CI.

Fuera de alcance: escaneo real, parseo, metadatos, planes, ejecución de hardlinks y deshacer
(fases 1–5, ver PLAN §11).

Decisiones que crea: D-001 a D-022 (ver [openspec/decisions.md](../../decisions.md)). D-017 y
D-018 (2027-01-01) reemplazan a D-001 y D-012: la librería paralela usa symlinks en un SSD y los
originales quedan siempre en solo lectura.

## Capabilities

### New Capabilities
- `write-safety`: modo de ejecución, detección de raíces escribibles y reglas que debe cumplir
  cualquier escritura en disco (operaciones permitidas, rutas válidas, protección de originales).
- `persistence`: almacenamiento local con garantías de no bloqueo, durabilidad del journal,
  migraciones y ubicación segura de las BD.
- `background-jobs`: ejecución de trabajos largos sin bloquear la API, con progreso en vivo y
  cancelación.

### Modified Capabilities

Ninguna (proyecto nuevo).

## Impact

- Código nuevo: `backend/` (app, `db/`, `fsguard/`, `jobs/`), `frontend/`, `docker/`,
  `unraid/my-nas-sort.xml`, `tests/`.
- Dependencias: FastAPI, uvicorn, anyio, pytest, hypothesis; Node para construir el frontend.
- Disco: esta fase solo escribe en `/config` (las BD). El FS Guard existe pero ninguna ruta de la
  API lo invoca; ver `write-safety`. Los originales se montan siempre en solo lectura (D-018).
