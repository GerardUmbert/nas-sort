# nas-sort: reglas para personas e IAs

Este fichero es la memoria compartida del proyecto (D-022). Cualquiera que colabore, persona o
asistente de IA, lo sigue. Si aprendes algo que el siguiente necesitará saber (una convención, una
trampa, un comando), añádelo aquí o en `docs/`, nunca solo en la memoria privada de tu herramienta.

## Qué es

Contenedor Docker con GUI web para Unraid que ordena una librería de series, anime y películas para Jellyfin
sin tocar los originales: crea en un SSD una librería paralela con carpetas reales, vídeos como
symlinks a los originales y subtítulos/NFO como ficheros pequeños.

- Plan maestro: [docs/PLAN.md](docs/PLAN.md)
- Brief de la interfaz: [docs/ui-brief.md](docs/ui-brief.md)
- Decisiones: [openspec/decisions.md](openspec/decisions.md)
- Cambio en curso: `openspec list`

## Reglas de seguridad (no negociables)

1. **Nunca acceder, montar, escanear ni probar contra carpetas multimedia reales ni contra el NAS.**
   Todo test y toda prueba manual usan árboles sintéticos generados en `tmp_path`. Para reproducir
   una estructura real, se usa un `inventario.tsv` (solo texto) que recrea ficheros vacíos.
2. Los originales se montan **en solo lectura** (D-018), y así va la plantilla. La única
   excepción es el modo `reorganize` (D-047), que el usuario activa a propósito para mover sus
   originales: solo ahí el origen se monta con escritura, y la documentación dice que se vuelva a
   `ro` al terminar. Nada más puede proponer montar los originales con escritura.
3. Ningún código fuera de `backend/nassort/fsguard/` puede escribir, borrar, renombrar ni enlazar
   ficheros fuera de `/config`. Si una tarea parece necesitarlo, se amplía el FS Guard con su spec.
4. El FS Guard no tiene `move`, copia entre discos ni borrado genérico de ficheros. En los
   originales solo tiene, y solo en modo `reorganize`: `mkdir_source`, `rename_source` (dentro de
   la misma raíz y sin sobrescribir nunca) y `rmdir_empty_source` (carpetas vacías). Cualquier
   operación nueva necesita una decisión nueva.
5. El servidor MCP (D-046) va por niveles:
   - Sin permisos extra solo lee y propone.
   - Los trabajos y las decisiones sobre propuestas necesitan `mcp_allow_jobs`.
   - Aplicar, deshacer y reparar necesitan `mcp_allow_apply`, con el mismo preflight y la misma
     confirmación que la interfaz.
   - Mover los originales, o deshacer ese movimiento, necesita `mcp_allow_reorganize` y el modo
     `reorganize`.
   - Ninguna herramienta cambia ajustes, el modo ni el token, y todo lo que hace el agente lleva
     autor `ai`.
   - `nassort/mcp/` solo importa servicios (lo comprueba el test de capas). Cada herramienta nueva
     se asigna a un nivel.
6. Nunca registrar, exportar ni devolver claves de API.

## Base de datos (evitar bloqueos)

- Solo `backend/nassort/db/` abre conexiones SQLite.
- Escrituras solo a través del hilo escritor de cada BD (`BEGIN IMMEDIATE`, lotes cortos).
- Nunca E/S (HTTP, `stat`, `ffprobe`, esperas) dentro de una transacción.
- Lecturas cortas, paginadas por clave; nada de cursores abiertos mientras se responde.
- uvicorn con un solo worker.

## Código

- Lógica de dominio en `backend/nassort/services/`, independiente de FastAPI; los routers de
  `api/` solo validan y llaman a servicios (lo reutilizará el MCP).
- Cada cambio de estado guarda su autor: `user`, `ai` o `auto`.
- Python 3.14, `ruff` para formato y lint, `pytest` para tests.
- Comandos (desde `backend/`):
  - `python -m pytest` · tests rápidos
  - `python -m pytest -m stress` · prueba de estrés de BD
  - `ruff check . && ruff format --check .`

## Documentación

- Web y documentación de GitHub Pages en `docs/` (ver [docs/README.md](docs/README.md)):
  `docs/site/` (inicio, funciones, instalación) y `docs/wiki/` (MkDocs: guía de uso y técnica).
- Un cambio que se nota al usar nas-sort actualiza su página de `docs/wiki/content/guia/` (y
  `docs/site/features.html` si cambia lo que hace). Un cambio interno, la de `tecnica/`.
- La documentación describe lo que hace el código, no lo que se planeó: compruébalo en el código.
- `python docs/build.py` construye con `--strict`; no debe quedar ningún aviso.
- Se publica sola con los tags `v*.*.*`, nunca con commits.

## OpenSpec

- Todo cambio de comportamiento pasa por `openspec/changes/<cambio>/` (proposal, design, specs,
  tasks). Validar con `openspec validate <cambio> --strict`.
- Decisiones con ID `D-NNN` en el `design.md` del cambio y en `openspec/decisions.md`.
  Una decisión aceptada no se edita: se reemplaza por otra nueva y la vieja se marca.
- Specs en español; encabezados de OpenSpec, SHALL/MUST y WHEN/THEN en inglés.

## Git

- Mensajes de commit en español, en imperativo, sin trailers de coautoría.
- No subir secretos: `.env`, claves, BD de `/config`, inventarios reales.

## CI/CD y versiones (no negociable)

- El repo es privado y los minutos de GitHub Actions son limitados. **Ningún workflow se lanza
  con commits, ramas, pull requests ni horarios.** El único disparador es un tag empujado:
  `v*.*.*` (imagen `:X.Y.Z` y `:latest`, y GitHub Release) o `dev-v*.*.*` (imagen `:dev`).
  Todo está en `.github/workflows/release.yml`. No añadas `on: push: branches`, `pull_request`,
  `schedule` ni otros workflows.
- Cada job lleva `timeout-minutes`.
- La versión sale del tag: `NASSORT_VERSION` se pasa como `--build-arg` y termina en
  `nassort.__version__`. No se escribe a mano.
- Antes de un tag `v*.*.*`, añade su sección `## [X.Y.Z]` a `CHANGELOG.md`: de ahí salen las
  notas de la release.
- Crear o empujar tags solo cuando lo pida el mantenedor.
- Tailscale (integración de Unraid) e icono: el puerto del host es el mismo que el del contenedor
  (8737), y el icono de la plantilla es `http://127.0.0.1:8737/icon.png`, que sirve el propio
  contenedor. La interfaz no usa hosts ni URLs absolutas.

## Unraid

- La plantilla se llama `my-<Name>.xml` con `<Name>` idéntico (`my-nas-sort.xml`). En las
  instrucciones de instalación hay que decir que quede una sola plantilla con ese `<Name>` en
  `templates-user/`.
