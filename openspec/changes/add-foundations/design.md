# Design

## Context

Proyecto nuevo, sin código. Motivación en `proposal.md`. Restricciones de partida:

- Unraid: la librería ocupa muchos TB repartidos en varios discos del array con *spin down*;
  se accede por shares (`/mnt/user`, capa FUSE shfs). No debe haber movimientos de datos entre discos.
- Hardlinks: solo dentro del mismo disco/dataset y del mismo *bind mount*; no sirven para un
  destino en SSD (motivo de D-017).
- Jellyfin admite varias versiones de un episodio solo si están en la misma carpeta de temporada.
- El desarrollador no tiene ni debe tener acceso al NAS.

## Goals / Non-Goals

**Goals:**
- Que ninguna fase futura pueda escribir en disco sin pasar por un único módulo auditado.
- Que la persistencia soporte escaneos de cientos de miles de ficheros con la UI en uso sin
  ningún `database is locked`.
- Que todo se pueda probar de punta a punta sin datos reales.

**Non-Goals:**
- Funcionalidad visible para el usuario más allá de `/api/status`, `/health` y una página vacía.
- Alta disponibilidad, varios procesos o varias réplicas.
- Autenticación (el contenedor se usa en red local; se revisará antes de la fase 5).

## Decisions

### D-001: No mover los originales; librería paralela con hardlinks
- **Fecha:** 2026-12-31 · **Estado:** reemplazada por D-017 (2027-01-01)
- **Contexto:** reorganizar en sitio una librería grande es irreversible en la práctica.
- **Decisión:** los originales nunca se mueven, renombran, modifican ni borran. La librería
  ordenada se crea en una raíz de destino aparte con hardlinks (+ `.nfo` propios).
- **Alternativas:** mover con registro para revertir (riesgo alto, revertir puede fallar a medias);
  symlinks (Jellyfin dentro de Docker puede no resolver rutas del host; se rompen si cambia el
  montaje); copiar (dobla el espacio).
- **Consecuencias:** restaurar = borrar el destino. Requiere mismo sistema de ficheros (D-012).

### D-002: Primero, una carpeta de serie por variante
- **Fecha:** 2026-12-31 · **Estado:** aceptada
- **Contexto:** el usuario prefiere ver HD, SD, Kai… como series separadas al principio.
- **Decisión:** layout `split` por defecto: `<Serie> (año) [id] - <Variante>/Season NN/…` con
  `tvshow.nfo` que fija el título con la variante. El layout `versions` llega en la fase 6.
- **Alternativas:** fusionar ya como versiones (requiere saber que es el mismo episodio; Jellyfin 12
  tiene fallos de agrupación reportados).
- **Consecuencias:** en Jellyfin hay que desactivar "merge series spread across multiple folders".

### D-003: Herramienta propia en vez de FileBot / tinyMediaManager
- **Fecha:** 2026-12-31 · **Estado:** aceptada
- **Contexto:** ninguna herramienta existente decide entre variantes por carpeta, completa huecos,
  enseña una matriz episodio × variante ni garantiza no tocar originales.
- **Decisión:** contenedor propio con GUI web.
- **Alternativas:** FileBot (de pago, hardlinks e historial, pero sin agrupación por variantes);
  tinyMediaManager (renombra en sitio).
- **Consecuencias:** más trabajo; control total de la seguridad.

### D-004: Solo datos sintéticos en desarrollo y pruebas
- **Fecha:** 2026-12-31 · **Estado:** aceptada
- **Contexto:** el usuario exige que las pruebas no toquen sus ficheros.
- **Decisión:** los tests generan árboles en `tmp_path` desde YAML o desde un `inventario.tsv`
  (solo texto). Ningún test, script de desarrollo ni sesión de desarrollo accede al NAS.
- **Alternativas:** probar sobre una copia del NAS (sigue siendo acceso al NAS).
- **Consecuencias:** el piloto real lo hace el dueño del NAS en la fase 5.

### D-005: Solo lectura por defecto
- **Fecha:** 2026-12-31 · **Estado:** aceptada
- **Decisión:** la plantilla monta `/media` en `ro` y `NASSORT_MODE=readonly`. Escribir exige las
  tres cosas: montaje `rw`, `NASSORT_MODE=write` y confirmar un plan concreto.
- **Alternativas:** un interruptor en la UI (demasiado fácil de activar por error).
- **Consecuencias:** cambiar a escritura requiere editar el contenedor, lo cual es deliberado.

### D-006: Sonarr fuera de la librería ordenada
- **Fecha:** 2026-12-31 · **Estado:** aceptada
- **Contexto:** Sonarr asume un archivo por episodio y renombra/borra al importar.
- **Decisión:** la raíz de destino no se añade a Sonarr. Descargas nuevas, en otra carpeta.
- **Consecuencias:** las series nuevas de Sonarr no pasan por nas-sort (se reevaluará).

### D-007: Python 3.14 + FastAPI en un proceso; React + TS + Vite
- **Fecha:** 2026-12-31 · **Estado:** aceptada
- **Contexto:** el núcleo es E/S de ficheros, parseo de nombres (`guessit`) y HTTP; la UI tiene
  tablas grandes.
- **Decisión:** FastAPI con uvicorn `--workers 1`; frontend React + TanStack Table/Virtual servido
  como estático.
- **Alternativas:** Go (sin `guessit`); HTMX (las matrices y tablas virtualizadas son más simples en
  React); varios workers (rompería el escritor único, D-008).
- **Consecuencias:** el arranque falla si detecta más de un worker.

### D-008: SQLite WAL con un único hilo escritor por BD
- **Fecha:** 2026-12-31 · **Estado:** aceptada
- **Contexto:** el usuario sufrió bloqueos de hilos con BD en otro proyecto. Las causas típicas en
  SQLite: varios escritores compitiendo, transacciones `DEFERRED` que pasan de lectura a escritura
  (fallan con `SQLITE_BUSY` sin respetar `busy_timeout`), E/S lenta dentro de transacciones,
  lecturas largas que impiden el checkpoint, y conexiones compartidas entre hilos.
- **Decisión:** por cada BD, un hilo escritor dueño de la única conexión de escritura; recibe
  trabajos por una cola y devuelve `Future`s. Agrupa trabajos pequeños en una transacción con tope
  de tiempo. Lectores: conexiones propias por hilo, de un pool acotado, con `query_only=ON`.
  Conexiones con `isolation_level=None`. Ningún lock de Python rodea a la BD.
- **Alternativas:** Postgres (otro contenedor para algo local; desproporcionado); `aiosqlite` sin
  escritor único (no evita la competencia entre escritores); SQLAlchemy con pool genérico (oculta
  cuándo empieza la transacción).
- **Consecuencias:** toda escritura es asíncrona respecto al llamante; las lecturas ven el último
  commit. Las reglas detalladas están en PLAN §6.2 y en la spec `persistence`.

### D-009: Tres ficheros de BD y espejo JSONL del journal
- **Fecha:** 2026-12-31 · **Estado:** aceptada
- **Decisión:** `library.db` (inventario, grupos, planes), `cache.db` (HTTP, desechable),
  `journal.db` (`synchronous=FULL`) + `journal.jsonl` *append-only* con `fsync` por operación.
- **Alternativas:** una sola BD (la caché de metadatos competiría con el escaneo por el escritor).
- **Consecuencias:** sin claves foráneas entre BD; el journal guarda rutas e inodos, no IDs de
  `library.db`, para poder deshacer aunque `library.db` se pierda.

### D-010: Transacciones de escritura cortas, `BEGIN IMMEDIATE`, sin E/S dentro
- **Fecha:** 2026-12-31 · **Estado:** aceptada
- **Decisión:** toda transacción de escritura empieza con `BEGIN IMMEDIATE`; lotes de ~1000 filas;
  objetivo < 50 ms, aviso > 200 ms. Prohibido hacer HTTP, `stat`, `ffprobe` o esperar a otro hilo
  dentro de la transacción. Lecturas paginadas por clave y materializadas antes de responder.
- **Consecuencias:** el código de escaneo y metadatos calcula primero y escribe después.

### D-011: BD en `/config` sobre almacenamiento local, no FUSE ni red
- **Fecha:** 2026-12-31 · **Estado:** aceptada
- **Contexto:** WAL necesita memoria compartida y bloqueos POSIX fiables; shfs (FUSE) y SMB/NFS dan
  problemas conocidos con SQLite.
- **Decisión:** la plantilla mapea `/config` a `/mnt/cache/appdata/nas-sort`. Al arrancar se
  detecta el tipo de sistema de ficheros de `/config` y se avisa si es FUSE o red.
- **Consecuencias:** el usuario debe tener un pool/caché; si no, se avisa pero se arranca.

### D-012: Origen y destino dentro del mismo bind mount
- **Fecha:** 2026-12-31 · **Estado:** reemplazada por D-018 (2027-01-01)
- **Decisión:** se monta un único `/media` que contiene orígenes y destino. Las raíces de destino
  deben compartir `st_dev` con los orígenes que enlazan (comprobado en preflight, fase 5).
- **Alternativas:** montar destino aparte en `rw` y origen en `ro` (más seguro, pero `EXDEV`).
- **Consecuencias:** en modo escritura el contenedor tiene permiso técnico sobre los originales;
  la protección en ese modo es el FS Guard (`write-safety`).

### D-013: Modo inventario
- **Fecha:** 2026-12-31 · **Estado:** aceptada
- **Decisión:** se puede subir un TSV (`find -printf '%s\t%T@\t%i\t%n\t%p\n'`) y trabajar con él
  hasta el plan sin montar nada. Ejecutar sigue exigiendo montaje. (Implementación en la fase 1.)
- **Consecuencias:** el mismo formato sirve para generar fixtures sintéticos.

### D-014: TMDB y TheTVDB con claves del usuario; Jellyfin solo lectura
- **Fecha:** 2026-12-31 · **Estado:** aceptada
- **Decisión:** las claves se introducen en Ajustes; nunca se registran ni exportan. Jellyfin se
  consulta solo para leer cómo tiene identificada cada serie. (Implementación en la fase 3.)

### D-015: Nombre provisional `nas-sort`
- **Fecha:** 2026-12-31 · **Estado:** aceptada
- **Decisión:** nombre del repo, imagen y `<Name>` de la plantilla (`my-nas-sort.xml`) hasta que se
  decida otro. Cambiarlo será una decisión nueva que reemplace esta.

### D-016: Decisiones documentadas con OpenSpec
- **Fecha:** 2026-12-31 · **Estado:** aceptada
- **Decisión:** cada decisión vive en el `design.md` de su cambio con ID `D-NNN`; índice en
  `openspec/decisions.md`. Las aceptadas no se editan: se reemplazan. La fecha del archivo de un
  cambio (`changes/archive/AAAA-MM-DD-…`) indica cuándo entró en vigor.
- **Alternativas:** ADRs sueltos en `docs/adr` (duplicaría lo que ya da OpenSpec).

### D-017: Librería paralela en SSD con symlinks (reemplaza D-001)
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Contexto:** muchos TB repartidos en varios discos con *spin down*, acceso por shares FUSE, y
  ningún dato debe cambiar de disco. Un hardlink no puede vivir en un SSD distinto del disco del
  original, y en el array obligaría a escribir carátulas y NFO en discos dormidos.
- **Decisión:** los originales nunca se mueven, renombran, modifican ni borran. La librería
  ordenada se crea en un destino en SSD/pool: carpetas reales, vídeos como symlinks absolutos a la
  ruta del share (`/mnt/user/...`), y subtítulos existentes y `tvshow.nfo` como ficheros reales
  pequeños. Jellyfin guarda ahí sus carátulas ("Save artwork into media folders") y Bazarr sus
  subtítulos nuevos.
- **Alternativas:** hardlinks en el array (D-001: el árbol y los metadatos despiertan discos; exige
  origen `rw`); symlinks a `/mnt/diskN` (se rompen si un archivo cambia de disco); copiar (TB).
- **Consecuencias:** ningún dato de vídeo se mueve ni se copia. Navegar la librería no despierta
  discos; reproducir o analizar un archivo despierta solo el suyo. Si un original se mueve o
  renombra fuera de nas-sort, su symlink se rompe: hace falta comprobar y reparar enlaces (fase 5).
  Que un escaneo de Jellyfin sobre symlinks no despierte discos queda por comprobar en el piloto.

### D-018: Originales siempre en solo lectura; destino en montaje aparte (reemplaza D-012)
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:** los originales se montan `ro` en todos los modos; el destino es un montaje propio
  `rw`. Aplicar un plan se niega si alguna raíz de origen resulta escribible. D-005 sigue vigente:
  escribir en el destino exige `NASSORT_MODE=write` y confirmar el plan.
- **Alternativas:** mismo montaje `rw` (necesario solo con hardlinks; D-020 los aparca).
- **Consecuencias:** ni un fallo de nas-sort puede alterar un original: lo impide el núcleo. El
  FS Guard sigue siendo la protección del destino.

### D-019: Misma ruta absoluta de originales en host, nas-sort y Jellyfin
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:** los originales se montan en ambos contenedores en su ruta del host
  (`/mnt/user/media` → `/mnt/user/media:ro`). El destino de cada symlink es esa ruta absoluta.
- **Alternativas:** traducir rutas entre contenedores (más configuración y más fallos silenciosos).
- **Consecuencias:** un symlink resuelve igual en el host, en nas-sort (que puede verificarlo) y en
  Jellyfin. La guía de instalación lo exige y la comprobación previa lo verifica en nas-sort.

### D-020: Hardlinks fuera de la primera versión
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:** el FS Guard solo crea carpetas, symlinks, copias de ficheros pequeños desde el
  origen (leyendo) y NFO. Un modo hardlink se reevaluará con una decisión nueva si hace falta.
- **Consecuencias:** desaparecen los problemas de `EXDEV`, inodos de shfs y "última copia".

### D-021: Servidor MCP para que una IA analice y proponga, nunca aplique
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Contexto:** el usuario quiere que una IA pueda analizar la librería y proponer cambios.
- **Decisión:** habrá un servidor MCP (fase 7, cambio `add-mcp-server`) sobre la misma capa de
  servicios que la API REST. Podrá leer (series, archivos, matriz, planes, journal) y crear
  **propuestas** (identificación, mapeo, reglas de detección, borradores de plan), que quedan
  pendientes con autor `ai` hasta que una persona las acepte en la UI. No tendrá herramientas para
  aplicar ni deshacer planes ni para escribir en disco.
- **Alternativas:** dejar que la IA aplique con confirmación por chat (la confirmación no queda
  ligada a una persona ni a un plan concreto).
- **Consecuencias para esta fase:** la lógica de dominio vive en servicios independientes de los
  routers HTTP, y cada cambio de estado guarda su autor (`user`, `ai`, `auto`).

### D-022: Reglas y memoria del proyecto en el repo
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:** las reglas para personas e IAs viven en `AGENTS.md` (leído por la mayoría de
  herramientas) y `CLAUDE.md` lo importa. Lo que se aprenda trabajando (convenciones, trampas)
  se añade ahí o en `docs/`, nunca solo en la memoria privada de una herramienta.
- **Consecuencias:** cualquier colaborador por git recibe las mismas reglas de seguridad.

### Estructura del código

```
backend/nassort/
  app.py          FastAPI, arranque, comprobaciones (workers, /config, modo)
  config.py       variables de entorno y ajustes
  db/             conexiones, hilo escritor, pool de lectores, migraciones, métricas
  fsguard/        ÚNICO módulo con llamadas de escritura en disco (solo en el destino)
  jobs/           gestor de trabajos, progreso, cancelación, SSE
  services/       lógica de dominio, compartida por la API REST y el futuro MCP (D-021)
  api/            routers HTTP (finos: validan y llaman a services)
frontend/         React + Vite (vacío en esta fase)
docker/           Dockerfile, entrypoint (PUID/PGID/UMASK)
unraid/my-nas-sort.xml
tests/            fixtures/trees/*.yaml, generador, unit, property, stress, lint
```

### Hilo escritor (esquema)

```
llamante ──submit(fn)──▶ cola ──▶ hilo escritor
                                   BEGIN IMMEDIATE
                                   fn₁(conn); fn₂(conn); …   (hasta N trabajos o T ms)
                                   COMMIT
                                   resuelve Futures (call_soon_threadsafe)
```

Si un `fn` lanza una excepción, se hace `ROLLBACK`, se reintentan uno a uno los demás del lote y
solo el que falló recibe el error.

## Risks / Trade-offs

- [Un trabajo de escritura lento bloquea la cola] → tope de duración por transacción y métrica de
  profundidad; los trabajos que hacen E/S se rechazan en revisión de código y en el lint.
- [Lecturas que esperan ver su propia escritura] → `submit()` devuelve un `Future`; quien necesite
  leer lo escrito espera al `Future` antes de leer.
- [Un original se mueve o renombra y su symlink se rompe] → no afecta a esta fase; comprobación y
  reparación de enlaces en la fase 5 (PLAN §7.10).
- [Seguir un symlink al borrar y tocar el original] → el FS Guard nunca sigue symlinks en
  operaciones de destino (`lstat`, sin seguir enlaces), y además el origen está montado `ro`.
- [El lint de seguridad tiene falsos negativos (llamadas dinámicas)] → complementado con tests de
  propiedades sobre el FS Guard y test de contenedor con `/media` en `ro`.
- [Sin autenticación en red local] → aceptado hasta la fase 5; revisar antes de habilitar `write`.

## Migration Plan

No aplica (proyecto nuevo). Revertir = no desplegar el contenedor.

## Open Questions

- Puerto definitivo (provisional `8737`; `8686` lo usa Lidarr).
- Nombre definitivo (D-015).
