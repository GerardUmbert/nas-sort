# Arquitectura

```mermaid
flowchart TB
  subgraph C [Contenedor nas-sort · 1 proceso · 1 worker]
    direction TB
    UI[Frontend React<br/>estático]
    API[api/<br/>routers FastAPI]
    MCP[mcp/<br/>JSON-RPC en /mcp]
    S[services/<br/>lógica de dominio]
    J[jobs/<br/>trabajos de fondo + SSE]
    DB[db/<br/>1 escritor por BD + lectores]
    G[fsguard/<br/>único que escribe fuera de /config]
    UI --> API
    API --> S
    MCP --> S
    S --> J
    S --> DB
    S --> G
  end
  N[Navegador] -->|HTTP · SSE| UI
  A[Agente de IA] -->|MCP sobre HTTP| MCP
  DB --- CFG[("/config<br/>library.db · cache.db<br/>journal.db · journal.jsonl")]
  G -->|symlinks, copias, NFO| D[("/dest")]
  S -->|solo lectura: scandir, stat, ffprobe| O[("/mnt/user/media")]
  S -->|HTTPS| P[TMDB · TheTVDB]
  S -.->|solo lectura| JF[Jellyfin]
```

## Stack

- **Backend:** Python 3.14, FastAPI y uvicorn con un solo worker; `httpx` para los proveedores;
  `ffprobe` (de ffmpeg) para la calidad.
- **Frontend:** React + TypeScript + Vite, servido como estático por el mismo FastAPI: un solo
  puerto (8737).
- **Datos:** SQLite en WAL, en `/config`.
- **Imagen:** multi-etapa (`node` construye el frontend; `python:3.14-slim` ejecuta), usuario no
  root con `PUID`/`PGID` mediante `gosu`, healthcheck en `/health`.

## Capas

| Paquete | Responsabilidad | Puede importar |
| --- | --- | --- |
| `api/` | Validar la petición y llamar a un servicio | `services`, FastAPI. **No** `db`, `fsguard`, `sqlite3`, `os`, `shutil` |
| `mcp/` | Protocolo MCP y herramientas | Solo `services`. **No** `db`, `fsguard`, `sqlite3`, `os`, `shutil`, `subprocess`, `pathlib`, FastAPI |
| `services/` | Toda la lógica de dominio | `db`, `fsguard`, `jobs`. **No** FastAPI ni Starlette |
| `jobs/` | Gestor de trabajos y bus de eventos | `db` |
| `db/` | Únicas conexiones SQLite | — |
| `fsguard/` | Únicas escrituras fuera de `/config` | — |

Las reglas las comprueban tests (`tests/test_lint_layers.py` y `tests/test_lint_safety.py`): si
alguien escribe en disco fuera de `fsguard/` o abre SQLite fuera de `db/`, los tests fallan.

Gracias a esta separación, la API REST y el servidor MCP hacen **exactamente lo mismo**: los dos
llaman a los mismos servicios, con las mismas comprobaciones.

## Servicios

`services/container.py` construye todos los servicios al arrancar (`build_services`) y registra
los trabajos. Los principales:

| Servicio | Módulo | Qué hace |
| --- | --- | --- |
| `roots` | `roots.py` | Raíces de origen y destino; detecta si se pueden escribir sin crear nada |
| `scans`, `inventory` | `scan.py`, `inventory.py`, `ingest.py` | Escaneo e importación de inventarios |
| `explorer` | `explorer.py` | Árbol del origen desde la BD |
| `groups` | `groups.py`, `grouping.py`, `parser.py` | Análisis: parseo y agrupación |
| `identify` | `identify.py`, `scoring.py`, `mapping.py`, `metadata/` | Identificación, catálogo, mapeo y matriz |
| `proposals` | `proposals.py` | Propuestas y su decisión |
| `plans` | `plans.py`, `planner.py` | Planes y exportaciones |
| `execution` | `execution.py` | Preflight, aplicar, deshacer, recuperar |
| `links` | `links.py` | Salud de enlaces y reparación |
| `media` | `mediainfo.py` | `ffprobe` y comparación de variantes |
| `reorganize` | `reorganize.py` | Reorganización de originales |
| `settings`, `status` | `settings.py`, `status.py` | Ajustes y estado general |

Cada cambio de estado guarda su **autor**: `user` (la interfaz), `ai` (el MCP) o `auto` (reglas y
trabajos encadenados).

## Trabajos de fondo

Lo que tarda (escanear, analizar, identificar, aplicar…) es un **trabajo** (`jobs/manager.py`):

- Corre en su propio hilo y guarda su estado en la tabla `jobs`.
- Hay dos categorías: de lectura y de escritura en disco. **Como mucho un trabajo escribe en disco
  a la vez.**
- Cancelar marca una bandera; el trabajo para en su siguiente punto seguro (`ctx.checkpoint()`),
  siempre entre lotes y nunca dentro de una transacción.
- Al arrancar, lo que quedó en marcha o en cola se marca fallido y no se reanuda.
- El progreso se publica por **Server-Sent Events** en `/api/events`.

| Trabajo | Categoría | Lanza |
| --- | --- | --- |
| `scan`, `inventory` | lectura | `analyze` al terminar |
| `analyze` | lectura | `identify` al terminar, si hay clave |
| `identify`, `catalog` | lectura | — |
| `jellyfin_import`, `jellyfin_sync` | lectura | — |
| `plan`, `probe`, `link_check` | lectura | — |
| `apply`, `undo`, `repair` | escritura | — |
| `reorganize`, `reorganize_undo` | escritura | — |

## Arranque

1. Se lee la configuración del entorno (`config.py`). Un modo no válido arranca en solo lectura.
2. Se comprueba que hay un solo worker.
3. Se abren las bases de datos y se aplican las migraciones desde el escritor.
4. Se avisa si `/config` está en FUSE o en red.
5. Se construyen los servicios y se **recupera** lo que una caída dejó a medias (ver
   [journal](journal.md#recuperacion)), antes de aceptar trabajos.
6. Se registran las raíces por defecto (`NASSORT_SOURCE`, `NASSORT_DEST`).
