# Tasks

> Ninguna tarea se ejecuta contra rutas reales ni contra el NAS (D-004). Todo test usa `tmp_path`
> y árboles sintéticos.

## 1. Esqueleto

- [x] 1.1 Crear `backend/` con `pyproject.toml` (Python 3.14, FastAPI, uvicorn, anyio, pytest, hypothesis, ruff) y verificar que `pytest` corre sin tests
- [x] 1.2 Crear `frontend/` con Vite + React + TypeScript y una página "nas-sort" vacía; verificar que `npm run build` genera `dist/`
- [x] 1.3 Servir `frontend/dist` desde FastAPI y `/health`; verificar con un test que `/` y `/health` responden 200
- [x] 1.4 Comprobación de arranque que aborta si uvicorn corre con más de un worker; verificar con un test

## 2. Modo y raíces (`write-safety`)

- [x] 2.1 Leer `NASSORT_MODE` (por defecto y valores desconocidos → `readonly`, con aviso); test de los tres casos
- [x] 2.2 Detección de raíces escribibles sin crear ficheros en el origen (`os.access` + `statvfs` `ST_RDONLY`); test con directorio de solo lectura en `tmp_path`
- [x] 2.3 `/api/status` con modo, raíces (`writable`, `dev`) y avisos; test de contrato
- [x] 2.4 Validación de solapamiento de raíces origen/destino; tests de los escenarios de la spec

## 3. FS Guard (`write-safety`)

- [x] 3.1 Implementar `fsguard/` con las siete operaciones permitidas y resolución de rutas (sin `..`, sin symlinks en directorios del camino, confinado a destino, fuera de origen); tests de cada escenario de la spec
- [x] 3.2 `symlink` absoluto a un fichero regular existente dentro de un origen, sin sobrescritura e idempotente (mismo objetivo → ya hecho); tests
- [x] 3.3 `copy_small_file` (extensiones y tamaño permitidos, origen abierto solo en lectura, escritura atómica en destino) y `write_nfo`; tests, incluido el rechazo de un vídeo
- [x] 3.4 `remove_own_symlink`, `remove_own_file` (hash) y `rmdir_own_empty` sin seguir enlaces; tests de "fichero modificado" y de que el original sigue intacto
- [x] 3.5 Rechazo de ejecutar si algún origen es escribible; test con un origen escribible en `tmp_path`
- [x] 3.6 Tests de propiedades con `hypothesis`: ninguna ruta aceptada fuera del destino ni dentro del origen
- [x] 3.7 Test de integración: enlazar y copiar sobre todo un árbol sintético y verificar que listado, `stat` completos y hash del origen no cambian
- [x] 3.8 Lint de seguridad: test que falla si fuera de `fsguard/` aparecen `os.link`, `os.symlink`, `os.remove`, `os.unlink`, `os.rename`, `os.replace`, `os.rmdir`, `os.mkdir`, `os.makedirs`, `shutil.*`, `Path.write_*`, `Path.unlink`, `Path.rename`, `Path.symlink_to`, `Path.mkdir` u `open` en modo escritura (salvo `db/` para `/config`); verificar que detecta un caso plantado

## 4. Persistencia (`persistence`)

- [x] 4.1 Módulo `db/`: apertura con PRAGMAs (PLAN §6.3), `isolation_level=None`; test que verifica los PRAGMAs efectivos
- [x] 4.2 Hilo escritor por BD con cola, `BEGIN IMMEDIATE`, agrupación con tope N trabajos / T ms y `Future`s; tests de orden, de error aislado en un lote y de cierre ordenado
- [x] 4.3 Pool de lectores por hilo con `query_only=ON` y ejecución vía `anyio.to_thread` con limitador; test de lectura concurrente con escritura en curso
- [x] 4.4 Migraciones con `PRAGMA user_version` para las tres BD; tests de BD vacía, BD al día y BD de versión futura (no arranca y no modifica)
- [x] 4.5 Journal: `journal.db` (`synchronous=FULL`) + `journal.jsonl` con `fsync`; test de caída simulada (matar subproceso) y de recuperación sin `journal.db`
- [x] 4.6 Métricas (cola, duración, WAL) y aviso > 200 ms; test con un trabajo lento artificial
- [x] 4.7 Detección de `/config` en FUSE/red (`/proc/mounts`) con aviso en `/api/status`; test con un `mounts` simulado
- [x] 4.8 Lint: test que falla si `sqlite3.connect` aparece fuera de `db/`
- [ ] 4.9 Prueba de estrés de PLAN §6.6 como test marcado `stress`; verificar que pasa en local y en CI

## 5. Trabajos de fondo (`background-jobs`)

- [x] 5.1 Gestor de trabajos con estados, progreso y límites por tipo (máx. 1 de escritura en disco); tests
- [x] 5.2 Endpoint SSE `/api/events` y `GET/DELETE /api/jobs/{id}`; test de suscripción con trabajo de prueba
- [x] 5.3 Cancelación en puntos seguros; test que cancela a mitad y comprueba lotes confirmados y ninguna transacción abierta
- [x] 5.4 Al arrancar, marcar como `failed` (interrumpido) los trabajos que quedaron en `running`; test

## 6. Fixtures sintéticos

- [x] 6.1 Formato YAML de árboles y generador a `tmp_path` (ficheros vacíos o *sparse* con tamaño); test que genera y verifica el árbol
- [x] 6.2 Árboles de ejemplo: `dragon-ball.yaml` (HD/SD en subcarpetas, carpetas hermanas "dragonball HD/SD", Kai, títulos en catalán, huecos de episodios), `flat-movies.yaml`, `edge-cases.yaml` (caracteres raros, rutas largas, multiepisodio)
- [x] 6.3 Importador de `inventario.tsv` (formato D-013) al generador, para recrear la estructura con ficheros vacíos; test con un TSV de ejemplo inventado

## 7. Docker y Unraid

- [ ] 7.1 Dockerfile multi-etapa, usuario no root con `PUID`/`PGID`/`UMASK`, `HEALTHCHECK`; verificar `docker build` y que `/health` responde
- [x] 7.2 `unraid/my-nas-sort.xml` con `<Name>nas-sort</Name>`, `/config` → `/mnt/cache/appdata/nas-sort`, `/mnt/user/media` → `/mnt/user/media` en `ro` (D-019), `/dest` → `/mnt/cache/nas-sort` en `rw`, `NASSORT_MODE=readonly`; verificar que el XML es válido
- [ ] 7.3 Test de contenedor: arrancar con un árbol sintético montado en `ro` y comprobar que `/api/status` informa `readonly` y `writable: false`
- [x] 7.4 `README.md` con instalación (copiar la plantilla con ese nombre exacto y dejar una sola con ese `<Name>` en `templates-user/`), el aviso de mapear `/config` a pool/caché, el share de destino solo en el pool (sin mover al array) y la misma ruta de originales en Jellyfin

## 7b. Colaboración y servicios

- [x] 7b.1 `AGENTS.md` con reglas y memoria del proyecto, `CLAUDE.md` que lo importa (D-022); verificar que Claude Code lo carga en una sesión nueva
- [x] 7b.2 Capa `services/` independiente de FastAPI y columna `author` (`user`/`ai`/`auto`) en las tablas con cambios de estado (D-021); test de que los routers no contienen lógica de dominio (lint de imports)

## 8. Integración

- [ ] 8.1 CI/CD (GitHub Actions) solo por tags `v*.*.*`/`dev-v*.*.*`, nunca en commits: ruff, pytest (incluido `stress` y lints de seguridad), build del frontend y de la imagen, prueba del contenedor y publicación en GHCR; verificar ejecución verde
- [x] 8.2 `openspec validate add-foundations --strict` sin errores

## Workflow follow-up

- Archivar con `openspec archive add-foundations` cuando todas las tareas estén hechas.
- Actualizar `openspec/decisions.md` con la ruta archivada de D-001…D-016.
- Abrir el cambio de la fase 1: `add-library-inventory`.
