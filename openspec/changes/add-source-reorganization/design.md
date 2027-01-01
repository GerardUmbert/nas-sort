# Design

## Context

Hasta ahora, los originales no se tocaban nunca (D-018; reglas 2 y 4 de `AGENTS.md`). La
librería de symlinks ya contiene la ordenación que el usuario ha revisado y ve en Jellyfin. Así
que la forma más segura de ordenar los originales es repetir exactamente esa ordenación, sin
calcular nada nuevo, y mantener la librería de symlinks como la carpeta que ve Jellyfin.

En Unraid, `/mnt/user` es un sistema FUSE (shfs):
- Un `rename` dentro del mismo share no mueve datos: el fichero sigue en su disco y conserva el
  inode.
- Entre shares, el sistema devuelve `EXDEV` y `mv` copiaría los datos.

## Decisions

### D-047: Modo `reorganize`, el único en que se escribe en los originales
- **Fecha:** 2027-01-01 · **Estado:** aceptada · **Sustituye a:** D-018 (solo en este modo)
- **Decisión:** `NASSORT_MODE=reorganize` es un modo aparte. Para usarlo, el usuario tiene que
  cambiar el montaje del origen a lectura y escritura. En ese modo:
  - Se pueden aplicar planes de enlaces y planes de reorganización.
  - El FS Guard solo escribe en un origen con sus operaciones de reorganización:
    - `mkdir_source`;
    - `rename_source` (sin sobrescribir, dentro de la misma raíz, verificado);
    - `rmdir_empty_source` (solo carpetas vacías y nunca la raíz);
    - y, en el destino, `relink_own_symlink`, que cambia el objetivo de un enlace propio.
  - No hay borrado de ficheros ni copia entre discos.
- En `readonly` y `write` todo sigue igual: el FS Guard exige orígenes en solo lectura para
  aplicar, y las operaciones de reorganización se rechazan.
- Por MCP (D-046), mover los originales y deshacer una reorganización es un nivel aparte que
  necesita `mcp_allow_reorganize`, además del modo. Calcular y ver el plan es leer y proponer.
- La plantilla de Unraid sigue montando el origen en solo lectura. El README explica cómo cambiar
  el montaje y el modo, y recomienda volver a solo lectura al terminar.
- **Alternativas:**
  - Un contenedor aparte para reorganizar. Se descarta porque duplicaría la BD y el journal.
  - Escribir siempre en el origen. Se descarta: el modo normal debe seguir sin poder tocar nada.

### D-048: Reorganizar = llevar cada original a la ruta de su enlace, con `rename` en el mismo origen
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:** el plan de reorganización de una raíz de origen se calcula a partir del journal:
  - Se toma cada enlace (`symlink`) y cada copia (`copy_small_file`) aplicados que siguen siendo
    nuestros y cuyo original está en esa raíz. Opcionalmente, solo los de una carpeta de la
    librería.
  - El destino del original es `<raíz>/<subcarpeta>/<ruta del enlace relativa a su destino>`. La
    subcarpeta la elige el usuario (por defecto `Organizado`) y puede estar vacía.
  - Si un original tiene varios enlaces, va a la ruta del primero y todos se reapuntan.
  - Conflictos, que bloquean el plan:
    - el destino ya existe y es otro fichero;
    - dos originales irían a la misma ruta;
    - la ruta sale de la raíz.
  - Un original que ya está en su sitio no se mueve.
  - Los NFO generados y lo que no tiene enlace (extras, ficheros sin grupo) no se tocan.
  - Carpetas candidatas a borrar: las carpetas de origen de los ficheros movidos, hasta la raíz
    sin incluirla. Solo se borran si al final están vacías; si no, se conservan sin error.
- **Ejecución:**
  - Por lotes en el journal, como en D-037.
  - Por cada fichero, primero el `rename` y después el reapuntado de sus enlaces. Así, si se
    para, lo movido ya tiene bien sus enlaces.
  - Antes de mover cada fichero se comprueba que sigue siendo el del escaneo (tamaño, mtime e
    inode).
  - Un `EXDEV` detiene la ejecución: el origen no es un único sistema de ficheros y no se copia
    nunca.
  - Confirmación: el número de movimientos.

### D-049: Los enlaces y la base de datos siguen a los ficheros; deshacer vuelve todo atrás
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:**
  - **Enlaces:** al reapuntar un enlace, su operación original en el journal cambia de objetivo
    (`link_target`, evento nuevo en el `.jsonl`). El enlace sigue siendo de la ejecución que lo
    creó: se puede deshacer igual y la salud de enlaces lo da por bueno.
  - **Base de datos:** cada fichero movido conserva su `id` y solo cambian su `relpath` y su
    `parent`. Se conservan los grupos, las identificaciones, los episodios y la calidad, y el
    explorador se recalcula desde la BD, sin volver a leer el disco.
  - **Deshacer** una reorganización:
    1. recrea las carpetas borradas;
    2. devuelve cada fichero a su ruta con `rename`, reapuntando antes sus enlaces;
    3. quita las carpetas creadas si quedan vacías.
    - Solo se deshace lo que sigue como se dejó: mismo inode en la ruta nueva y nada en la vieja.
    - La confirmación es el número de ficheros que vuelven.
  - **Recuperación:** una operación `pending` se resuelve mirando el disco. Un `rename` está hecho
    si el inode está en la ruta nueva y no en la vieja; un reapuntado, si el enlace apunta al
    objetivo nuevo.
- **Alternativas:** volver a escanear después de reorganizar. Se descarta porque crearía ficheros
  nuevos, perdería los episodios e identificaciones, y despertaría todos los discos.

## Risks / Trade-offs

- Cualquier programa que use las rutas viejas deja de encontrar los ficheros: otro Jellyfin que
  indexe los originales, Sonarr o Radarr, o un cliente de torrents que siga sembrándolos. El
  preflight lo avisa siempre.
- Volver a analizar los grupos después de reorganizar puede agruparlos distinto. No hace falta
  hacerlo, y los grupos editados a mano se conservan.
- En un share que abarca varios discos, el `rename` de shfs deja cada fichero en su disco. Si la
  carpeta nueva no existe en ese disco, shfs la crea. No se mueve ningún dato.
