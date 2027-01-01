# Reorganización

`services/reorganize.py` (D-047, D-048, D-049) mueve los originales a la estructura de la librería
de enlaces. No calcula una ordenación nueva: **repite la que el usuario ya ha revisado** y ve en
Jellyfin.

## Por qué `rename` en la misma raíz

En Unraid, `/mnt/user` es un sistema FUSE (shfs):

- Un `rename` dentro de un mismo share no mueve datos: el fichero sigue en su disco y conserva el
  inode. Si la carpeta nueva no existe en ese disco, shfs la crea.
- Entre shares, el núcleo devuelve `EXDEV`, y `mv` copiaría los datos.

Por eso el FS Guard solo admite `rename_source` dentro de la **misma raíz** de origen, y un `EXDEV`
para la ejecución sin copiar nada.

## Calcular el plan

`draft(root_id, subdir, prefix, remove_empty)` solo lee (`lstat`, `readlink`) y escribe en la BD:

1. Recorre, paginando por `(run_id, seq)`, las operaciones `symlink` y `copy_small_file` en estado
   `done` de ejecuciones `apply` de tipo `links`: son los enlaces y copias vivos de nas-sort.
2. Se queda con los que tienen su original en esa raíz y, si hay `prefix`, con los de esa carpeta
   de la librería.
3. Destino de cada original: `<raíz>/<subcarpeta>/<ruta del enlace relativa a su destino>`. Si un
   original tiene varios enlaces, va a la ruta del primero y se reapuntan todos.
4. Se descartan, contándolos: enlaces cambiados a mano, originales que ya no están, originales sin
   escanear y los que ya están en su sitio.
5. Conflictos (bloquean el plan): destino ocupado por otro fichero, dos originales al mismo destino
   (sin distinguir mayúsculas) o una ruta que sale de la raíz.
6. Orden de las operaciones:
    1. `mkdir` de las carpetas nuevas;
    2. por cada original, su `rename` seguido de los `relink` de sus enlaces;
    3. `rmdir` de las carpetas de origen que quedarán vacías, de la más profunda a la menos, sin
       incluir la raíz ni las que contienen destinos.
7. Se guarda en `reorg_plans` y `reorg_ops`, con su hash y su resumen.

## Aplicar

`execute(plan_id, confirm)` exige el modo `reorganize`, el preflight correcto y `confirm` igual al
número de `rename`. El trabajo `reorganize`:

- Abre una ejecución en el journal con `kind = reorganize` y `dest_root` = la raíz de origen.
- Avanza por lotes: registra las operaciones `pending`, las ejecuta y registra el resultado.
- Antes de cada `rename` comprueba tamaño, fecha e inode. Si han cambiado, falla ese fichero (y
  sus `relink` quedan *sin cambios*) y sigue con el resto.
- Tras cada lote, en la BD:
    - `files`: cada fichero movido conserva su `id`; solo cambian `relpath` y la carpeta. Si en la
      ruta nueva había una fila antigua de otro fichero, esa se marca desaparecida.
    - journal: la operación `symlink` original de cada enlace reapuntado cambia de `link_target`
      (`journal.retarget`, con su evento en el `.jsonl`). El enlace sigue perteneciendo a la
      ejecución que lo creó, así que se puede deshacer y la salud de enlaces lo da por bueno.
    - Las copias (`copy_small_file`) actualizan su `src_path`.
- Un `rmdir` de una carpeta que no ha quedado vacía queda *sin cambios* ("No ha quedado vacía").
- Al final se recalcula el árbol del explorador desde la BD, sin leer el disco, y el plan pasa a
  `applied` si se movió algo.

## Deshacer

`undo_preview` clasifica cada `rename_source` hecho:

| Clase | Condición |
| --- | --- |
| Vuelve | El mismo inode sigue en la ruta nueva y no hay nada en la antigua |
| Ya no está | La ruta nueva está vacía |
| Se conserva | Cualquier otra cosa |

`undo` (trabajo `reorganize_undo`, modo `reorganize`, confirmación = los que vuelven):

1. Recrea, de fuera adentro, las carpetas que se quitaron (`mkdir_source`).
2. Por lotes: devuelve cada fichero con `rename_source`, reapunta sus enlaces al objetivo antiguo
   (`relink_own_symlink`) y revierte el journal y la BD.
3. Quita las carpetas que creó la reorganización, si han quedado vacías.
4. Recalcula el árbol del explorador.

No admite carpeta (`prefix`): una reorganización se deshace entera.

## Recuperación

`rename_source` y `relink_own_symlink` pendientes se resuelven mirando el disco (ver
[journal](journal.md#recuperacion)). Para los que resultan hechos, `after_recover()` actualiza la
BD y el journal igual que si el lote hubiera terminado.

## Tests

`tests/test_reorganize.py`, siempre con un "origen" temporal en `tmp_path`:

- ida y vuelta completa (mismos inodes y contenidos, enlaces bien, BD y matriz iguales);
- solo en modo `reorganize`;
- conflicto con destino ocupado;
- una sola carpeta;
- `EXDEV` para sin copiar;
- un original cambiado falla y el resto sigue;
- recuperación de un `rename` pendiente;
- API y MCP, con los permisos.
