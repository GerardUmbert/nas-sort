# Plan

Un plan es la lista exacta de operaciones que crearían la librería ordenada: carpetas, symlinks,
copias de subtítulos y carátulas, y NFO. **Generarlo no escribe nada.** Se puede generar para una
serie (desde su detalle) o para todas las identificadas (desde *Plan*).

## Qué entra

- Grupos identificados que no estén ignorados.
- De cada grupo, los vídeos asignados a un episodio con confianza suficiente. Los que no tienen
  episodio o tienen un mapeo dudoso quedan fuera y se cuentan en el resumen.
- Los subtítulos cuyo nombre coincide con un vídeo enlazado (`01.srt`, `01.ca.srt`,
  `01.es.forced.srt`).
- Las carátulas con nombre conocido en la carpeta del grupo (`folder`, `poster` y `cover` pasan a
  ser `poster`; `fanart`, `backdrop` y `background`, `fanart`).
- Solo se copian ficheros de hasta 20 MB; los vídeos nunca se copian.

## Layouts

=== "Una carpeta por variante (split)"

    Por defecto. Cada variante es una serie aparte en Jellyfin; su NFO lleva el título con la
    variante (`Dragon Ball Z [HD]`).

    ```text
    Series/
      Dragon Ball Z (1989) [tmdbid-N] - HD/
        tvshow.nfo
        Season 01/
          Dragon Ball Z S01E01.mkv        → symlink al original
          Dragon Ball Z S01E01.ca.srt     (copia)
      Dragon Ball Z (1989) [tmdbid-N] - SD/
        tvshow.nfo
        Season 01/
          Dragon Ball Z S01E01.avi        → symlink al original
    ```

    Si una obra solo tiene una variante, la carpeta no lleva sufijo.

=== "Variantes como versiones (versions)"

    Una carpeta por obra; los vídeos de cada episodio llevan una etiqueta, y Jellyfin los muestra
    como versiones del mismo episodio. La etiqueta es la calidad medida por `ffprobe`
    (ver [calidad](calidad.md)) o, si no se ha analizado, la variante.

    ```text
    Series/
      Dragon Ball Z (1989) [tmdbid-N]/
        tvshow.nfo
        Season 01/
          Dragon Ball Z S01E01 - 1080p.mkv
          Dragon Ball Z S01E01 - 480p.avi
    ```

    Las ediciones distintas (Z y Kai) son obras distintas y nunca se juntan. Pruébalo con una serie
    antes de usarlo en toda la librería.

Películas, en los dos layouts:

```text
Movies/
  La peli (2004) [tmdbid-N]/
    movie.nfo
    La peli (2004).avi                 → symlink
    La peli (2004) - part1.avi         (si son varias partes)
```

Especiales en `Season 00`. Multiepisodios como `S01E01-E02`.

Los **extras** (lo que hay en `Extras/`, `Featurettes/`, `Trailers/`, `Behind the Scenes/`… y los
openings y endings sin créditos, `NCOP` y `NCED`) van a la carpeta `extras/` de la serie o la
película, con su nombre original. Jellyfin los muestra aparte, no como episodios. No hace falta
mapearlos.

```text
Series/
  Fortalesa de Ferro (2016) [tvdbid-N]/
    Season 01/…
    extras/
      [DB]Fortalesa de Ferro_-_NCOP01_(10bit_BD1080p_x265).mkv     → symlink
      [DB]Fortalesa de Ferro_-_NCOP01_(10bit_BD1080p_x265).en.ass  (copia)
```

Los especiales con decimales (`12.5`) van a la temporada 0, pero sin número: asígnalos en la
matriz de episodios, porque el especial 12 del catálogo casi nunca es el 12.5.

## Bibliotecas

Sin más, las series van a `Series/` y las películas a `Movies/`. En
[*Ajustes → Organización*](ajustes.md#organizacion) puedes repartirlas en más carpetas, todas
dentro de la misma raíz de destino, para tener en Jellyfin una biblioteca por carpeta:

```text
/dest/
  Series/        → biblioteca de series
  Anime/         → biblioteca de series
  Movies/        → biblioteca de películas
  Movies 4K/     → biblioteca de películas
```

Cada variante va a la carpeta de la primera regla que encaja. Con el layout *versions*, solo se
juntan como versiones las variantes que acaban en la misma biblioteca: una película con una
variante 4K y otra 1080p, y una regla *Movies 4K*, queda con una carpeta en cada biblioteca.

Cambiar las reglas no mueve nada de lo que ya está aplicado: el próximo plan usa las nuevas. Para
pasar una librería aplicada a las bibliotecas nuevas, deshaz la ejecución y aplica el plan nuevo.

## Calificación por edades y perfiles infantiles

nas-sort no decide qué es infantil. Escribe la calificación por edades de cada obra en su
`tvshow.nfo` o `movie.nfo`, y el control parental de Jellyfin hace el resto:

```xml
<tvshow>
  <title>Bola de Drac Z</title>
  <year>1989</year>
  <mpaa>ES-7</mpaa>
  …
```

- Se usa la calificación del país de *Ajustes → Organización* (España por defecto). Si la obra no
  tiene, la de EE. UU. (`US-TV-Y7`, `US-PG-13`). Si tampoco hay, el NFO no lleva ninguna.
- El prefijo del país hace que Jellyfin la busque en la tabla de ese país. Los valores con barra,
  como `A/i`, van tal cual porque Jellyfin no lee prefijos en ellos.
- El género nunca cuenta: un anime *Animation* calificado `TV-14` se queda en `TV-14`.
- La calificación viene de TMDB o TheTVDB. Las obras identificadas antes de esta versión no la
  tienen hasta que pulsas *Descargar géneros y calificaciones* en *Ajustes → Organización*.

En Jellyfin:

1. En cada biblioteca, deja el lector de metadatos *Nfo* activado y en primer lugar.
2. En el perfil de cada niño (*Panel de control → Usuarios → Control parental*), elige la
   calificación máxima y marca *bloquear los elementos sin calificación o con una que no se
   reconoce* para series y películas.

Así lo que no tiene calificación no aparece en el perfil infantil. Es a propósito: es mejor que
falte una serie a que aparezca un anime para adultos.

## Nombres

- Se sustituyen los caracteres que no admiten Windows, SMB o Jellyfin: `< > : " / \ | ? *`.
- Cada nombre cabe en 255 bytes (en UTF-8 los acentos ocupan dos). Si no cabe, se acorta el título
  y la operación lleva el aviso *nombre acortado*.
- El identificador en el nombre de la carpeta (`[tmdbid-N]`, `[tvdbid-N]`) y el NFO hacen que
  Jellyfin no tenga que adivinar la obra.

## Conflictos

Un plan con conflictos queda **bloqueado** y no se puede aplicar:

- dos operaciones irían al mismo destino, también si solo se diferencian en mayúsculas y
  minúsculas (Jellyfin y SMB no las distinguen bien);
- la ruta completa pasaría de 4096 bytes.

Si al aplicar el destino ya existe y no es lo que pondría nas-sort, esa operación falla: nunca se
sobrescribe.

En el detalle del plan, *Carpetas* resume las operaciones por carpeta y *Solo operaciones con
conflicto o aviso* las filtra.

## Exportar

Desde el detalle del plan:

| Formato | Para qué |
| --- | --- |
| CSV | Revisarlo en una hoja de cálculo: operación, destino, origen, tamaño, conflicto y aviso |
| JSON | Procesarlo con otras herramientas |
| `sh` | Un script con los `mkdir`, `ln -s` y `cp` equivalentes. Nunca sobrescribe |

El plan es **determinista**: los mismos datos dan las mismas operaciones y el mismo hash. Cuando
aplicas, se aplica exactamente el plan que has revisado.
