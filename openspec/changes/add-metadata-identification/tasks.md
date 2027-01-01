# Tasks

> Ningún test sale a la red: respuestas grabadas (sintéticas, con la forma documentada) y un
> transporte que falla ante cualquier petición no grabada.

## 1. Cliente HTTP

- [x] 1.1 Cliente con caché en `cache.db`, cubo de fichas, reintentos y claves fuera de la caché; tests
- [x] 1.2 Transporte de fixtures para tests

## 2. Proveedores

- [x] 2.1 TMDB: búsqueda, ficha, temporadas, títulos alternativos, grupos de episodios, películas; tests
- [x] 2.2 TheTVDB: login, búsqueda, episodios por orden con paginación; tests
- [x] 2.3 Jellyfin: consulta paginada de `/Items` y parseo tolerante; tests

## 3. Identificación

- [x] 3.1 Migración 4; test
- [x] 3.2 Puntuación y decisión (umbral, margen, hermanos); tests
- [x] 3.3 Propuestas: crear sin duplicar, aceptar, rechazar; tests
- [x] 3.4 Identificación manual y búsqueda; tests
- [x] 3.5 Trabajo `identify` (todo, una raíz o unos grupos), sin claves → mensaje; tests

## 4. Mapeo y matriz

- [x] 4.1 Catálogo por orden con absoluto calculado; tests
- [x] 4.2 Mapeo número → absoluto → título; manual respetado; tests
- [x] 4.3 Matriz con estados; tests

## 5. Jellyfin

- [x] 5.1 Importación del JSON con validación previa; tests
- [x] 5.2 Emparejamiento por ruta (sufijo) y por nombre; ventaja en la puntuación; tests

## 6. API e interfaz

- [x] 6.1 Rutas: búsqueda, identificación, identificar, matriz, mapeo manual, propuestas, Jellyfin; tests
- [x] 6.2 Interfaz: identificación y matriz en el detalle, página Propuestas, Jellyfin en Fuentes

## 7. Cierre

- [x] 7.1 `openspec validate add-metadata-identification --strict`
