# Reorganizar originales

Cuando la librería de enlaces ya está como quieres, puedes ordenar también los ficheros **reales**
con la misma estructura. nas-sort mueve cada original a la ruta de su enlace, dentro de la misma
raíz de origen, y vuelve a apuntar el enlace allí. Jellyfin sigue usando la librería de enlaces y
no nota nada.

```mermaid
flowchart LR
  subgraph antes [Antes]
    A1["/mnt/user/media/anime catala/<br/>dragon ball/Dragon Ball Z/SD/01.avi"]
    L1["/dest/Series/Dragon Ball Z … - SD/<br/>Season 01/Dragon Ball Z S01E01.avi"] -->|symlink| A1
  end
  subgraph despues [Después]
    A2["/mnt/user/media/anime catala/Organizado/<br/>Series/Dragon Ball Z … - SD/Season 01/<br/>Dragon Ball Z S01E01.avi"]
    L2["/dest/Series/Dragon Ball Z … - SD/<br/>Season 01/Dragon Ball Z S01E01.avi"] -->|symlink| A2
  end
  antes ==> despues
```

## Qué hace y qué no

- **Solo `rename` dentro de la misma raíz.** En Unraid, dentro de un mismo share, eso no copia
  datos: cada fichero se queda en su disco y conserva su inode.
- **Nunca copia ni sobrescribe.** Si un destino ya existe, el plan queda bloqueado.
- **Si un movimiento cambiaría de disco o de share** (el sistema devuelve `EXDEV`), se para sin
  copiar nada.
- **Antes de mover cada fichero** comprueba que sigue siendo el del escaneo (tamaño, fecha e
  inode). Si ha cambiado, ese movimiento falla y los demás siguen.
- **Adónde:** `<raíz>/<subcarpeta>/<ruta del enlace>`. La subcarpeta es `Organizado` por defecto;
  puede quedar vacía para usar la raíz directamente.
- **Lo que no tiene enlace** (extras, ficheros sin identificar, lo que quedó fuera del plan) se
  queda donde está. Los NFO generados no se mueven: están en `/dest`.
- **Subtítulos e imágenes copiados:** su original también se mueve junto al vídeo.
- **Carpetas vacías:** las que quedan vacías en el origen se quitan, si lo marcas. Nunca la raíz.
- **La base de datos sigue a los ficheros:** se conservan los grupos, los episodios, las
  identificaciones y la calidad. No hace falta volver a escanear.

## Pasos

1. **Para el contenedor** y edítalo (el mismo; no crees otra plantilla, y deja una sola con
   `<Name>nas-sort</Name>` en `templates-user/`):
    - cambia la ruta de los originales de `ro` a `rw` (*Access Mode: Read/Write*);
    - pon `NASSORT_MODE=reorganize`.
2. En *Reorganizar originales*, elige el origen, la subcarpeta y, si quieres empezar por poco, una
   sola carpeta de la librería (`Series/Nombre (año) [tmdbid-N]`). Pulsa *Calcular plan*: no
   mueve nada.
3. Revisa el resumen y las operaciones:

    | Operación | Qué hace |
    | --- | --- |
    | carpeta nueva | Crea una carpeta en el origen |
    | mover | `rename` de un original a su ruta nueva |
    | reapuntar enlace | Cambia un symlink de `/dest` para que apunte a la ruta nueva |
    | quitar carpeta vacía | Quita una carpeta del origen si al final ha quedado vacía |

4. *Comprobar antes de mover* revisa el modo, que el origen se pueda escribir, que el plan no
   tenga conflictos, que `/dest` se pueda escribir y una muestra de originales.
5. Escribe el número de ficheros y pulsa *Mover los originales*.
6. **Al terminar, vuelve a `ro` y a `NASSORT_MODE=readonly`** (o `write`).

## Conflictos

El plan queda bloqueado si:

- el destino de un original ya existe y es otro fichero;
- dos originales irían a la misma ruta;
- la ruta nueva saldría de la raíz.

Fuera del plan, sin bloquearlo (se cuentan en el resumen): originales que ya no están, enlaces
cambiados a mano, originales sin escanear y los que ya están en su sitio.

## Deshacer

En *Ejecuciones*, la ejecución *Reorganización de originales* se deshace **entera** (no por
carpeta), y necesita seguir en modo `reorganize`:

1. recrea las carpetas que se quitaron;
2. devuelve cada fichero a su ruta con `rename` y vuelve a apuntar sus enlaces;
3. quita las carpetas que se crearon, si han quedado vacías.

Solo vuelve lo que sigue como se dejó: el mismo inode en la ruta nueva y nada en la antigua. Lo
demás se conserva y se lista.

## Antes de empezar

!!! danger "Otros programas"
    Cualquier programa que use las rutas antiguas dejará de encontrar esos ficheros: otro Jellyfin
    o Plex que indexe los originales, Sonarr o Radarr, un cliente de torrents que todavía los esté
    compartiendo, copias de seguridad por ruta… Páralos o actualízalos antes.

- Prueba primero con una sola serie.
- Si el contenedor se para a mitad, al arrancar se mira el disco: lo movido queda con sus enlaces
  bien apuntados y lo pendiente se resuelve sin repetir nada.
- Por MCP, un agente necesita además el permiso *Permitir al agente mover los ficheros originales*.

Cómo funciona por dentro: [reorganización](../tecnica/reorganizacion.md).
