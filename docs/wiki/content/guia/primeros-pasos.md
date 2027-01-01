# Primeros pasos

Una primera vuelta completa, de instalar a ver una serie ordenada en Jellyfin y deshacerla. Hace
falta haber instalado el contenedor (ver la [página de instalación](https://gerardumbert.github.io/nas-sort/install.html)).

## 1. Arranca en solo lectura

Con `NASSORT_MODE=readonly` nas-sort no escribe nada fuera de `/config`. La barra superior lo
indica con *Solo lectura*. Puedes hacer todo el análisis y generar planes en este modo.

Al arrancar por primera vez se registran solas las raíces por defecto:

- `/mnt/user/media` como originales;
- `/dest` como librería ordenada.

En *Fuentes* puedes añadir otras, por ejemplo solo una subcarpeta (`/mnt/user/media/anime catala`).
Si en la plantilla montaste más carpetas de originales, salen en *Carpetas montadas en el
contenedor*: pulsa *Añadir* en cada una.

## 2. Pon una clave de metadatos

En *Ajustes*, una clave de **TMDB** (clave v3 o token de lectura, gratis con una cuenta de TMDB)
y/o de **TheTVDB**. Sin ninguna, nas-sort agrupa pero no identifica. Revisa también los idiomas
de búsqueda (por defecto `ca-ES,es-ES,en-US`).

## 3. Escanea

En *Fuentes*, pulsa *Escanear* en la raíz de originales.

- Solo lee nombres, tamaños, fechas e inodes. No abre ningún vídeo.
- Recorrer las carpetas puede despertar discos del array. Si no quieres, usa un
  [inventario](fuentes.md#inventario).
- Al terminar se lanzan solos el **análisis** (grupos y episodios) y la **identificación** de lo
  que esté claro.

## 4. Revisa las series

En *Series* aparece cada grupo (una variante de una obra) con su identificación y su estado.

- Abre una serie y mira la **matriz de episodios × variantes**.
- Si la identificación no es la buena, búscala a mano y elige el orden de episodios.
- Lo dudoso está en *Propuestas*: acéptalo o recházalo.

Detalles: [series e identificación](identificacion.md).

## 5. Genera el plan de una sola serie

En el detalle de la serie, genera su plan (*una carpeta por variante* o *variantes como
versiones*). En *Plan* verás cada carpeta, enlace, subtítulo y NFO que se crearía, y los
conflictos. Generar un plan no escribe nada.

## 6. Pasa a modo escritura y aplica

1. Para el contenedor y cambia `NASSORT_MODE=write`. Los originales siguen en `ro`: si no lo
   estuvieran, aplicar se negaría.
2. En el plan, pulsa *Comprobar antes de aplicar* y revisa la lista.
3. Escribe el número de operaciones y aplica.

## 7. Míralo en Jellyfin

Crea una biblioteca nueva que apunte a la carpeta `Series` de la librería ordenada (con
*fusionar series repartidas en varias carpetas* desactivado) y comprueba la serie.

Si has definido más carpetas en [*Ajustes → Organización*](ajustes.md#organizacion) (por
ejemplo `Anime` o `Movies 4K`), crea una biblioteca de Jellyfin por cada una, del mismo tipo.
Sin reglas, solo existen `Series` y `Movies`.

## 8. Deshazlo y repite

En *Ejecuciones*, abre la ejecución y pulsa *Ver qué se quitaría* y luego *Deshacer*. La
librería ordenada vuelve a quedar vacía y los originales, como siempre, intactos.

Cuando te guste el resultado, genera el plan de todas las series identificadas y aplícalo por
lotes.
