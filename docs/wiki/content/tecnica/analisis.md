# Análisis e identificación

Del fichero escaneado a "esto es el episodio 5 de la temporada 2 de tal serie", en cuatro pasos.
Parser, agrupación, puntuación y mapeo son **funciones puras**: no tocan la BD ni el disco, y se
prueban con tablas de nombres.

```mermaid
flowchart LR
  F[files] --> P[Parser<br/>parser.py] --> G[Agrupación<br/>grouping.py] --> I[Identificación<br/>identify.py + scoring.py] --> M[Mapeo<br/>mapping.py] --> X[Matriz]
```

## Parser

`services/parser.py` (D-026) lee nombres de fichero y de carpeta. Reglas propias, sin librerías
externas. Cada resultado guarda la **regla** que ganó y una **confianza**, para explicarlo en la
interfaz.

Si cambias las reglas, sube `PARSER_VERSION`: al arrancar se reanaliza todo.

### Episodios

Se prueban en orden; gana la primera que encaja:

| Regla | Ejemplos | Confianza |
| --- | --- | --- |
| `SxxEyy` | `S01E05`, `s1e5`, `S01E01-E02`, `S2009E03` | 0,97 |
| `NxNN` | `2x05`, `1x01-02` | 0,95 |
| `TNEyy` | `T2E05`, `Temporada 2 Capítol 5`, `Season 1 Ep 3` | 0,93 |
| `palabra` | `Capítol 12`, `Capítulo 12`, `Episodi 3`, `Ep. 4`, `E07`, `Cap 5 a 6` | 0,85 |
| `absoluto` | `Dragon Ball Z 153`, `001-002` (anime): un único número suelto | 0,75 |
| `absoluto-ambiguo` | Varios números sueltos; se elige el que va tras un guion o el último | 0,6 |
| `numero-inicial` | El número va al principio (`01.avi`, `12 - El retorn.avi`), o la carpeta numera por delante (ver *Agrupación*) | 0,75 o 0,6 |
| `decimal` | `12.5`: especial entre episodios; temporada 0 y sin número (D-053) | 0,5 |
| `extra` | `NCOP`, `NCED` o `Creditless` en el nombre: es un extra (D-054) | 0,9 |
| `pelicula` | Sin número de episodio y con año: se trata como película | 0,8 |
| `sin-numero` | Sin número ni año | 0,5 |

Un número que es un año (`1989`) o una resolución (`1080p`) no cuenta como episodio, y un rango
solo vale si es corto (`001-002`, no el `1-2` de *Ranma 1-2*). Un sufijo de copia al final
(` (1)`, `_2`) no cuenta si el nombre tiene otro número (D-052): `10 Submarinista (1).mkv` es el 10,
pero `Serie_2.mkv` sigue siendo el 2.

Las carpetas de temporada (`Temporada 2`, `Season 02`, `S2`, `T2`, `Saison`, `Stagione`) aportan la
temporada; las de especiales (`Specials`, `Especiales`, `OVA`, `Season 0`) la temporada 0. Las de
extras (`Extras`, `Featurettes`, `Trailers`, `Behind the Scenes`, `Deleted Scenes`, `Interviews`,
`Bonus`, `Making of`) no son una temporada: lo que tienen dentro directamente son extras
(`carpeta-extras`, D-054).

### Etiquetas

Los tokens conocidos se separan del título y se guardan como etiquetas:

| Categoría | Ejemplos |
| --- | --- |
| Resolución | `2160p`/`4k`, `1080p`, `720p`, `576p`, `480p`, `HD`, `SD` |
| Fuente | `BD`/`bluray`/`remux`, `DVD`/`dvdrip`, `TV`/`hdtv`/`tdt`, `WEB`/`web-dl`, `VHS` |
| Idioma | `català`/`cat`/`valencià`, `castellano`/`esp`, `latino`, `japonés`, `english`, `VOSE`, `dual`, `multi` |
| Edición | `Remaster`/`remasteritzat`, `Sin censura`/`uncut`, `Extended`, `Director's cut`, `Sample` |
| Códec y audio | `x264`, `x265`/`HEVC`, `XviD`, `DivX`, `10bit`, `AAC`, `AC3`, `DTS`, `FLAC`, `5.1` |

Los tokens cortos y ambiguos (`cat`, `esp`, `tv`, `hd`, `dual`…) solo cuentan en mayúsculas o entre
corchetes y paréntesis. También se reconocen años, CRC de anime (`[A1B2C3D4]`) y los sufijos de
subtítulos: idioma (`ca`, `es`, `es-419`, `en`, `ja`, `fr`, `de`, `it`, `pt`) y marcas (`forced`,
`default`, `sdh`, `cc`, `hi`, `full`, `signs`).

## Agrupación

`services/grouping.py` (D-027, D-028) reparte los vídeos en **series × variantes**:

1. La carpeta del grupo es la del vídeo, subiendo mientras sea una carpeta de temporada o la
   carpeta de extras que lo contiene.
2. Si el nombre de esa carpeta, sin etiquetas ni años, queda vacío o sus palabras ya están en el
   del padre, la **serie es el padre** y la carpeta aporta la **variante**
   (`Dragon Ball Z/HD` → serie *Dragon Ball Z*, variante *HD*).
3. Si no, la carpeta es la serie y sus etiquetas, la variante (`dragonball HD`).
4. En carpetas planas, los vídeos sueltos con títulos distintos se separan por título. Los de las
   subcarpetas de temporada y de especiales de una carpeta con nombre de serie son de esa serie,
   aunque su título sea otro (`Serie (2010)/Specials/Serie x2 - 04.5.mp4`, D-055).
5. Las carpetas antecesoras aportan contexto, por ejemplo el idioma (`anime catala`).
6. Si una serie tiene dos carpetas con la misma temporada (`Season 01` y `Season 01 Catala`), la
   que lleva etiquetas aporta una variante (`ca`). Una temporada sola con etiquetas
   (`Season 2 [720p]`) no crea variante (D-056).

**Número inicial por consenso (D-052).** Antes de agrupar, se mira cada carpeta: si tiene al menos
3 vídeos que empiezan por un número y esos números son distintos en al menos el 80 % de ellos, el
número inicial es el episodio de todos los que se habían leído como número suelto. Así
`06 La batalla de Ciutat-3.mkv` es el 6 y no el 3. Si todos empiezan igual (`86 Vuitanta 01`,
`86 Vuitanta 02`), el número es del título y no cambia nada.

**Extras (D-054).** Van al grupo de la serie de su carpeta (o a su película, si solo hay una) con
rol `extra`. No se identifican, no se mapean, no se analizan con `ffprobe` y no cuentan como
episodios. Si la carpeta no tiene ningún grupo, el vídeo se trata como película.

Los subtítulos e imágenes van con los vídeos de su carpeta. Lo que edita el usuario (nombre,
variante, uniones y separaciones) queda con su autor y no se pisa al reanalizar.

## Identificación

`services/identify.py` busca cada **familia** (las variantes de una misma obra) en los
proveedores. Toda la red ocurre fuera de transacciones: se lee de la BD, se consulta a los
proveedores y se guarda el resultado de cada familia en una transacción corta (D-010, D-029).

- Proveedores: TMDB (`api.themoviedb.org/3`) y TheTVDB v4 (`api4.thetvdb.com/v4`), con caché en
  `cache.db`, límite de peticiones por segundo y reintentos con espera.
- Se busca con los nombres de la carpeta y de los ficheros, en los idiomas de *Ajustes*.
- Las pistas de Jellyfin marcan los candidatos que Jellyfin ya asocia a esa carpeta.

### Puntuación

`services/scoring.py`, por candidato (de 0 a 100):

| Factor | Efecto |
| --- | --- |
| Parecido del título con cualquiera de sus títulos (alternativos y traducciones) | Base |
| Mismo año | +10 |
| Año con un año de diferencia | +5 |
| Año más lejano | −15 |
| La serie tiene bastantes más episodios detectados que el candidato (más de un 20 %) | −20 |
| Pista de Jellyfin | +15 |

Decisión:

- **Identificar** (autor `auto`) si el mejor llega al umbral (`identify_threshold`, 80 por defecto)
  y saca al menos **5 puntos** al siguiente candidato **del mismo proveedor**. La misma obra en TMDB
  y en TheTVDB no cuenta como ambigüedad.
- Si no, **proponer** los mejores candidatos.
- Las identificaciones con autor `user` o `ai` no las cambia una automática.

## Mapeo de episodios

`services/mapping.py` (D-032) asigna cada vídeo a un episodio del catálogo del proveedor, según el
orden elegido:

| Método | Cuándo | Confianza |
| --- | --- | --- |
| `number` | Temporada y episodio existen en el catálogo | 1,0 |
| `absolute` | Número absoluto (o un `S01E153` en una serie de varias temporadas) | 0,95 (0,85) |
| `title` | El título del episodio se parece al del catálogo, al menos un 85 % | el parecido |
| `manual` | Lo asignó el usuario o se aceptó una propuesta | — |

El título también contrasta el número:

- Si número y título señalan el mismo episodio, la confianza sube a 1,0.
- Si el título (≥ 90 %) señala otro episodio, la confianza baja a 0,6: no entra en el plan hasta
  revisarlo.

Los mapeos por debajo de 0,8 se marcan como **baja confianza** y quedan fuera del plan. Los manuales
(autor `user` o `ai`) no se recalculan.

## Matriz

Para cada episodio del catálogo y cada variante, la celda es:

- `present`: un fichero;
- `missing`: ninguno;
- `duplicate`: varios ficheros;
- `conflict`: varios, con un multiepisodio de por medio;
- `low`: de baja confianza.
