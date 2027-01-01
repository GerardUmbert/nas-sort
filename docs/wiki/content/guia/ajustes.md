# Ajustes

Hay dos tipos de configuración:

- **Variables del contenedor**, que se cambian en la plantilla de Unraid y necesitan reiniciar.
- **Ajustes de la interfaz**, que se guardan en `library.db` (en `/config`) y se aplican al momento.

## Variables del contenedor

| Variable | Por defecto | Uso |
| --- | --- | --- |
| `NASSORT_MODE` | `readonly` | `readonly`, `write` o `reorganize`. Cualquier otro valor arranca en solo lectura, con un aviso |
| `PUID` / `PGID` | `99` / `100` | Usuario y grupo con que corre el proceso y de lo que crea |
| `UMASK` | `002` | Permisos de lo que se crea |

Los modos:

| Modo | Qué puede escribir |
| --- | --- |
| `readonly` | Nada fuera de `/config` |
| `write` | La librería ordenada (`/dest`). Se niega a aplicar si algún origen montado se puede escribir |
| `reorganize` | Lo mismo que `write` y, además, mover los originales con las [reglas de reorganización](reorganizar.md). Exige el origen en `rw` |

Variables avanzadas (no hace falta tocarlas):

| Variable | Por defecto | Uso |
| --- | --- | --- |
| `NASSORT_CONFIG_DIR` | `/config` | Dónde viven las bases de datos y el journal |
| `NASSORT_SOURCE` | `/mnt/user/media` | Raíz de originales que se registra al arrancar (vacío = ninguna) |
| `NASSORT_DEST` | `/dest` | Raíz de librería ordenada que se registra al arrancar (vacío = ninguna) |
| `NASSORT_PORT` | `8737` | Puerto. Si lo cambias, cambia también el del host y el icono |

nas-sort corre siempre con **un solo worker**: si `WEB_CONCURRENCY` o `NASSORT_WORKERS` valen otra
cosa que `1`, no arranca (cada base de datos tiene un único escritor).

## Ajustes de la interfaz

| Ajuste | Por defecto | Uso |
| --- | --- | --- |
| Pausa entre carpetas al escanear (ms) | `0` | Frena el escaneo (0–5000) |
| Idiomas de búsqueda de metadatos | `ca-ES,es-ES,en-US` | Idiomas en que se buscan títulos y episodios, en orden de preferencia |
| Peticiones por segundo a cada proveedor | `4` | Límite hacia TMDB y TheTVDB (1–40) |
| Confianza mínima para identificar solo (%) | `80` | Por debajo, se crea una propuesta (50–100) |
| Clave de TMDB | — | Clave v3 o token de lectura |
| Clave de TheTVDB | — | Clave de API v4 |
| PIN de suscriptor de TheTVDB | — | Solo si tu clave lo pide |
| URL de Jellyfin | — | Para leer las pistas de Jellyfin |
| Token de Jellyfin | — | Clave de API o token de sesión de un usuario. Solo se lee |
| Token del servidor MCP | — | Vacío = MCP apagado |
| Permitir al agente lanzar análisis y decidir propuestas | No | Ver [MCP](mcp.md) |
| Permitir al agente aplicar, deshacer y reparar | No | Ver [MCP](mcp.md) |
| Permitir al agente mover los ficheros originales | No | Ver [MCP](mcp.md) |
| Pausa entre operaciones al aplicar (ms) | `0` | Frena la aplicación (0–5000) |
| Comprobar los enlaces automáticamente | No | Ver [comprobación programada](aplicar.md#comprobacion-programada) |
| Cuándo comprobar los enlaces | `0 4 * * 0` | Cron de 5 campos, hora del contenedor (`TZ`) |

Las claves y los tokens se muestran solo como *configurado* o *sin configurar*: nunca se devuelven
por la API, ni por el MCP, ni salen en los logs.

## Organización

Aquí decides en qué carpeta de la librería ordenada acaba cada obra (ver
[bibliotecas](plan.md#bibliotecas)) y de qué país es la calificación por edades del NFO (ver
[perfiles infantiles](plan.md#calificacion-por-edades-y-perfiles-infantiles)).

Cada regla tiene una carpeta, un tipo (series o películas) y condiciones opcionales. Se tienen que
cumplir todas:

| Condición | Encaja si… |
| --- | --- |
| Resolución | La mayoría de los vídeos de la variante son SD (menos de 720 líneas), HD (720–1080) o 4K (1440 o más). Se usa la medida de [calidad](calidad.md) o, si no se ha analizado, la etiqueta del nombre (`1080p`, `[SD]`). Sin resolución conocida, no encaja |
| Anime | El proveedor la da como animación japonesa: en TMDB, género *Animation* e idioma original japonés; en TheTVDB, género *Anime* |
| Origen | La obra está en una de las raíces de originales que marques (puedes marcar varias; sin ninguna, da igual) |
| Etiqueta de variante | La variante lleva esa palabra (`ca`, `latino`, `remastered`) |

- Gana la **primera** regla que encaja. Ordénalas con las flechas: las más concretas, arriba.
- Lo que no encaja con ninguna va a `Series` o `Movies`.
- Para una «o», crea dos reglas con la misma carpeta (por ejemplo, anime según TMDB **o** lo de la
  raíz `/mnt/user/anime`).
- Las carpetas son relativas a la raíz de destino. No pueden tener `..`, y una carpeta de series no
  puede estar dentro de una de películas ni al revés. Si una está dentro de otra del mismo tipo
  (`Movies` y `Movies/4K`), se guarda con un aviso: una biblioteca de Jellyfin en `Movies` vería
  también las de `Movies/4K`. Mejor carpetas hermanas, como `Movies` y `Movies 4K`.
- La **vista previa** cuenta cuántos grupos irían a cada carpeta con las reglas del editor, antes
  de guardarlas.
- *Descargar géneros y calificaciones* rellena los datos de las obras ya identificadas. Sin ellos
  no funcionan las reglas de anime ni la calificación del NFO. Las obras que identificas a partir
  de ahora los traen solos.
