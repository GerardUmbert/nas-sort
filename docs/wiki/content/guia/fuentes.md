# Fuentes y escaneo

*Fuentes* muestra las **raíces**: carpetas de originales y carpetas de librería ordenada. Para
cada una, si existe y si es de solo lectura o de lectura y escritura.

| Acceso | Qué significa |
| --- | --- |
| Solo lectura | Lo normal para los originales |
| Lectura y escritura | Lo normal para la librería ordenada. En unos originales, aplicar se bloquea (salvo en modo `reorganize`) |
| Inventario (sin montar) | Raíz creada a partir de un `inventario.tsv`: se puede analizar y planificar, no aplicar |
| No existe | La ruta no está montada en el contenedor |

## Añadir una raíz

Elige *Originales* o *Librería ordenada*, escribe la ruta **dentro del contenedor** y pulsa
*Añadir*. Las raíces de originales y de destino no pueden solaparse.

### Carpetas montadas en el contenedor

Cada entrada *Path* de la plantilla de Unraid es una carpeta montada en el contenedor. Las que aún
no son raíces salen en la tabla *Carpetas montadas en el contenedor*, leídas de `/proc/mounts`:

- Las de solo lectura (`ro`) se proponen como *Originales*; las de escritura (`rw`), como
  *Librería ordenada*. Puedes cambiar el tipo antes de pulsar *Añadir*.
- No salen las del sistema (`/proc`, `/etc`…), `/config` ni las ya añadidas.
- Si una está dentro de una raíz ya añadida, o la contiene, se avisa: añadir las dos haría
  escanear esos ficheros dos veces.
- Nada se añade solo.

Para tener originales en varias carpetas (`/mnt/user/movies`, `/mnt/user/anime`…), añade en la
plantilla una entrada *Path* por carpeta, en `ro` y con la **misma ruta en el host y en el
contenedor**. Los symlinks guardan la ruta de dentro del contenedor, y Jellyfin tiene que verla
igual: monta en Jellyfin las mismas carpetas con las mismas rutas.

## Escanear

*Escanear* recorre la raíz con `os.scandir`, sin seguir symlinks y sin abrir ningún fichero.

- Guarda, por fichero, la ruta relativa, el tamaño, la fecha de modificación, el dispositivo y el
  inode, y lo clasifica por extensión: vídeo, subtítulo, imagen u otro.
- Es **incremental**: si un fichero no ha cambiado, no se reprocesa. Los que desaparecen se marcan
  como desaparecidos, no se borran de la base de datos.
- Al terminar se lanzan solos el análisis (grupos, variantes y episodios) y, si hay clave de
  metadatos, la identificación.
- *Pausa entre carpetas al escanear* (en Ajustes) lo frena para no cargar los discos.

!!! warning "Discos dormidos"
    Recorrer las carpetas puede despertar discos del array. Si quieres evitarlo del todo, usa un
    inventario.

## Inventario

Un inventario es un fichero de texto con la lista de ficheros, generado en el NAS. Con él, todo el
flujo hasta el plan funciona **sin montar nada** en nas-sort. En el terminal de Unraid:

```bash
find /mnt/user/media/ -type f -printf '%s\t%T@\t%i\t%n\t%p\n' > /mnt/user/inventario.tsv
```

Cada línea tiene el tamaño, la fecha de modificación, el inode, el número de enlaces y la ruta,
separados por tabuladores. Súbelo en *Fuentes → Inventario*. Se valida entero antes de importar
nada: si hay líneas mal formadas, se indican sus números.

Para aplicar un plan, los originales sí tienen que estar montados en el contenedor.

## Explorador

*Explorar* muestra el árbol de la raíz tal como quedó en el último escaneo, paginado, sin tocar
el disco.

## Pistas de Jellyfin

Lo que tu Jellyfin ya sabe de cada carpeta ayuda a identificar. Es opcional y **solo se lee**; no
hace falta ser administrador:

- **Sin token**: con la web de Jellyfin abierta y tu sesión iniciada, pega en la consola del
  navegador (F12) el fragmento que aparece en *Fuentes → Pistas de Jellyfin*. Descarga
  `jellyfin-items.json`; súbelo en esa misma sección.
- **Con token**: pon en *Ajustes* la URL de Jellyfin y un token (de API o de sesión) y sincroniza.

Una pista suma puntos a un candidato, pero no decide sola: si Jellyfin se equivoca, nas-sort no le
hace caso.
