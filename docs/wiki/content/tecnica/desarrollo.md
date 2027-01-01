# Desarrollo

Las reglas para personas y asistentes de IA están en `AGENTS.md`, en la raíz del repositorio. La
primera es la más importante:

!!! danger "Nunca contra datos reales"
    Ningún test ni prueba manual accede, monta o escanea carpetas multimedia reales ni el NAS. Todo
    se prueba con árboles sintéticos en carpetas temporales. Para reproducir una estructura real se
    usa un `inventario.tsv` (solo texto) que recrea ficheros vacíos.

## Entorno

```sh
# Backend (Python 3.14)
cd backend
python -m venv .venv && .venv/bin/pip install -e ".[dev]"   # Windows: .venv\Scripts\pip
python -m pytest                   # tests rápidos
python -m pytest -m stress         # estrés de BD (60 s; NASSORT_STRESS_SECONDS para acortar)
ruff check . && ruff format --check .

# Frontend (React + TypeScript + Vite)
cd frontend && npm ci && npm run dev    # proxy a la API en 127.0.0.1:8737
npm run build                           # comprueba los tipos y construye

# API local con datos sintéticos
python -m devtools.synth tests/trees/dragon-ball.yaml /tmp/nassort-demo/media
NASSORT_CONFIG_DIR=/tmp/nassort-demo/config NASSORT_SOURCE=/tmp/nassort-demo/media \
  NASSORT_DEST=/tmp/nassort-demo/dest python -m nassort.app
```

## Árboles sintéticos

`devtools/synth` crea árboles de ficheros vacíos (o *sparse*) a partir de:

- un YAML de `tests/trees/`, que describe una estructura;
- o un `inventario.tsv` real, para recrear su estructura sin sus datos.

Para generar un inventario en el NAS, con la mínima prioridad de disco y de CPU:

```sh
nice -n 19 ionice -c3 find "/mnt/user/media/anime catala" -type f \
  -printf '%s\t%T@\t%i\t%n\t%p\n' > /mnt/user/appdata/inventario-anime.tsv
```

Los inventarios reales **nunca** se suben al repositorio.

## Tests

| Fichero | Qué cubre |
| --- | --- |
| `test_fsguard.py`, `test_fsguard_props.py` | FS Guard, con tests de propiedades (`hypothesis`) |
| `test_integration_originals.py` | Aplicar y deshacer deja los originales idénticos |
| `test_lint_safety.py` | Nadie fuera de `fsguard/` escribe en disco; nadie fuera de `db/` abre SQLite |
| `test_lint_layers.py` | Reglas de importación entre `api`, `services` y `mcp` |
| `test_db.py`, `test_stress_db.py` | Capa de BD y prueba de estrés |
| `test_parser.py`, `test_grouping.py` | Parser y agrupación, con tablas de nombres |
| `test_identify.py`, `test_metadata.py` | Identificación, con respuestas HTTP falsas (`tests/fakes.py`) |
| `test_plan.py`, `test_quality.py` | Planificador, exportaciones, calidad y layout de versiones |
| `test_execution.py` | Preflight, aplicar, deshacer, recuperación, salud de enlaces, fallos simulados |
| `test_schedule.py` | Expresiones cron, reloj de la comprobación programada y su API |
| `test_reorganize.py` | Reorganización de originales |
| `test_mcp.py` | Protocolo, token, niveles y herramientas |
| `test_app.py`, `test_jobs.py`, `test_config.py`, `test_roots.py`, … | API, trabajos, configuración, raíces |

Los proveedores de metadatos no se llaman nunca de verdad en los tests: `tests/fakes.py` simula
TMDB, TheTVDB y Jellyfin.

## Convenciones

- La lógica va en `services/`, sin FastAPI. Los routers solo validan y llaman a servicios (el MCP
  reutiliza los mismos).
- Cada cambio de estado guarda su autor: `user`, `ai` o `auto`.
- Escrituras a la BD solo por el escritor de cada BD, en lotes cortos y sin E/S dentro. Ver
  [base de datos](base-de-datos.md).
- Si algo necesita escribir en disco, se amplía el FS Guard con su spec y su decisión.
- `ruff` para formato y lint (línea de 100). Textos de la interfaz, specs y commits en español.
- Commits en imperativo y sin trailers de coautoría.

## OpenSpec

Todo cambio de comportamiento pasa por OpenSpec:

```text
openspec/
  config.yaml                 contexto y reglas
  decisions.md                índice de decisiones D-NNN
  specs/<capacidad>/spec.md   comportamiento vigente
  changes/<cambio>/           proposal.md · design.md · tasks.md · specs/ (deltas)
```

- `openspec list`: cambios en curso.
- `openspec validate <cambio> --strict`: comprueba un cambio.
- Una decisión aceptada no se edita: se crea otra que la sustituye y la antigua se marca.
- Las specs van en español; los encabezados de OpenSpec, `SHALL`/`MUST` y `WHEN`/`THEN`, en inglés.

## Versiones y CI

Los minutos de GitHub Actions son limitados, así que **ningún workflow se lanza con commits,
ramas, pull requests ni horarios**. El único disparador es empujar un tag, y todo está en
`.github/workflows/release.yml`:

| Tag | Qué hace |
| --- | --- |
| `v1.2.3` | Tests, imagen `:1.2.3` y `:latest`, GitHub Release con las notas de `CHANGELOG.md` y publicación de esta web en GitHub Pages (solo si el repositorio es público) |
| `dev-v1.2.3` | Tests e imagen `:dev`; ni release ni web |

Pasos de una versión:

1. Añade la sección `## [1.2.3]` a `CHANGELOG.md` y haz commit.
2. `git tag v1.2.3 && git push origin v1.2.3`.

La versión sale del tag (`NASSORT_VERSION` como `--build-arg`) y llega a `nassort.__version__` y a
`/api/status`. Cada job tiene `timeout-minutes`. La imagen se prueba antes de publicarla: arranca
con un árbol sintético montado en `ro` y se comprueba que sigue en solo lectura y sin cambios.

## Esta documentación

- `docs/site/`: la web (inicio, funciones e instalación), HTML y CSS sin dependencias.
- `docs/wiki/`: esta documentación, con MkDocs Material.
- `docs/build.py` construye las dos en `_site/`: la web en la raíz y la documentación en `wiki/`.

```sh
pip install -r docs/wiki/requirements.txt
python docs/build.py            # → _site/
python -m http.server -d _site  # http://localhost:8000
```

Para editar solo la documentación con recarga automática: `mkdocs serve -f docs/wiki/mkdocs.yml`.
El CHANGELOG y el índice de decisiones se incluyen tal cual desde la raíz del repositorio.
