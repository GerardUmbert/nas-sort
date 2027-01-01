# Design

## Context

La librería real tiene muchos TB repartidos en varios discos con spin-down, vistos a través de
`/mnt/user` (FUSE). Un escaneo completo puede tardar y despertar discos. La BD no debe bloquearse
mientras se insertan cientos de miles de filas y la UI sigue consultando (D-008, D-010).

## Goals / Non-Goals

- Goals: inventario fiel (ruta, tamaño, mtime, dev, ino, nlink), reescaneo incremental, importar
  TSV, explorar por carpetas con paginación por clave.
- Non-Goals: leer contenido (hash, `ffprobe`), interpretar nombres.

## Decisions

### D-023: El escaneo solo lee metadatos y no sigue enlaces de carpeta
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Contexto:** abrir ficheros despierta discos y es lento; seguir symlinks de carpeta puede crear
  bucles o salir de la raíz.
- **Decisión:** el escáner usa `os.scandir` con `follow_symlinks=False`. Un symlink de carpeta se
  registra como aviso y no se recorre; un symlink de fichero se ignora. Nunca se abre un fichero.
- **Alternativas:** `os.walk(followlinks=True)` (riesgo de bucles), hash de contenido (lento).
- **Consecuencias:** ficheros enlazados dentro del origen no aparecen; se documenta en la UI.

### D-024: Las raíces de inventario son de solo consulta
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Contexto:** con un TSV se puede llegar hasta el plan sin montar nada (D-013), pero no se puede
  comprobar el disco.
- **Decisión:** una raíz importada tiene `origin = 'inventory'`, no se puede escanear ni usar para
  aplicar. Si más tarde se registra una raíz montada con la misma ruta, sus ficheros se comparan
  con el inventario (misma ruta y tamaño) para reutilizar el trabajo hecho.
- **Alternativas:** tratar el TSV como un escaneo más de la raíz montada (ambiguo si difieren).
- **Consecuencias:** `roots.origin` nuevo; los servicios de ejecución rechazan raíces `inventory`.

### D-025: Lotes de 1000 filas y resumen de carpetas al final del escaneo
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Contexto:** un `INSERT` por fichero satura la cola; calcular carpetas con `LIKE` en cada
  petición es O(n).
- **Decisión:** el escáner agrupa en lotes de 1000 filas ya calculados (sin E/S en la
  transacción) y, al terminar, reconstruye la tabla `dirs` (ruta, padre, nº de ficheros, bytes)
  en lotes. El explorador lee `dirs` y `files` por `parent` con paginación por nombre.
- **Alternativas:** vistas recursivas en SQL (lentas con 200k filas), árbol solo en memoria.
- **Consecuencias:** `files.parent` indexado; `dirs` se reemplaza entera en cada escaneo.

## Locking

- Cada lote es un trabajo del escritor de `library.db` (< 50 ms con 1000 filas).
- La lectura del disco (`scandir`) y la comparación con lo ya conocido ocurren fuera de cualquier
  transacción; lo conocido se carga antes en memoria por carpeta con una lectura corta.
- El resumen de `dirs` se calcula en memoria y se escribe en lotes.

## Risks / Trade-offs

- Escanear despierta discos → el escaneo es siempre manual, con pausa configurable entre
  carpetas (`scan_pause_ms`) y aviso en la UI; el modo inventario evita montar.
- `ino` en `/mnt/user` (FUSE) no es el inodo real del disco → se guarda pero no se usa como
  identidad; la identidad es `(root, relpath)`.
