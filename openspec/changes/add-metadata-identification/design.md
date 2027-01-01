# Design

## Context

La identificación hace cientos o miles de peticiones HTTP, lentas y limitadas por el proveedor. La
BD no puede quedar bloqueada mientras tanto (D-010: nada de E/S dentro de una transacción). Las
claves de API son del usuario y no pueden salir en logs, respuestas ni caché (regla 6). Jellyfin
del dueño del NAS puede no estar bien identificado: es justo el problema que resolvemos.

Endpoints contrastados con la documentación oficial (2027-01-01):

- TMDB v3 `https://api.themoviedb.org/3`: `search/tv` (`query`, `first_air_date_year`,
  `language`, `page`), `search/movie` (`query`, `year`), `tv/{id}` (`seasons[]` con
  `season_number`, `episode_count`), `tv/{id}/season/{n}` (`episodes[]` con `episode_number`,
  `season_number`, `name`, `air_date`), `tv/{id}/alternative_titles` (`results[]` con `title`,
  `iso_3166_1`), `tv/{id}/episode_groups` (`results[]` con `id`, `name`, `type`; tipo 2 =
  absoluto, 3 = DVD), `tv/episode_group/{id}` (`groups[]` con `order`, `episodes[]` con `order`,
  `season_number`, `episode_number`), `movie/{id}`. Autenticación por `api_key` o por token de
  lectura `Bearer`. Límite orientativo ~40 req/s; se respeta `429`.
- TheTVDB v4 `https://api4.thetvdb.com/v4`: `POST /login {apikey, pin?}` → `data.token` (1 mes),
  `GET /search?query&type=series&year`, `GET /series/{id}/episodes/{season-type}?page=N` con
  `season-type` en `default|official|dvd|absolute|alternate|regional`. Los campos de cada
  resultado no se pudieron verificar del todo: el cliente lee con tolerancia (`tvdb_id`/`id`,
  `name`, `year`, `aliases`, `translations`; `seasonNumber`, `number`, `absoluteNumber`, `name`).
- Jellyfin `GET /Items?recursive=true&includeItemTypes=Series,Movie,Episode&fields=Path,ProviderIds`
  → `Items[]` (`Id`, `Name`, `OriginalTitle`, `Type`, `Path`, `SeriesName`, `SeriesId`,
  `ParentIndexNumber`, `IndexNumber`, `IndexNumberEnd`, `ProductionYear`, `ProviderIds`),
  `TotalRecordCount`. No se ha podido confirmar si `Path` se oculta a usuarios sin permisos: la
  importación funciona con y sin rutas. `/Library/VirtualFolders` exige administrador: no se usa.

## Decisions

### D-029: Cliente HTTP síncrono con caché y límite de ritmo por proveedor
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Contexto:** los trabajos corren en hilos del gestor de trabajos; la caché está en `cache.db`.
- **Decisión:** `httpx.Client` síncrono dentro del hilo del trabajo. Antes de cada petición se
  consulta la caché (lector de `cache.db`); la respuesta se guarda con el escritor de `cache.db`
  en una transacción aparte, sin red dentro. Límite de ritmo por proveedor con cubo de fichas
  (`metadata_rate_per_s`), reintentos con espera en `429` y `5xx` (respeta `Retry-After`).
  Caducidad: búsquedas 1 día, fichas y episodios 7 días. La clave de la caché se calcula sin la
  clave de API; TMDB usa cabecera `Authorization: Bearer` si la clave es un token de lectura y
  `api_key` si es una clave v3, que nunca se guarda en la URL de la caché.
- **Alternativas:** `httpx.AsyncClient` en el bucle de FastAPI (mezcla trabajos largos con la
  API), una librería de TMDB (no cubre TVDB y oculta la caché).
- **Consecuencias:** los tests usan un transporte de ficheros grabados que falla si se pide algo
  no grabado: ningún test sale a la red.

### D-030: Jellyfin es una pista, no la verdad
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Contexto:** la librería del NAS está mal identificada en Jellyfin; el desarrollador no tiene
  clave de API de ese Jellyfin, solo una sesión de usuario.
- **Decisión:** los IDs de Jellyfin (`ProviderIds.Tmdb`/`Tvdb`) entran como candidatos con una
  ventaja fija (+15) y pasan por la misma puntuación que el resto. Se aceptan dos fuentes: el JSON
  de `/Items` descargado desde el navegador por cualquier usuario (`POST /api/jellyfin/import`)
  y la consulta directa con URL y token (de API o de sesión). El emparejamiento con grupos usa la
  ruta si existe (por los últimos componentes, porque Jellyfin puede ver otra raíz) y si no, el
  nombre normalizado.
- **Consecuencias:** un Jellyfin equivocado no puede imponer una identificación; sirve sin
  permisos de administrador.

### D-031: Identificación compartida por variantes y catálogo en `library.db`
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Contexto:** `dragonball HD` y `dragonball SD` son la misma serie; la matriz compara variantes.
- **Decisión:** se identifica una vez por `(series_key, media_type)` y se aplica a todos los
  grupos hermanos sin identificación manual. El catálogo de episodios de cada
  `(proveedor, id, orden)` se guarda en `catalog_series` y `catalog_episodes` de `library.db`, para
  que la matriz sea una consulta y no dependa de la red ni de la caché desechable.
- **Consecuencias:** separar una variante en otra serie es una corrección manual de su
  identificación.

### D-032: Orden de episodios por serie y mapeo por número, absoluto y título
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Contexto:** el anime catalán va en absoluto; TMDB agrupa por temporadas; Jellyfin debe usar
  el mismo orden.
- **Decisión:** cada identificación fija un orden: `aired`, `dvd`, `absolute` (TVDB) o
  `group:<id>` (grupo de episodios de TMDB). El absoluto se calcula acumulando las temporadas ≥ 1
  del orden elegido si el proveedor no lo da. El mapeo prueba, en este orden: número
  `SxxEyy` existente en el catálogo; absoluto; título del episodio (`rapidfuzz`, ≥ 85) en todos los
  idiomas del catálogo. Si número y título apuntan a episodios distintos, gana el número con
  confianza baja. Un mapeo manual (`author = user`) nunca se recalcula.
- **Consecuencias:** cambiar el orden de una serie recalcula sus mapeos automáticos.

### D-033: Por debajo del umbral, propuesta en vez de identificación
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Contexto:** PLAN §7.5: nada por debajo del umbral entra en un plan sin confirmación.
- **Decisión:** si el mejor candidato no llega a `identify_threshold` o su ventaja sobre el
  segundo es < 5 puntos, se guarda una propuesta `identification` (autor `auto`) con los tres
  mejores candidatos y el grupo pasa a `review`. Aceptarla crea la identificación con autor `user`.
  Volver a identificar no duplica propuestas pendientes del mismo grupo.
- **Consecuencias:** la misma tabla sirve para las propuestas de la IA (fase 7).

## Puntuación

`score = 100 × similitud + año + episodios + jellyfin`, acotado a 0–100:

- similitud: 100 si algún título coincide exactamente tras normalizar (también sin espacios:
  `dragonball` = `Dragon Ball`); si no, el máximo de `token_sort_ratio` entre el nombre del grupo
  (y los títulos vistos en los ficheros) y cada título del candidato (nombre, original,
  alternativos, traducidos), con tope 94. El tope evita que `Dragon Ball` empate con
  `Dragon Ball Z` por una letra y deje la decisión al margen.
- año: mismo año +10; ±1 +5; otro año −15; sin año 0.
- episodios: si el grupo tiene más episodios que el candidato ×1,2, −20.
- jellyfin: +15 si Jellyfin da ese ID para ese grupo.

## Esquema (migración 4)

- `catalog_series(provider, provider_id, ordering, title, original_title, year, media_type,
  titles_json, fetched_at)`, PK `(provider, provider_id, ordering)`.
- `catalog_episodes(provider, provider_id, ordering, season, episode, absolute, titles_json,
  air_date)`, PK `(provider, provider_id, ordering, season, episode)`, índice por absoluto.
- `jellyfin_items(item_id, type, name, original_title, series_id, series_name, path, year,
  season, episode, episode_end, tmdb, tvdb, origin, imported_at)`.
- `identifications`: columnas `title` y `year`.
- Índices `mappings_group(group_id, season, episode)` y `proposals_target(kind, target, status)`.

## Bloqueos

Cada petición HTTP ocurre fuera de transacción; el trabajo guarda resultados por serie en una
transacción corta. La matriz se lee en una sola lectura paginada por grupo.
