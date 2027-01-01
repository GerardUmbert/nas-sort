# Changelog

Las versiones siguen [SemVer](https://semver.org/lang/es/). Cada tag `vX.Y.Z` publica su sección
como notas de la GitHub Release.

## [0.4.0]

- Análisis de librerías ya ordenadas. Al arrancar se reanaliza todo (`PARSER_VERSION` 2), y las
  correcciones del usuario se conservan.
  - Si los vídeos de una carpeta empiezan por números distintos (`01 …`, `02 …`), ese número es
    el episodio, aunque el título lleve otro (`06 La batalla de Ciutat-3`).
  - Los sufijos de copia (` (1)`, `_2`) no cuentan como episodio.
  - Los especiales `12.5` van a la temporada 0 sin número, para asignarlos en la matriz.
  - Los especiales de una secuela dentro de `Specials/` se quedan en su serie.
  - `Season 01` y `Season 01 Catala` en la misma serie son dos variantes, y el plan ya no choca.
- Extras: `Extras/`, `Featurettes/`, `Trailers/`… y los `NCOP`/`NCED` dejan de ser especiales. Se
  enlazan en la carpeta `extras/` de la serie o la película, con sus subtítulos.
- *Fuentes* muestra las carpetas montadas en el contenedor que aún no son raíces, con su acceso,
  para añadirlas con un botón sin escribir rutas. Sirve para tener originales en varias carpetas
  (una entrada *Path* por carpeta). API `GET /api/roots/suggestions`.
- Bibliotecas de destino: en *Ajustes → Organización*, reglas que reparten las obras en
  carpetas de la raíz de destino (`Anime`, `Movies 4K`…) según el tipo, la resolución, si es anime,
  la raíz de origen o una etiqueta de la variante. Tienen atajos y vista previa. Sin reglas, todo
  sigue en `Series` y `Movies`. El layout *versions* solo junta las variantes de la misma
  biblioteca.
- Calificación por edades en `tvshow.nfo` y `movie.nfo` (`<mpaa>ES-7</mpaa>`, con respaldo de
  EE. UU.), para los perfiles infantiles del control parental de Jellyfin. Se descarga al
  identificar. Para lo ya identificado, está el botón *Descargar géneros y calificaciones* (trabajo
  `classify`). API `GET|PUT /api/libraries`, `POST /api/libraries/preview` y `POST /api/classify`.
  Herramienta MCP `get_libraries`, de solo lectura.

## [0.3.0]

- Comprobación de enlaces programada: se enciende en *Salud de enlaces* y se elige cuándo con una
  expresión cron de 5 campos (atajos para cada día, cada domingo o cada mes, y vista previa de las
  próximas horas). Apagada por defecto, porque despierta los discos. Solo comprueba, no repara.
- Aviso en la cabecera mientras la última comprobación tenga enlaces rotos o desaparecidos.
- API `GET/PUT /api/links/schedule` y `GET /api/links/schedule/preview`. El agente MCP ve la
  programación en `get_link_health`, pero no puede cambiarla.
- La imagen incluye `tzdata`, para que la hora de la programación sea la de `TZ`.
- Prueba: un original renombrado con otro nombre en el mismo disco se encuentra por inodo, y su
  enlace conserva el nombre.

## [0.2.0]

- Aplicar un plan desde la interfaz. Antes se hace un preflight con enlace de prueba, y hay que
  confirmar con el número de operaciones. Todo pasa por el FS Guard, con journal en lotes
  durables, y se verifica en disco.
- Deshacer una ejecución entera o una carpeta, con vista previa. Solo se quita lo que sigue
  siendo de nas-sort.
- Recuperación al arrancar tras una caída, sin repetir nada.
- Salud de enlaces: detecta los enlaces rotos cuando un original se mueve fuera de nas-sort,
  propone un candidato y los repara de forma deshacible.
- Análisis de calidad con `ffprobe` bajo demanda y comparación de variantes, episodio a
  episodio.
- Layout `versions`: las variantes de una misma obra se muestran en Jellyfin como versiones
  (`SxxEyy - 1080p`).
- Servidor MCP en `/mcp` con token: un agente de IA puede leer la librería y proponer
  identificaciones, episodios, correcciones de grupos y planes.
- Con permisos que se activan en Ajustes, el agente también puede lanzar análisis, decidir
  propuestas, y aplicar o deshacer planes con las mismas comprobaciones que la interfaz. Todo
  queda con autor `ai`.
- Reorganizar los originales (modo `reorganize`, con el origen montado en `rw`): mueve cada
  fichero real a la ruta de su enlace, con `rename` en la misma raíz. Nunca copia ni
  sobrescribe, y se para si un movimiento cambiaría de disco. Los enlaces y la BD siguen a los
  ficheros, y se puede deshacer entera. Por MCP necesita su propio permiso.

## [0.1.0]

- Contenedor para Unraid con interfaz web, en modo solo lectura por defecto. Los originales se
  montan siempre en solo lectura, y solo el FS Guard escribe fuera de `/config`.
- Orígenes: escaneo de carpetas montadas (solo lectura, sin despertar discos de más) o
  importación de un `inventario.tsv` de texto, con explorador de la librería.
- Análisis de nombres y agrupación en series y variantes (HD/SD, ediciones, carpetas hermanas),
  con reglas genéricas y edición manual.
- Identificación en TMDB y TheTVDB (títulos en catalán y otros idiomas, ordenaciones
  alternativas), pistas desde Jellyfin (JSON exportado desde la web o sincronización), mapeo de
  episodios con matriz por variante, y propuestas para revisar.
- Plan de organización con vista previa, conflictos, y exportación en CSV, JSON y script `sh`.
- Publicación por tags (`vX.Y.Z` y `dev-vX.Y.Z`) en GHCR; icono servido por el contenedor;
  funciona a través de la integración de Tailscale de Unraid.
