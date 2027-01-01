# Problemas frecuentes

## Aplicar está bloqueado

**"Los orígenes están montados con escritura".** En modo `write`, nas-sort se niega a aplicar si
puede escribir en algún origen montado. Cambia la ruta de los originales a `ro` en la plantilla.
Es a propósito: así, aunque hubiera un fallo, el sistema no dejaría tocar los originales.

**"Solo lectura".** Estás en `NASSORT_MODE=readonly`. Cambia a `write` y reinicia el contenedor.

**"El plan tiene conflictos".** Abre el plan y filtra *Solo operaciones con conflicto o aviso*.
Normalmente son dos grupos que acaban en la misma carpeta: únelos, cambia la variante de uno o
ignora el que sobra, y genera el plan de nuevo.

## Jellyfin no ve los vídeos

- Jellyfin tiene que ver los originales en **la misma ruta** que nas-sort (`/mnt/user/media`).
  Si no, los symlinks apuntan a una ruta que no existe dentro de su contenedor.
- La biblioteca de Jellyfin apunta a la carpeta `Series` (o `Movies`) de la librería ordenada.
- Con *fusionar series repartidas en varias carpetas* activado, Jellyfin puede juntar las
  variantes. Desactívalo.

## Un enlace está roto

El original se movió o se renombró fuera de nas-sort. Escanea otra vez, ve a *Salud de enlaces*,
comprueba y repara con el candidato propuesto. Ver [salud de enlaces](aplicar.md#salud-de-enlaces).
Para enterarte antes de que Jellyfin quite el episodio, enciende la
[comprobación programada](aplicar.md#comprobacion-programada).

## Una serie está mal identificada

En el detalle del grupo, busca la obra a mano y elige el orden de episodios. Si se han mezclado
dos series en un grupo, sepáralas; si una serie está partida en dos grupos, únelos. Después genera
el plan de nuevo. Lo que ya está aplicado se puede deshacer y volver a aplicar.

## Los episodios no cuadran con TMDB o TheTVDB

El anime y las ediciones dobladas suelen numerar distinto. Prueba otro orden de episodios
(absoluto, DVD o un grupo de episodios de TMDB) y elige el que use tu Jellyfin. Lo que no cuadre,
asígnalo a mano en la matriz.

## "No hay grupos"

Escanea una fuente o sube un inventario. Si el escaneo ha terminado y sigue vacío, revisa que la
raíz apunte a una carpeta con vídeos (`mkv`, `avi`, `mp4`…).

## Aviso sobre `/config`

SQLite en WAL necesita bloqueos fiables. Si `/config` está en `/mnt/user` (FUSE) o en una carpeta
de red, nas-sort avisa al arrancar. Muévelo a `/mnt/cache/appdata/nas-sort` o al pool que uses.

## "Recuperación tras un reinicio"

El contenedor se paró a mitad de una ejecución. Al arrancar se ha comprobado cada operación en
disco. Revisa la ejecución en *Ejecuciones*: puedes deshacerla o volver a aplicar el plan.

## Se despiertan los discos

- Escanear, analizar la calidad y comprobar enlaces leen el array. Lánzalos cuando te vaya bien,
  o usa un inventario en vez de escanear.
- Navegar en Jellyfin por la librería ordenada no debería despertarlos: las carpetas, los NFO y los
  subtítulos están en el pool. Reproducir un vídeo sí enciende su disco.
- Comprueba que el share de la librería ordenada está solo en el pool (*Secondary storage: None*).

## La imagen no se descarga

La imagen `ghcr.io/gerardumbert/nas-sort` es pública y no hace falta `docker login`. Si Unraid no
la encuentra, comprueba el repositorio de la plantilla (`ghcr.io/gerardumbert/nas-sort:latest`) y
que la versión exista en la lista de
[releases](https://github.com/GerardUmbert/nas-sort/releases).

## El icono o la URL de Tailscale no funcionan

Deja el puerto igual a los dos lados (`8737:8737`).

## Me he equivocado con la plantilla de Unraid

Tiene que llamarse `my-nas-sort.xml` y ser la única con `<Name>nas-sort</Name>` en
`/boot/config/plugins/dockerMan/templates-user/`. Si hay otra copia, bórrala: al actualizar,
Unraid puede usarla y recrear el contenedor sin tus rutas.
