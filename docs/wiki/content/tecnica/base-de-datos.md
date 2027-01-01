# Base de datos

Objetivo explícito: **cero `database is locked`**, también con escaneos grandes, la interfaz
abierta y metadatos descargándose a la vez (D-008, D-010).

## Tres ficheros

| BD | Contenido | `synchronous` |
| --- | --- | --- |
| `library.db` | Raíces, escaneos, ficheros, parseos, grupos, identificaciones, mapeos, catálogo, calidad, propuestas, planes, planes de reorganización, salud de enlaces, trabajos, ajustes | `NORMAL` |
| `cache.db` | Respuestas HTTP de TMDB y TheTVDB, imágenes (desechable) | `NORMAL` |
| `journal.db` | Ejecuciones y operaciones de disco | `FULL` |

Además, `journal.jsonl` duplica el journal en un fichero de texto con `fsync` (ver
[journal](journal.md)).

Separarlas hace que descargar metadatos no compita con el escaneo, y que el journal se pueda
guardar y respaldar aparte.

## Reglas de acceso

1. **Solo `backend/nassort/db/` abre conexiones** (`db/connection.py` es el único que llama a
   `sqlite3.connect`). Lo comprueba un test de lint.
2. **Un único hilo escritor por BD** (`db/writer.py`). El resto del código le envía *trabajos*
   (funciones que reciben la conexión) y recibe un `Future`.
3. **Transacciones `BEGIN IMMEDIATE`**, con `isolation_level=None`. Una transacción `DEFERRED` que
   empieza leyendo y luego escribe puede fallar con `SQLITE_BUSY` sin esperar al `busy_timeout`.
4. **Group commit:** el escritor agrupa varios trabajos pequeños en una transacción, cada uno en su
   `SAVEPOINT`; si uno falla, solo se deshace ese.
5. **Nada de E/S dentro de una transacción:** ni HTTP, ni `stat`, ni `ffprobe`, ni esperas. Se
   calcula todo antes; la transacción solo escribe.
6. **Lotes cortos:** unas 1000 filas, objetivo < 50 ms por transacción.
7. **Lectores** (`db/readers.py`): una conexión `query_only` por hilo, de un pool acotado. En WAL
   no bloquean al escritor ni al revés.
8. **Lecturas cortas y paginadas por clave** (*keyset*), nunca `OFFSET` grandes. Se materializa el
   resultado y se suelta la conexión: un cursor abierto impediría al checkpoint recortar el WAL.
9. **Un solo worker de uvicorn:** con varios procesos habría varios escritores.

```python
# Escribir: un trabajo para el escritor.
db.library.writer.run(lambda c: c.execute("UPDATE groups SET status = ? WHERE id = ?", (s, gid)))

# Leer: una función que materializa el resultado.
rows = db.library.readers.read(lambda c: c.execute("SELECT ...").fetchall())
```

## PRAGMAs

```text
journal_mode=WAL          busy_timeout=5000      foreign_keys=ON
synchronous=NORMAL|FULL   temp_store=MEMORY      cache_size=-65536   (64 MiB)
mmap_size=268435456       wal_autocheckpoint=1000 (escritor)
journal_size_limit=67108864 (escritor)
```

Se avisa en el log si una lectura pasa de 50 ms, si una transacción pasa de 200 ms o si la cola del
escritor llega a 1000 trabajos. `GET /api/diagnostics` devuelve las métricas de cada BD: cola del
escritor, duraciones y tamaño del WAL.

## Dónde vive

`/config` tiene que estar en el pool (`/mnt/cache/appdata/nas-sort`), no en `/mnt/user`: SQLite en
WAL necesita memoria compartida y bloqueos POSIX fiables, y FUSE o las carpetas de red no los dan
bien (D-011). Al arrancar se lee `/proc/mounts` y se avisa si `/config` está en `fuse`, `nfs`,
`cifs`, `smb`, `9p`, `sshfs` o `davfs`.

## Migraciones

`db/migrations.py` tiene una lista de pasos por BD y usa `PRAGMA user_version`. Se aplican al
arrancar, desde el escritor, antes de abrir la API. Un paso nuevo se añade al final; los
anteriores no se editan.

## Tablas principales

```mermaid
erDiagram
  roots ||--o{ files : contiene
  roots ||--o{ scans : tiene
  files ||--o| parses : "se parsea"
  groups ||--o{ group_files : agrupa
  files ||--o{ group_files : "está en"
  groups ||--o| identifications : "se identifica"
  files ||--o| mappings : "se asigna"
  files ||--o| media_info : "calidad"
  plans ||--o{ plan_ops : contiene
  reorg_plans ||--o{ reorg_ops : contiene
  runs ||--o{ ops : "journal.db"
```

| Tabla | Qué guarda |
| --- | --- |
| `roots` | Raíces: ruta, tipo (`source`/`dest`), origen (`mount`/`inventory`), dispositivo, escribible |
| `scans` | Escaneos e importaciones |
| `files` | Un fichero por fila: ruta relativa, tamaño, fecha, dispositivo, inode, extensión, tipo, `gone` |
| `dirs` | Árbol de carpetas para el explorador |
| `parses` | Resultado del parser por fichero y `parser_version` |
| `groups`, `group_files` | Grupos (variante de una obra) y sus ficheros |
| `identifications` | Obra, proveedor, orden de episodios, confianza, fuente y autor |
| `catalog_series`, `catalog_episodes` | Catálogo de episodios del proveedor |
| `mappings` | Fichero → temporada, episodio (y episodio final), método, confianza, autor |
| `media_info` | Calidad medida por `ffprobe` |
| `work_info` | Géneros, idioma original, anime y calificaciones por país de cada obra (proveedor, id y tipo), para las bibliotecas y el `<mpaa>` del NFO |
| `jellyfin_items` | Pistas importadas de Jellyfin |
| `proposals` | Propuestas: tipo, objetivo, contenido, autor, estado, quién decidió |
| `plans`, `plan_ops` | Planes y sus operaciones |
| `reorg_plans`, `reorg_ops` | Planes de reorganización y sus operaciones |
| `link_health` | Última comprobación de cada enlace y su candidato |
| `jobs` | Trabajos de fondo |
| `settings` | Ajustes de la interfaz |
| `runs`, `ops` (en `journal.db`) | Ejecuciones y operaciones de disco |
| `http_cache`, `images` (en `cache.db`) | Caché de los proveedores |

## Prueba de estrés

`python -m pytest -m stress` (también en el CI): 8 hilos lectores haciendo consultas de la
interfaz, un escaneo sintético en lotes de 1000 filas, escrituras de caché y checkpoints a la vez.
Se exige cero `SQLITE_BUSY`, p99 de lectura < 50 ms y ninguna transacción > 250 ms. El límite de
la transacción se cambia con `NASSORT_STRESS_TXN_MS`. El CI usa 500 ms, porque sus runners
compartidos dan picos sueltos que no tienen nada que ver con la BD.
