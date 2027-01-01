# Design

## Context

El planificador (D-034) pone las series en `Series/` y las películas en `Movies/`, fijo. En Jellyfin
cada biblioteca apunta a una carpeta, y su tipo (series o películas) decide cómo lee lo de dentro.
La identificación (D-029) solo guarda título, año e ID. No sabe si una obra es anime o infantil.

Los endpoints de los proveedores que se citan aquí se contrastan con su documentación al
implementar, como en `add-metadata-identification`.

## Decisions

### D-058: Bibliotecas de destino como reglas ordenadas, en una sola raíz
- **Fecha:** 2027-01-01 · **Estado:** aceptada. Amplía D-034.
- **Decisión:**
  - El ajuste `libraries` es una lista ordenada de reglas. Cada regla tiene:
    - `folder`: ruta relativa, sin `..`, saneada tramo a tramo como los demás nombres (D-035);
    - `media_type`: `series` o `movie`;
    - condiciones opcionales: `sources` (ids de raíces de origen), `resolution` (`sd`, `hd`,
      `4k`), `anime` (sí o no) y `variant_tag`.
  - Se cumplen todas las condiciones de una regla (y). Para una "o" se crean dos reglas con la
    misma carpeta.
  - Gana la primera regla que encaja. Siempre hay dos reglas finales implícitas, `Series` y
    `Movies`, sin condiciones. Sin reglas, la librería queda como hoy.
  - Todas las bibliotecas van en la raíz de destino del plan. No hay una raíz por biblioteca.
  - Dentro de cada biblioteca la estructura no cambia: `Título (año) [id]/Season NN/…` o
    `Título (año) [id]/…`.
  - Al guardar se valida que ninguna carpeta esté dentro de otra de tipo distinto, y se avisa si
    está dentro de otra del mismo tipo (Jellyfin la vería dos veces).
- **Alternativas:**
  - Una raíz de destino por biblioteca. Se descarta: el usuario no la quiere, y cada raíz es otra
    entrada *Path* en la plantilla.
  - Plantillas de ruta libres (`{type}/{quality}/{title}`). Se descarta: es fácil romper el formato
    que Jellyfin espera, y las reglas cubren los casos pedidos.

### D-059: Resolución de la variante, medida o por etiqueta
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:**
  - La resolución de un grupo es la mayoritaria entre sus vídeos: la altura medida con `ffprobe`
    (D-040) si se ha analizado, o si no la etiqueta de resolución del nombre o la carpeta.
  - Bandas: `sd` por debajo de 720 líneas, `hd` de 720 a 1080 y `4k` de 1440 en adelante. Como
    en D-041, la anchura cubre los formatos panorámicos: 1200 píxeles o más ya es `hd` (un 720p
    panorámico tiene unas 536 líneas) y 3200 o más, `4k`.
  - Sin resolución conocida, la condición no se cumple.
  - Se evalúa por grupo, es decir, por variante. Si una obra tiene variantes en bibliotecas
    distintas, el layout `versions` (D-042) solo junta las que quedan en la misma.

### D-060: Anime según el proveedor
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:**
  - Una obra es anime si el proveedor la da como animación y su idioma original es el japonés:
    - TMDB: género 16 (*Animation*) y `original_language` `ja`;
    - TheTVDB: género *Anime*, o *Animation* con idioma original `jpn`.
  - Si la identificación no tiene esos datos, no es anime. La condición `sources` cubre a quien
    prefiera decidirlo por carpeta.

### D-061: Lo infantil lo separa Jellyfin, con la calificación por edades en el NFO
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:**
  - nas-sort no decide qué es infantil ni tiene una biblioteca *Infantil*. Escribe la
    calificación por edades de cada obra en su `tvshow.nfo` o `movie.nfo` (`<mpaa>`), y el control
    parental de cada usuario de Jellyfin hace el resto: calificación máxima y bloquear lo que no
    tiene calificación.
  - Ajuste `rating_country` (`ES` por defecto). Se usa la calificación de ese país. Si no hay, la
    de `US`. Si tampoco hay, el NFO no lleva ninguna, y un perfil infantil con *bloquear sin
    calificación* no la ve.
  - El valor lleva el prefijo del país: `<mpaa>ES-7</mpaa>`, `<mpaa>US-TV-Y7</mpaa>`. Jellyfin
    (`LocalizationManager.GetRatingScore`) busca un valor con prefijo en la tabla de ese país.
    Sin prefijo, un número como `7` lo lee como una edad sin país. Un valor que no está en
    ninguna tabla cuenta como sin calificar. Si el valor ya lleva `/` (`A/i`), se escribe tal
    cual, porque Jellyfin no lee prefijos en esos valores.
  - El género (*Animation*, *Family*, *Kids*) nunca sirve de calificación: un anime inocente
    calificado `TV-14` se queda en `TV-14`.
  - Datos: TMDB `content_ratings` (series) y `release_dates` (películas; manda el estreno en
    cines); TheTVDB `contentRatings` de la ficha extendida, con el país pasado a dos letras.
  - Los géneros, el idioma y las calificaciones se guardan por obra en `work_info` al descargar el
    catálogo, y se refrescan a los 30 días. El trabajo `classify` rellena las obras ya
    identificadas. Si el proveedor falla por algo que no es la clave, la identificación sigue.
- **Alternativas:**
  - Una biblioteca *Infantil* por calificación. Se descarta: Jellyfin ya filtra por usuario, y
    una carpeta aparte obliga a duplicar la decisión y a mover obras al cambiar de criterio.
  - Dejar que Jellyfin descargue la calificación. Se descarta como única vía: depende de los
    ajustes de cada biblioteca, y el NFO la fija de forma explicable.

## Risks / Trade-offs

- Muchas obras no tienen calificación en el país elegido. El respaldo de EE. UU. ayuda, pero lo que
  no tiene ninguna queda sin calificar, y un perfil infantil con *bloquear sin calificación* no lo
  ve. Es a propósito: es mejor un falso negativo que un anime para adultos en el perfil de los
  niños.
- Si Jellyfin tiene la descarga de metadatos activada, puede completar o cambiar la calificación
  del NFO. La guía explica qué opción dejar para que mande el NFO.
- Cambiar las reglas después de aplicar no mueve nada. Lo dice la interfaz, junto a la vista
  previa.
- Rellenar los datos de las obras ya identificadas hace una petición por obra, que la caché evita
  repetir.
