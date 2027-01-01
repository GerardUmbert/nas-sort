# Proposal

## Why

Al pasar por el análisis el inventario de una librería de anime ya ordenada (83 series, unos 9.600
ficheros, nombres al estilo Sonarr), salieron cuatro fallos. Todos acaban en un plan erróneo o
bloqueado por colisiones:

- Un número dentro del título gana al número inicial: `06 La batalla de Ciutat-3 - Part II.mkv` se
  lee como el episodio 3, y `10 Submarinista (1).mkv` como el 1.
- Los especiales `12.5` se leen como el episodio 12.
- Los especiales de una secuela (`Serie x2 - 04.5`) dentro de `Serie/Specials/` se separan en otra
  serie porque su título es distinto.
- `Extras/` se trata como la temporada 0: películas recopilatorias y openings sin créditos
  (`NCOP`, `NCED`) acaban como especiales o sin episodio.
- `Season 01/` y `Season 01 Catala/` en la misma serie caen en el mismo grupo: cada episodio
  aparece dos veces y el plan choca.

## What Changes

- Parser:
  - Los sufijos de copia al final del nombre (` (1)`, `_2`) no cuentan como episodio.
  - Un número con `.5` (`12.5`) es un especial sin número: temporada 0, a mapear por título o a
    mano.
  - `NCOP`, `NCED` y `Creditless` marcan el vídeo como extra.
  - Las carpetas `Extras`, `Featurettes`, `Trailers`, `Behind the Scenes`, `Deleted Scenes`,
    `Interviews`, `Bonus` y `Making of` dejan de ser la temporada 0: lo que hay dentro son extras.
    `Specials`, `OVA` y `Season 0` siguen siendo la temporada 0.
  - Sube `PARSER_VERSION` a 2: se reanaliza todo al arrancar.
- Agrupación:
  - Si los vídeos de una carpeta empiezan por números distintos, ese número inicial es el
    episodio de todos.
  - Lo que está en subcarpetas de temporada o de especiales de una serie con nombre es de esa
    serie: la separación por título solo se hace con los ficheros sueltos de la carpeta.
  - Dos carpetas con la misma temporada que solo se distinguen por etiquetas
    (`Season 01` y `Season 01 Catala`) dan variantes distintas de la serie.
  - Los extras van al grupo de su serie con rol `extra`. No se identifican, no se mapean y no
    cuentan como episodios.
- Plan: los extras se enlazan en `<serie>/extras/` (o `<película>/extras/`) con su nombre original,
  y sus subtítulos los siguen.

Decisiones nuevas: D-052, D-053, D-054, D-055, D-056.

## Capabilities

### Modified Capabilities
- `media-parsing`: sufijos de copia, episodios `.5`, extras y carpetas de extras.
- `series-grouping`: número inicial por consenso, subcarpetas de temporada, temporadas dobladas y
  extras.
- `organization-plan`: carpeta `extras/`.

## Impact

- Código: `services/parser.py`, `services/grouping.py`, `services/planner.py`; la interfaz muestra
  los extras en la lista de "otros ficheros" del detalle de serie.
- Datos: reanálisis completo al arrancar (`PARSER_VERSION` 2). Las correcciones del usuario
  (`pinned`, `edited`) se conservan. Una serie con una temporada doblada pasa a tener una variante
  nueva.
- Sin operaciones nuevas en el FS Guard: los extras son enlaces como los demás.
