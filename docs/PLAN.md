# nas-sort: plan maestro

> Nombre provisional (D-015). Las decisiones se citan como `D-NNN`; el índice
> está en [openspec/decisions.md](../openspec/decisions.md). Si este plan y una
> spec de OpenSpec se contradicen, manda la spec.

## 1. Objetivo

Una librería real en Unraid, de muchos TB repartidos en varios discos con
*spin down*, tiene series en estructuras como:

```
anime catala/dragon ball/Dragon Ball Z/HD/...
anime catala/dragon ball/Dragon Ball Z/SD/...
anime catala/dragon ball/dragonball HD/...
anime catala/dragon ball/Bola de Drac Kai/Temporada 2/Capítol 12 - El retorn.avi
```

Jellyfin no las identifica bien, Sonarr tampoco (títulos en catalán y un solo
archivo por episodio). nas-sort es un contenedor con una web que:

1. **Lee** esas carpetas (o un inventario en texto) sin tocarlas.
2. **Detecta** series, variantes (HD, SD, Kai, remaster…) y episodios.
3. **Identifica** cada serie contra TMDB / TheTVDB, igual que Jellyfin.
4. **Propone** una librería ordenada y la enseña antes de hacer nada.
5. **Aplica** el plan creando, en un SSD, una librería de carpetas reales cuyos
   vídeos son *symlinks* a los originales (D-017), y lo **deshace** cuando se quiera.
   Ningún dato de vídeo se mueve, se copia ni cambia de disco.

## 2. Principios (no negociables)

| # | Principio | Decisión |
|---|---|---|
| P1 | Los originales nunca se mueven, renombran, modifican ni borran | D-017 |
| P2 | Los originales se montan siempre en solo lectura, también al aplicar | D-018 |
| P3 | Solo lectura por defecto; escribir en el destino es un acto explícito y revisado | D-005 |
| P4 | Todo lo que se escribe queda registrado y puede deshacerse | D-009 |
| P5 | Se desarrolla y prueba solo con datos sintéticos | D-004 |
| P6 | La base de datos nunca bloquea la interfaz ni el trabajo de fondo | D-008, D-010 |
| P7 | Ver antes de hacer: cada acción tiene vista previa y exportación | D-005 |
| P8 | Una IA puede analizar y proponer, nunca aplicar | D-021 |

## 3. Glosario

| Término | Significado |
|---|---|
| **Raíz de origen** | Carpeta de la librería original, montada en solo lectura (p. ej. `/mnt/user/media/anime catala`) |
| **Raíz de destino** | Carpeta en SSD donde se crea la librería ordenada (p. ej. `/dest/series`) |
| **Archivo** | Un fichero de vídeo de origen, con sus *sidecars* (subtítulos `.srt/.ass`, `.nfo` ajenos) |
| **Grupo** | Conjunto de archivos que el sistema cree que son *una variante de una serie* |
| **Serie** | La obra identificada en TMDB/TVDB (p. ej. *Dragon Ball Z Kai*, tmdb NNNNN) |
| **Variante** | Una edición concreta de la serie en origen: `HD`, `SD`, `Català`, `Remaster`… |
| **Mapeo** | Archivo → (temporada, episodio[, episodio final]) |
| **Plan** | Lista determinista de operaciones (`mkdir`, `symlink`, `copy_small_file`, `write_nfo`) |
| **Ejecución** | Aplicación de un plan; queda en el *journal* y se puede deshacer |
| **Propuesta** | Cambio sugerido (por una IA vía MCP o por una regla) que espera aceptación humana |

## 4. Arquitectura

```
                         ┌──────────────── Contenedor nas-sort ────────────────┐
 Navegador ──HTTP/SSE──▶ │ FastAPI (1 proceso, 1 worker uvicorn)               │
 IA ─────────MCP───────▶ │  ├─ API REST + SSE · servidor MCP (fase 7)          │
                         │  ├─ services/: lógica de dominio compartida         │
                         │  ├─ Frontend React estático                         │
                         │  ├─ Gestor de trabajos con cancelación              │
                         │  ├─ Capa BD: 1 hilo escritor por BD + lectores      │
                         │  └─ FS Guard: ÚNICO módulo que escribe, solo /dest  │
                         │                                                     │
 /config (rw) ─────────▶ │  library.db · cache.db · journal.db · journal.jsonl │
 /mnt/user/media (ro) ─▶ │  originales, misma ruta que en el host (D-019)      │
 /dest (rw) ───────────▶ │  librería ordenada en SSD/pool                      │
                         └───────────┬───────────────────────┬─────────────────┘
                                     │ HTTPS (salida)        │ HTTP (solo lectura)
                                TMDB / TheTVDB            Jellyfin API
```

- **Backend**: Python 3.14, FastAPI, `httpx` (asíncrono), `guessit` + reglas
  propias para parsear nombres, `rapidfuzz` para comparar títulos (D-007).
- **services/**: la lógica no depende de FastAPI, para que la API REST y el
  servidor MCP hagan exactamente lo mismo (D-021). Cada cambio de estado guarda
  su autor: `user`, `ai` o `auto`.
- **Frontend**: React + TypeScript + Vite, TanStack Query (datos),
  TanStack Table + Virtual (tablas de 100k filas). Se sirve como estático desde
  FastAPI: un solo puerto.
- **Tiempo real**: Server-Sent Events para el progreso. Nada de *polling*
  agresivo contra la BD.
- **Un solo proceso**: con varios workers habría varios escritores por BD y
  volverían los bloqueos. Se fija `--workers 1` y se comprueba en el arranque.

## 5. Seguridad de los ficheros

Capas, de fuera hacia dentro. Cada una por sí sola ya evita tocar originales:

1. **Montaje de Docker** (D-018). Los originales se montan `ro` **siempre**.
   El núcleo rechaza cualquier escritura en ellos: aunque nas-sort tuviera un
   fallo, no podría modificarlos. Aplicar se niega si un origen es escribible.
2. **Modo de la aplicación** (D-005). `NASSORT_MODE=readonly` (por defecto) o
   `write`. En `readonly` no se escribe nada fuera de `/config`.
3. **FS Guard** (capability `write-safety`). Único módulo que llama a
   funciones de escritura del sistema de ficheros, y solo dentro de `/dest`.
   Un test de lint falla si cualquier otro módulo usa `os.symlink`, `os.remove`,
   `shutil`, `open(...,'w')`… El Guard:
   - Solo admite: `mkdir`, `symlink`, `copy_small_file`, `write_nfo`, y para
     deshacer `remove_own_symlink`, `remove_own_file`, `rmdir_own_empty`.
   - **No tiene** `rename`, `move`, `chmod`, ni borrado genérico.
   - `symlink`: objetivo absoluto, fichero regular existente dentro de un origen.
   - `copy_small_file`: solo subtítulos e imágenes bajo un tamaño máximo; el
     origen se abre solo para lectura; el destino se escribe de forma atómica.
   - Rechaza `..`, directorios symlink en el camino y cualquier destino fuera de
     `/dest`; nunca sigue un symlink al borrar.
   - Rechaza raíces de destino que solapen con una de origen.
4. **Plan congelado**. Una ejecución aplica un plan concreto (con hash). Si un
   archivo de origen ha cambiado (tamaño o mtime) desde el escaneo, esa
   operación se bloquea y se reporta.
5. **Journal** (D-009). Antes de cada operación se escribe su intención
   (`pending`), después el resultado (`done`/`failed`). Se duplica en un
   `journal.jsonl` *append-only*: aunque se pierda la BD, se puede deshacer.

### Symlinks: cómo se comportan

- Un symlink es un fichero diminuto que solo guarda la ruta del original.
  Mover, renombrar o borrar el symlink no afecta al original.
- Si el original se mueve o renombra **fuera** de nas-sort, el symlink queda
  roto (el original no sufre nada). nas-sort lo detecta y propone repararlo (§7.10).
- Escribir *dentro* de un vídeo a través del symlink sí modificaría el original:
  por eso Jellyfin y el resto de apps deben ver los originales en `ro`.
- El objetivo es la ruta del share (`/mnt/user/...`), no `/mnt/diskN`: si un
  archivo cambia de disco (unBALANCE, mover), el symlink sigue valiendo.
- **Misma ruta en todas partes** (D-019): los originales se montan en nas-sort y
  en Jellyfin en `/mnt/user/media`, igual que en el host.
- **Discos dormidos**: el árbol de carpetas, los NFO, carátulas y subtítulos
  están en el SSD; reproducir o analizar un vídeo despierta solo su disco. Si un
  escaneo normal de Jellyfin sobre symlinks despierta discos o no, se mide en el piloto.
- El share de destino debe vivir solo en el pool (primario: caché, secundario:
  ninguno), para que el *mover* de Unraid no lo pase al array.

## 6. Base de datos y concurrencia

Objetivo explícito: **cero `database is locked`**, también con escaneos grandes,
la UI abierta y metadatos descargándose a la vez (D-008, D-010).

### 6.1 Tres ficheros (D-009)

| BD | Contenido | Escritura | `synchronous` |
|---|---|---|---|
| `library.db` | raíces, escaneos, archivos, grupos, mapeos, planes, propuestas | ráfagas en escaneo/planificación | `NORMAL` |
| `cache.db` | respuestas HTTP de TMDB/TVDB, imágenes | continua durante identificación | `NORMAL` (desechable) |
| `journal.db` | ejecuciones y operaciones de disco | baja, pero crítica | `FULL` |

Separarlas significa que descargar metadatos nunca compite con el escaneo, y
que el journal se puede guardar y respaldar por separado.

### 6.2 Reglas de acceso

1. **Un único hilo escritor por BD.** Es el único dueño de la conexión de
   escritura. El resto del código le envía *trabajos* (funciones) por una cola y
   recibe un `Future`. No existe otra conexión que escriba.
2. **Transacciones explícitas `BEGIN IMMEDIATE`.** Con `isolation_level=None`
   (Python no abre transacciones implícitas). Una transacción `DEFERRED` que
   empieza leyendo y luego escribe puede fallar con `SQLITE_BUSY` *sin esperar*
   al `busy_timeout`: es el origen típico de los bloqueos fantasma.
3. **Nada de E/S dentro de una transacción.** Ni HTTP, ni `stat`, ni `ffprobe`,
   ni esperar a otro hilo. Se calcula todo antes; la transacción solo escribe.
4. **Lotes cortos.** El escaneo envía bloques de ~1000 filas; objetivo < 50 ms
   por transacción. El escritor agrupa trabajos pequeños en una sola
   transacción (*group commit*) con un tope de tiempo.
5. **Lectores con conexión propia** (una por hilo, de un pool acotado),
   `PRAGMA query_only=ON`. En WAL los lectores no bloquean al escritor ni al revés.
6. **Lecturas cortas.** Paginación por clave (*keyset*), nunca `OFFSET` grande
   ni cursores abiertos mientras se envía la respuesta HTTP. Se materializa la
   página y se suelta la conexión. Así los *checkpoints* del WAL no se atascan.
7. **El bucle asíncrono nunca hace E/S bloqueante.** Lecturas vía
   `anyio.to_thread` con limitador; escrituras vía cola del escritor.
8. **Sin locks de Python alrededor de la BD.** La cola del escritor es la
   única serialización. Ningún `threading.Lock` se mantiene mientras se espera
   a la BD o a un `await`.
9. **Nadie fuera de `db/` abre conexiones.** Test de lint que busca
   `sqlite3.connect` fuera del módulo.

### 6.3 PRAGMAs

```
journal_mode=WAL        busy_timeout=5000       foreign_keys=ON
synchronous=NORMAL|FULL temp_store=MEMORY       cache_size=-65536   (64 MiB)
mmap_size=268435456     wal_autocheckpoint=1000 journal_size_limit=67108864
```

Checkpoint `PASSIVE` periódico y `TRUNCATE` cuando el escritor está ocioso.
`PRAGMA optimize` al cerrar y tras escaneos grandes.

### 6.4 Dónde vive la BD (D-011)

- `/config` → `/mnt/cache/appdata/nas-sort` (o el pool que use), **no**
  `/mnt/user/appdata`: SQLite en WAL necesita memoria compartida y bloqueos
  POSIX fiables, y la capa FUSE de Unraid da problemas conocidos con BD.
- Nunca en SMB/NFS. En el arranque se avisa si `/config` parece FUSE o red.

### 6.5 Observabilidad

- Métricas internas: profundidad de cola del escritor, duración de cada
  transacción, tamaño del WAL, lecturas lentas.
- Log de aviso si una transacción pasa de 200 ms o la cola de 1000 trabajos.
- Página de diagnóstico en Ajustes con estos números.

### 6.6 Prueba de estrés (obligatoria en CI)

8 hilos lectores haciendo consultas de la UI + escaneo sintético de 200 000
filas + escrituras de caché + checkpoints, durante 60 s. Se exige: cero
`SQLITE_BUSY`, p99 de lectura < 50 ms, ninguna transacción > 250 ms.

### 6.7 Modelo de datos (resumen)

```
library.db
  roots(id, path, kind[source|dest], dev, writable, added_at)
  scans(id, root_id, started_at, finished_at, status, files_seen)
  files(id, root_id, relpath UNIQUE(root_id,relpath), size, mtime_ns, dev, ino,
        ext, kind[video|subtitle|image|other], last_scan_id, gone)
  parses(file_id, parser_version, season, episode, episode_end, absolute,
         title_guess, tags_json, confidence)
  groups(id, label, source_dir, variant_label, status[new|review|ok|ignored], author)
  group_files(group_id, file_id)
  identifications(group_id, provider[tmdb|tvdb], provider_id, ordering,
                  language, confidence, source[auto|jellyfin|manual], author, decided_at)
  mappings(file_id, group_id, season, episode, episode_end, method
           [number|absolute|title|manual], confidence, author)
  proposals(id, kind, target, payload_json, author[ai|auto], status
            [pending|accepted|rejected], created_at, decided_at, decided_by)
  plans(id, created_at, layout[split|versions], hash, status, stats_json, author)
  plan_ops(id, plan_id, seq, op, src_file_id, dst_relpath, payload, status,
           conflict)
  settings(key, value)

journal.db
  runs(id, plan_id, plan_hash, mode, started_at, finished_at, status)
  ops(id, run_id, seq, op, src_path, dst_path, link_target, size, mtime_ns,
      content_hash, state[pending|done|failed|undone|skipped], error, ts)

cache.db
  http_cache(key PK, provider, url, status, etag, body, fetched_at, expires_at)
  images(key PK, mime, bytes, fetched_at)
```

Migraciones: scripts SQL numerados + `PRAGMA user_version`. Se aplican en el
arranque, desde el escritor, antes de abrir la API.

## 7. Flujo de trabajo

```
 Fuentes ─▶ Escaneo/Inventario ─▶ Parseo ─▶ Agrupación ─▶ Identificación
                                                                │
   Historial ◀─ Ejecución ◀─ Revisión del plan ◀─ Plan ◀─ Mapeo de episodios
       │
       ├─▶ Deshacer
       └─▶ Salud de enlaces (rotos → reparar)
```

### 7.1 Fuentes

- **Montaje**: se eligen subcarpetas de `/mnt/user/media` como raíces de origen
  y `/dest` como raíz de destino. La UI indica si cada una es `ro` o `rw`, en qué
  discos está el origen y si el destino está en SSD/pool.
- **Inventario** (D-013): se sube un TSV generado en Unraid con
  ```bash
  find /mnt/user/media/ -type f -printf '%s\t%T@\t%i\t%n\t%p\n' > inventario.tsv
  ```
  (tamaño, mtime, inodo, nº enlaces, ruta). Todo el flujo hasta el plan funciona
  sin montar nada. Ejecutar exige montaje.

### 7.2 Escaneo

- `os.scandir` iterativo en un hilo de trabajo; se guardan tamaño, mtime,
  `dev`, `ino`. Nunca se abren los ficheros de vídeo.
- Incremental: si `(relpath, size, mtime)` no cambia, no se reprocesa.
- Ficheros desaparecidos se marcan `gone`, no se borran de la BD.
- Ritmo configurable (pausa entre directorios) para no saturar discos; aviso de
  que escanear despierta discos dormidos del array.

### 7.3 Parseo

- `guessit` + reglas propias (versionadas, `parser_version`):
  - Catalán/castellano: `Capítol 12`, `Cap. 12`, `Episodi 12`, `Ep12`,
    `Temporada 2`, `T2`, `2x05`, `Bola de Drac`, `Català`, `Castellà`, `Dual`.
  - Etiquetas de variante en carpetas o nombres: `HD`, `SD`, `720p`, `1080p`,
    `BD`, `DVD`, `TV`, `Remaster(ed)`, `Kai`, `Sin censura`, `Català`.
  - Absolutos de anime (`Dragon Ball Z 153.avi`), rangos multiepisodio (`E01-E02`).
- Pool de 2–4 procesos (CPU), resultados en lotes al escritor.
- Cada resultado guarda qué regla ganó, para poder explicarlo en la UI.

### 7.4 Agrupación

Heurística (todas visibles y corregibles en la UI):

1. La carpeta más profunda que contiene episodios es un candidato a grupo.
2. Si una carpeta solo contiene subcarpetas con etiqueta de variante
   (`HD/`, `SD/`), cada una es un grupo y el padre aporta el nombre de serie.
3. Carpetas hermanas con el mismo nombre normalizado salvo la etiqueta
   (`dragonball HD`, `dragonball SD`) son variantes de la misma serie.
4. Las carpetas antecesoras (`anime catala/dragon ball`) son contexto (idioma,
   franquicia), no serie.
5. `Temporada N` / `Season N` dentro de un grupo no crean grupos nuevos.

### 7.5 Identificación (D-014)

- Orden de fuentes: (1) lo que ya tiene Jellyfin para esa carpeta, si se
  configura su API (solo lectura); (2) búsqueda en TMDB; (3) TheTVDB.
- Idiomas de búsqueda: `ca-ES`, `es-ES`, `en-US`, y título original.
- Confianza: similitud de título + año + nº de episodios compatible + franquicia.
- Por debajo de un umbral → estado `review`. Nada identificado por debajo del
  umbral entra en un plan sin confirmación manual.
- Por serie se fija **proveedor + orden** (emisión, DVD, absoluto, grupos de
  episodios de TMDB) y debe coincidir con lo que usa la librería de Jellyfin.
- Caché en `cache.db`: series 7 días, búsquedas 1 día. Límite de ritmo por
  proveedor (por defecto 4 req/s) y reintentos con espera.

### 7.6 Mapeo de episodios

1. Por número `SxxEyy` o `TxEyy`.
2. Por absoluto → temporada/episodio según el orden elegido.
3. Por título: comparar el título del fichero con los títulos de episodio en
   catalán/castellano/inglés (`rapidfuzz`). Útil cuando solo hay títulos.
4. Manual: arrastrar archivo a episodio.

Resultado por celda (episodio × variante): `presente`, `falta`, `duplicado`
(dos archivos para la misma celda), `conflicto` (multiepisodio solapado),
`baja confianza`.

### 7.7 Plan

Determinista: los mismos mapeos dan el mismo plan y el mismo hash.

**Layout `split` (por defecto, D-002)**: una carpeta por variante.

```
/dest/series/
  Dragon Ball Z Kai (2009) [tmdbid-NNNNN] - HD/
    tvshow.nfo                      ← fichero real; título "Dragon Ball Z Kai [HD]"
    Season 01/
      Dragon Ball Z Kai S01E01.mkv  ← symlink → /mnt/user/media/anime catala/…/Capítol 001.mkv
      Dragon Ball Z Kai S01E01.ca.srt  ← copia del subtítulo original
  Dragon Ball Z Kai (2009) [tmdbid-NNNNN] - SD/
    tvshow.nfo                      ← título "Dragon Ball Z Kai [SD]"
    Season 01/...
```

Requisitos en Jellyfin (se muestran en la UI): librería nueva apuntando a
`/dest/series`; originales montados en `/mnt/user/media` en solo lectura;
*"Automatically merge series that are spread across multiple folders"*
**desactivado**; *"Save artwork into media folders"* activado (carátulas al SSD);
lector de metadatos NFO activo. Pendiente de validar en el piloto: que el
`<title>` del NFO se mantenga tras refrescar metadatos.

**Layout `versions` (fase 6)**: una carpeta por serie, versiones con sufijo,
como pide Jellyfin para varias versiones de un episodio:

```
Dragon Ball Z Kai (2009) [tmdbid-NNNNN]/Season 01/
  Dragon Ball Z Kai S01E01 - 1080p.mkv
  Dragon Ball Z Kai S01E01 - 480p.mkv
```

Reglas comunes:
- Especiales en `Season 00`. Sin identificar → no entran en el plan, quedan en
  la bandeja de revisión.
- Caracteres prohibidos `< > : " / \ | ? *` sustituidos.
- Límites del sistema de ficheros: cada nombre ≤ 255 bytes (UTF-8: los acentos
  cuentan doble) y cada ruta completa ≤ 4096 bytes; el planificador acorta el
  título y lo avisa. No hay límite práctico de número de symlinks: cada uno
  ocupa un inodo del SSD (XFS y Btrfs los crean según hace falta).
- Colisiones (dos orígenes → mismo destino) bloquean el plan hasta resolverse.
- Exportable a CSV (`origen → destino, motivo, confianza`), JSON y script
  `sh` con los `ln -s`/`cp` equivalentes, para revisarlo fuera de la herramienta.

### 7.8 Ejecución

1. Preflight: modo `write`; **orígenes en `ro`**; destino `rw` y en pool;
   symlink de prueba creado, resuelto y borrado en `/dest`; espacio suficiente;
   plan sin conflictos; origen sin cambios desde el escaneo.
2. Confirmación: la UI exige escribir el número de operaciones.
3. Por cada operación: `pending` en journal → operación vía FS Guard →
   verificación → `done`/`failed`. Si el destino ya es un symlink al mismo
   objetivo (o un fichero con el mismo hash), `skipped` (idempotente). Si es
   otra cosa, `failed`; nunca se sobrescribe.
4. Pausa y cancelación entre operaciones; ritmo configurable.
5. Recuperación tras caída: al arrancar, las `pending` se comprueban en disco y
   se marcan `done` o `failed`. Nunca se repite a ciegas.

### 7.9 Deshacer

- Por ejecución completa o por serie. Primero se muestra la vista previa.
- Orden inverso. Solo se tocan entradas del journal en `done`.
- Symlinks solo si siguen siendo symlinks al objetivo registrado.
- Ficheros copiados y `.nfo` solo si su hash coincide con el que se escribió.
- Carpetas solo si están vacías y las creó nas-sort.
- Lo que no cumple, se deja y se lista como "no deshecho, revisar".
- Deshacer nunca toca los originales (están en `ro`).

### 7.10 Salud de enlaces

- Comprobación periódica o manual de los symlinks de `/dest`: los que no
  resuelven se marcan rotos.
- Para cada roto se busca un candidato en el último escaneo (mismo tamaño y
  nombre parecido en la misma carpeta, u otra ruta con el mismo inodo).
- "Reparar" es una operación más del FS Guard (quitar el symlink propio y crear
  otro), con su entrada en el journal y deshacible.

## 8. Docker / Unraid

- Imagen multi-etapa: `node` construye el frontend, `python:3.14-slim` ejecuta.
  Incluye `ffmpeg` (solo `ffprobe`) a partir de la fase 6.
- Usuario no root con `PUID`/`PGID` (Unraid: 99/100) y `UMASK=002`.
- Puerto `8737` (provisional; se evita `8686`, que es el de Lidarr), `/health` para el healthcheck.
- Plantilla `my-nas-sort.xml` con `<Name>nas-sort</Name>`. Se copia a
  `/boot/config/plugins/dockerMan/templates-user/` con ese mismo nombre y hay
  que dejar **una sola plantilla** con ese `<Name>` en la carpeta.

| Contenedor | Host (ejemplo) | Modo |
|---|---|---|
| `/config` | `/mnt/cache/appdata/nas-sort` | rw |
| `/mnt/user/media` | `/mnt/user/media` | **ro siempre** (D-018, D-019) |
| `/dest` | `/mnt/cache/nas-sort` (share solo en pool) | rw |

| Variable | Defecto | Uso |
|---|---|---|
| `NASSORT_MODE` | `readonly` | `readonly` o `write` |
| `PUID` / `PGID` / `UMASK` | `99` / `100` / `002` | permisos de lo creado |
| `TZ` | `Europe/Madrid` | fechas del journal |

En Jellyfin: `/mnt/user/media` → `/mnt/user/media:ro` y `/mnt/cache/nas-sort`
→ `/dest` (o la ruta que se prefiera para la librería nueva).

Claves de TMDB/TVDB y Jellyfin se introducen en Ajustes y se guardan en
`library.db` (nunca en logs ni en la exportación).

## 9. API (resumen)

```
GET  /api/status                       modo, raíces, salud de BD, trabajos activos
GET  /api/roots · POST /api/roots      raíces de origen y destino
POST /api/scans                        lanzar escaneo        → job
POST /api/inventory                    subir TSV             → job
GET  /api/jobs/{id} · DELETE …         estado / cancelar
GET  /api/events                       SSE: progreso de trabajos
GET  /api/groups?status&q&cursor       bandeja de series (keyset)
GET  /api/groups/{id}                  detalle + matriz episodios × variantes
PATCH /api/groups/{id}                 corregir nombre, variante, unir/separar
GET  /api/metadata/search?q&provider   búsqueda TMDB/TVDB
PUT  /api/groups/{id}/identification   fijar serie, proveedor y orden
PUT  /api/mappings/{file_id}           mapeo manual
GET  /api/proposals · POST …/{id}/accept|reject   propuestas (de la IA o de reglas)
POST /api/plans                        generar plan          → job
GET  /api/plans/{id}/ops?cursor        operaciones
GET  /api/plans/{id}/export?fmt=csv|json|sh
POST /api/plans/{id}/preflight
POST /api/plans/{id}/runs              aplicar (solo modo write) → job
GET  /api/runs · POST /api/runs/{id}/undo (con ?dry_run=true para vista previa)
GET  /api/links/health · POST /api/links/repair
GET/PUT /api/settings
```

## 10. Pruebas (D-004)

- **Árboles sintéticos**: `tests/fixtures/trees/*.yaml` describen estructuras
  (incluida una que imita la de Dragon Ball). Un generador crea ficheros vacíos
  o *sparse* en `tmp_path`. El mismo generador acepta un `inventario.tsv` real
  para recrear su estructura con ficheros vacíos, sin tocar el NAS.
- **Unitarias**: parser (tabla de nombres reales anonimizados), agrupación,
  mapeo, planificador (snapshots del plan), FS Guard.
- **Propiedades** (`hypothesis`): el FS Guard nunca acepta un destino fuera de
  la raíz de destino, ni opera sobre una ruta de origen, para rutas arbitrarias.
- **Integración**: aplicar → verificar symlinks → deshacer → el árbol de origen
  queda idéntico (listado + `stat` completo + hash) y el destino vacío.
- **Fallos simulados**: `ENOSPC`, `EACCES`, destino ya existente, origen
  escribible, original renombrado (enlace roto), caída a mitad y recuperación.
- **Concurrencia de BD**: §6.6.
- **Contenedor**: test que arranca la imagen con el origen en `ro` y comprueba
  el estado; otro que intenta aplicar con un origen `rw` y debe negarse.
- **UI**: Playwright contra el backend con fixtures (a partir de la fase 4).
- **Lint de seguridad**: ningún módulo fuera de `fsguard/` usa llamadas de
  escritura; ninguno fuera de `db/` abre conexiones.

## 11. Fases

Cada fase es un cambio de OpenSpec (`openspec/changes/<nombre>`). Las fases 0–4
**no contienen código capaz de escribir en las librerías**.

| Fase | Cambio OpenSpec | Entrega | Criterio de salida |
|---|---|---|---|
| 0 | `add-foundations` | Repo, Docker, capa BD, FS Guard (sin uso desde la API), trabajos de fondo, fixtures, `AGENTS.md` | Prueba de estrés de BD verde; lint de seguridad verde; contenedor arranca en `ro` |
| 1 | `add-library-inventory` | Fuentes, escaneo, importación TSV, explorador de origen | Escaneo de un árbol sintético de 200k ficheros sin bloqueos; reescaneo incremental |
| 2 | `add-media-parsing` | Parser, variantes, agrupación, bandeja de series | Corpus de nombres de prueba ≥ 95 % correcto; agrupación de los árboles fixture correcta |
| 3 | `add-metadata-identification` | TMDB, TVDB, Jellyfin RO, mapeo de episodios, matriz | Identificación y mapeo correctos en fixtures con respuestas HTTP grabadas |
| 4 | `add-organization-plan` | Planificador `split`, vista previa, exportaciones | Plan determinista; colisiones detectadas; exportación `sh` equivalente |
| 5 | `add-link-execution` | Preflight, ejecución, journal, deshacer, recuperación, salud de enlaces | Batería de integración y fallos verde; después, **piloto del dueño del NAS** con una serie |
| 6 | `add-version-merging` | `ffprobe`, comparación de calidad, layout `versions` | Piloto en Jellyfin con una serie con HD+SD |
| 7 | `add-mcp-server` | Servidor MCP: lectura + propuestas, sin aplicar (D-021) | Una IA puede proponer identificaciones y mapeos; ninguna herramienta MCP escribe en disco ni aplica planes |

Piloto (fase 5, lo hace el dueño del NAS, no el desarrollo):
1. Librería de Jellyfin nueva y aparte apuntando a `/dest/series`.
2. Una sola serie (Dragon Ball). Aplicar, revisar en Jellyfin, deshacer,
   comprobar que todo vuelve a estar como antes. Repetir.
3. Medir si navegar y escanear en Jellyfin despierta discos.
4. Solo entonces, ampliar por lotes de series.

### Servidor MCP (fase 7)

- Transporte HTTP en el mismo contenedor (`/mcp`), con token propio.
- Herramientas de lectura: buscar series, ver grupo, matriz, archivos sin
  asignar, plan y operaciones, journal, salud de enlaces, estadísticas.
- Herramientas de propuesta: `propose_identification`, `propose_mapping`,
  `propose_variant_rule`, `propose_group_merge_split`, `draft_plan`.
  Crean filas en `proposals` con autor `ai`; la UI las muestra para aceptar o
  rechazar, una a una o en lote.
- Fuera de alcance para siempre salvo decisión nueva: aplicar o deshacer planes,
  cambiar el modo, tocar ajustes de claves, cualquier escritura en disco.

## 12. Riesgos

| Riesgo | Mitigación |
|---|---|
| Un fallo del programa toca un original | Originales montados `ro` (D-018); FS Guard limitado a `/dest`; lint; tests de propiedades |
| Un original se mueve o renombra y su symlink se rompe | Salud de enlaces con reparación (§7.10); objetivo por share, no por disco |
| Jellyfin no ve la misma ruta que el symlink | D-019; guía de instalación; aviso si nas-sort no resuelve el enlace |
| El *mover* de Unraid pasa el destino al array | Share de destino solo en pool; aviso en Fuentes si `/dest` no está en SSD |
| BD bloqueada | §6; prueba de estrés en CI; métricas |
| La numeración catalana no coincide con TMDB/TVDB | Orden por serie, mapeo por título, matriz visual, revisión manual |
| "HD" no es la misma edición (Z vs Kai, cortes) | Variantes separadas en la fase inicial (D-002); `ffprobe` en fase 6 |
| Jellyfin cambia el título del NFO al refrescar | Validar en piloto; alternativa: bloquear campos o sufijo en carpeta |
| Jellyfin 12 agrupa mal versiones / mezcla librerías | Layout `split` primero; librería aparte en el piloto |
| Escanear despierta todos los discos | Escaneo manual, ritmo configurable, o modo inventario |
| Una IA propone algo malo | Solo propuestas; aceptación humana; autor registrado; deshacible |
| Claves API filtradas | Nunca en logs, exportaciones ni respuestas de la API o del MCP |

## 13. Preguntas abiertas

- Versión de Unraid y de Jellyfin del NAS, y si usa array (XFS/BTRFS) o ZFS.
- ¿Toda la librería está bajo un único share (`/mnt/user/media`)?
- Tamaño aproximado: nº de ficheros y de series.
- ¿Jellyfin usa TMDB o TVDB para series, y con qué orden de episodios?
- ¿Idioma de la interfaz: solo castellano, o también catalán/inglés?
- Nombre definitivo del proyecto.

## 14. Cómo se documenta con OpenSpec (D-016)

- `openspec/config.yaml`: contexto del proyecto y reglas para cada documento.
- `openspec/specs/<capability>/spec.md`: comportamiento vigente (se rellena al
  archivar cambios).
- `openspec/changes/<cambio>/`: `proposal.md` (por qué), `design.md`
  (cómo, con las decisiones `D-NNN`), `tasks.md`, y `specs/` con los deltas.
- `openspec/decisions.md`: índice de todas las decisiones y su estado.
- Al terminar un cambio: `openspec archive <cambio>` lo mueve a
  `changes/archive/AAAA-MM-DD-<cambio>/` y aplica sus deltas a `specs/`. La
  fecha del archivo marca *cuándo* entró en vigor.
- Cambiar una decisión = nuevo cambio con una decisión que la reemplaza.
- Comandos: `openspec list`, `openspec show <cambio>`,
  `openspec validate <cambio> --strict`, `openspec view`.

## Historial de este plan

| Fecha | Cambio |
|---|---|
| 2026-12-31 | Primera versión (hardlinks, mismo montaje) |
| 2027-01-01 | Symlinks en SSD y originales siempre en `ro` (D-017–D-020); MCP (D-021); reglas en el repo (D-022) |
