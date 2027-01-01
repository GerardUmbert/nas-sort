# nas-sort: reglas para personas e IAs

Este fichero es la memoria compartida del proyecto (D-022). Cualquiera que colabore, persona o
asistente de IA, lo sigue. Si aprendes algo que el siguiente necesitará saber (una convención, una
trampa, un comando), añádelo aquí o en `docs/`, nunca solo en la memoria privada de tu herramienta.

## Qué es

Contenedor Docker con GUI web para Unraid que ordena una librería de series y anime para Jellyfin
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
2. Los originales se montan **siempre en solo lectura** (D-018). Ningún código, plantilla ni
   documento debe proponer montarlos con escritura.
3. Ningún código fuera de `backend/nassort/fsguard/` puede escribir, borrar, renombrar ni enlazar
   ficheros fuera de `/config`. Si una tarea parece necesitarlo, se amplía el FS Guard con su spec.
4. El FS Guard no tiene ni tendrá `rename`, `move` ni borrado genérico sin una decisión nueva.
5. El servidor MCP (D-021) solo lee y crea propuestas. Nunca aplica ni deshace planes ni escribe en
   disco.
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

## OpenSpec

- Todo cambio de comportamiento pasa por `openspec/changes/<cambio>/` (proposal, design, specs,
  tasks). Validar con `openspec validate <cambio> --strict`.
- Decisiones con ID `D-NNN` en el `design.md` del cambio y en `openspec/decisions.md`.
  Una decisión aceptada no se edita: se reemplaza por otra nueva y la vieja se marca.
- Specs en español; encabezados de OpenSpec, SHALL/MUST y WHEN/THEN en inglés.

## Git

- Mensajes de commit en español, en imperativo, sin trailers de coautoría.
- No subir secretos: `.env`, claves, BD de `/config`, inventarios reales.

## Unraid

- La plantilla se llama `my-<Name>.xml` con `<Name>` idéntico (`my-nas-sort.xml`). En las
  instrucciones de instalación hay que decir que quede una sola plantilla con ese `<Name>` en
  `templates-user/`.
