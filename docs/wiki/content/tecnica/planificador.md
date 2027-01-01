# Planificador

`services/planner.py` (D-034, D-035, D-036; layout `versions`: D-042; extras: D-054; bibliotecas y calificación: D-058, D-061) convierte los grupos
identificados y sus mapeos en una lista de operaciones. Es **puro** (no toca BD ni disco) y
**determinista**: los mismos datos dan las mismas operaciones, en el mismo orden, y el mismo hash.

`services/plans.py` lee de la BD, llama al planificador en un trabajo de fondo (`plan`) y guarda
el plan (`plans`) y sus operaciones (`plan_ops`) en lotes.

## Entrada y salida

```mermaid
flowchart LR
  G["PlanGroup<br/>obra, proveedor, id, año,<br/>variante, ficheros mapeados"] --> B[build_plan]
  Q["calidad por fichero<br/>(layout versions)"] --> B
  L["biblioteca y calificación<br/>por grupo"] --> B
  B --> P["Plan<br/>ops, stats, hash, blocked"]
```

Cada operación (`Op`) es una de:

| Operación | Destino | Carga |
| --- | --- | --- |
| `mkdir` | Carpeta relativa a la raíz de destino | — |
| `symlink` | Nombre del enlace | `target`: ruta absoluta del original, `size` |
| `copy_small_file` | Nombre de la copia | `source`: ruta absoluta, `size` |
| `write_nfo` | `tvshow.nfo` o `movie.nfo` | `content`: el XML |

## Algoritmo

1. Agrupa los grupos por **obra y biblioteca** (`media_type`, carpeta de la biblioteca, proveedor,
   id). Las variantes de una obra se ordenan por variante e id. Dos variantes en bibliotecas
   distintas son obras distintas para el plan, también en el layout `versions`.
2. Calcula el **sufijo de variante** de cada grupo: vacío si la obra solo tiene una; si dos
   variantes se llaman igual, se añade el id del grupo.
3. Por cada grupo:
    - Carpeta base: `Título (año) [<proveedor>id-<id>]`, con el sufijo ` - Variante` en el layout
      `split`.
    - **Series:** `tvshow.nfo` (con `[Variante]` en el título si hay sufijo), y cada vídeo mapeado
      con confianza ≥ 0,8 en `Season NN/Título SxxEyy[-Ezz][ - etiqueta].ext`.
    - **Películas:** `<biblioteca>/Título (año) [tmdbid-N]/`, `movie.nfo` y `Título (año)[ - partN].ext`.
    - La biblioteca es `PlanGroup.library` (vacía: `Series` o `Movies`). Si `PlanGroup.rating`
      tiene valor, el NFO lleva `<mpaa>`.
    - **Extras** (rol `extra`, D-054): `<carpeta de la obra>/extras/<nombre original saneado>`,
      sin mapeo ni umbral de confianza. Sus subtítulos los siguen como los de un episodio.
    - **Subtítulos:** se copian si su nombre, quitando idioma y marcas, coincide con el de un vídeo
      enlazado de su carpeta; toman el nombre del enlace más `.idioma.marcas.ext`.
    - **Carátulas:** `folder`/`poster`/`cover` → `poster.ext` y `fanart`/`backdrop`/`background` →
      `fanart.ext`, solo si están en la carpeta del grupo. Una sola por carpeta.
    - Nada de más de 20 MB se copia.
4. En el layout `versions`, todas las variantes comparten carpeta y cada vídeo lleva una etiqueta
   de versión: la calidad medida, o la variante; si dos coinciden en un episodio, se desambiguan.
5. Se añaden los `mkdir` de todas las carpetas, se marcan los conflictos, se ordena y se calcula el
   hash.

## Nombres

- `sanitize()` sustituye `< > : " / \ | ? *` y los caracteres de control, y compacta espacios.
- `fit()` acorta el título para que el nombre completo quepa en **255 bytes** UTF-8, conservando
  el sufijo (`S01E01.mkv`); la operación queda con el aviso *nombre acortado*.

## Conflictos

`_mark_conflicts()`:

- Dos operaciones con el mismo destino **sin distinguir mayúsculas** son conflicto
  (`mismo destino: …`).
- Una ruta completa de más de **4096 bytes** es conflicto.

Un plan con conflictos queda `blocked` y el preflight no deja aplicarlo.

## Hash

`plan_hash()` es un SHA-256 de la lista canónica de operaciones: operación, destino, objetivo u
origen, tamaño, fecha de modificación, hash del contenido y conflicto. El journal guarda el hash
del plan que se aplicó.

## Resumen

`stats` cuenta series, películas, enlaces, copias, NFO, carpetas, conflictos, avisos y bytes
enlazados, y también lo que se queda fuera: grupos sin identificar o ignorados, vídeos sin
episodio, mapeos dudosos, subtítulos sin vídeo, imágenes sin nombre conocido y ficheros demasiado
grandes.

## Exportaciones

`GET /api/plans/{id}/export?fmt=csv|json|sh`. El script `sh` hace lo mismo con `mkdir -p`,
`ln -s`, `cat` y documentos *here-doc* para los NFO. Usa `set -eu` y `set -C`: `ln -s` falla si el
destino existe y las redirecciones no pisan ficheros, así que nunca sobrescribe. Las operaciones
con conflicto salen comentadas. La raíz se puede cambiar con la variable `DEST`.

## Bibliotecas y calificación

`services/libraries.py` decide la biblioteca de cada grupo antes de llamar al planificador:

- `facts()` lee de cada grupo identificado el tipo, la raíz, la variante, si su obra es anime
  (`work_info`) y la resolución: la banda mayoritaria de sus vídeos, por la medida de `media_info`
  si es del mismo fichero (tamaño y `mtime`) o por la etiqueta de `parses`; si ninguno la tiene, la
  etiqueta de la variante (D-059).
- `choose()` da la primera regla de `libraries` cuyo tipo coincide y cuyas condiciones se cumplen
  todas, o `Series`/`Movies` (D-058). Es puro, como la validación de `parse_rules()` y
  `check_folders()`.
- `pick_rating()` elige la calificación de `rating_country` o de `US` y le pone el prefijo del
  país (`ES-7`); un valor con `/` va sin prefijo (D-061).

Los géneros, el idioma original y las calificaciones se guardan en `work_info` al descargar el
catálogo de una obra (`IdentifyService.refresh_work_info`), con una caducidad de 30 días. Un
fallo del proveedor que no sea de clave solo se registra. El trabajo `classify` rellena las obras
identificadas que no los tienen; las peticiones son las mismas que las de la ficha, así que suelen
salir de la caché HTTP.
