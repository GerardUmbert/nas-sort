# Journal y recuperación

Todo lo que nas-sort escribe fuera de `/config` queda registrado **antes y después** de hacerlo
(D-009). Con eso se puede deshacer, y se puede recuperar tras una caída.

## Dos copias

`db/journal.py` escribe cada evento en este orden:

1. Una línea JSON en **`journal.jsonl`** (solo añadir) y `fsync`, fuera de cualquier transacción.
2. La fila en **`journal.db`** (`synchronous=FULL`), a través de su escritor.

Si `journal.db` se pierde o se corrompe, el `.jsonl` basta para saber qué se hizo. Una última línea
a medias se ignora al leerlo. Para no hacer un `fsync` por operación, los lotes se escriben con
`record_many`: un solo `fsync` cada 100 operaciones.

## Tablas

`runs`, una fila por ejecución:

| Campo | Significado |
| --- | --- |
| `mode` | `apply` o `undo` |
| `kind` | `links` (aplicar, deshacer, reparar) o `reorganize` |
| `plan_id`, `plan_hash` | El plan aplicado |
| `source_run_id` | En un deshacer, la ejecución que se deshace |
| `dest_root` | Raíz de destino (o de origen, en una reorganización) |
| `status` | `running`, `done`, `partial`, `failed`, `cancelled`, `interrupted` |
| `author` | `user`, `ai` o `auto` |
| `note` | Descripción (por ejemplo *Reorganización de originales*) |

`ops`, una fila por operación: `run_id`, `seq`, `op`, `src_path`, `dst_path`, `link_target`,
`size`, `mtime_ns`, `content_hash` (SHA-256 de lo escrito), `state` y `error`.

Estados de una operación: `pending` → `done` | `failed` | `skipped`, y `undone` cuando se deshace.

## Aplicar

```mermaid
sequenceDiagram
  participant E as execution
  participant J as journal
  participant G as FS Guard
  E->>G: arm() (modo y orígenes)
  E->>G: enlace de prueba
  loop lotes de 100
    E->>J: record_many(pending)
    loop cada operación
      E->>E: ¿original igual que en el escaneo?
      E->>G: execute(op)
      G-->>E: DONE / EXISTS / error
      E->>E: verificar en disco
    end
    E->>J: record_many(done / skipped / failed)
  end
  E->>J: finish_run(estado)
```

- `EXISTS` (ya estaba igual) se registra como `skipped`: aplicar dos veces no cambia nada.
- Un conflicto o un original cambiado se registran como `failed` y el lote sigue.
- Disco lleno (`ENOSPC`) para la ejecución.
- Cancelar para entre operaciones; lo pendiente del lote se cierra antes de salir.

## Deshacer

Se recorren las operaciones `done` de la ejecución **en orden inverso** (opcionalmente solo las de
una carpeta) y se clasifican:

| Resultado | Condición |
| --- | --- |
| Se quita | Un symlink que sigue apuntando al mismo objetivo; una copia o NFO con el mismo SHA-256; una carpeta creada por nas-sort y vacía |
| Ya no está | La entrada ya no existe |
| Se conserva | Cualquier otra cosa: se lista con el motivo |

La vista previa hace esta clasificación sin tocar nada; deshacer exige confirmar el número de
entradas que se quitarán. Se usan solo `remove_own_symlink`, `remove_own_file` y
`rmdir_own_empty`.

## Recuperación

Al arrancar, antes de aceptar trabajos, `execution.recover()` busca operaciones `pending` y mira
el disco:

| Operación | Resultado |
| --- | --- |
| `symlink` | Hecha si existe un enlace al objetivo registrado |
| `copy_small_file`, `write_nfo` | Hecha si el fichero existe con el SHA-256 esperado; si existe con otro contenido, se conserva y queda fallida |
| `mkdir`, `mkdir_source` | Si la carpeta existe, *sin cambios*: no se sabe si la creó nas-sort, así que deshacer no la quitará |
| `rename_source` | Hecha si el destino existe y el origen ya no |
| `relink_own_symlink` | Hecha si el enlace apunta al objetivo nuevo |
| `remove_own_*`, `rmdir_*` | Hecha si la entrada ya no existe |

Lo demás pasa a `failed`. Nunca se repite una operación a ciegas. Las ejecuciones que estaban en
marcha quedan `interrupted`, y la barra de avisos de la interfaz lo indica.

## Reparar enlaces

Reparar un enlace roto es una ejecución más (`kind = links`): `remove_own_symlink` del enlace roto
y `symlink` al nuevo original, con su entrada en el journal. Se deshace igual que cualquier otra.
