# Spec Delta

## Purpose

Agrupar los ficheros analizados en series y variantes de forma visible y corregible, sin perder
las correcciones del usuario al volver a escanear.

## ADDED Requirements

### Requirement: Variantes en subcarpetas
El sistema SHALL tratar como variantes de una misma serie las subcarpetas cuyo nombre, sin
etiquetas ni años, está vacío o contenido en el nombre de la carpeta padre.

#### Scenario: HD y SD dentro de la serie
- **WHEN** se agrupa `Dragon Ball Z/HD/…` y `Dragon Ball Z/SD/…`
- **THEN** hay dos grupos con la serie `Dragon Ball Z` y variantes `HD` y `SD`

#### Scenario: Ediciones de Kai
- **WHEN** se agrupa `Dragon Ball Kai/Kai 2009 (1080p)/…` y `Dragon Ball Kai/Kai 2014 remaster/…`
- **THEN** hay dos grupos de la serie `Dragon Ball Kai` con variantes distintas

### Requirement: Variantes en carpetas hermanas
El sistema SHALL dar la misma clave de serie a carpetas hermanas cuyo nombre normalizado solo
difiere en etiquetas de variante.

#### Scenario: dragonball HD y dragonball SD
- **WHEN** se agrupan `anime catala/dragonball HD` y `anime catala/dragonball SD`
- **THEN** los dos grupos comparten clave de serie y sus variantes son `HD` y `SD`

### Requirement: Carpetas de temporada
Las carpetas de temporada MUST NOT crear grupos nuevos: sus ficheros pertenecen al grupo de la
carpeta de la serie.

#### Scenario: Dos temporadas
- **WHEN** una serie tiene `Temporada 1/` y `Temporada 2/`
- **THEN** hay un solo grupo con ficheros de las dos temporadas

### Requirement: Correcciones persistentes
Las correcciones del usuario (nombre, variante, estado, unir y separar) SHALL guardarse con autor
`user` y MUST mantenerse al volver a agrupar tras un reescaneo.

#### Scenario: Reagrupar tras corrección
- **GIVEN** el usuario renombró un grupo y movió un fichero a otro grupo
- **WHEN** se reescanea y se vuelve a agrupar
- **THEN** el grupo conserva el nombre editado y el fichero sigue en el grupo elegido

### Requirement: Bandeja de series
El sistema SHALL listar los grupos con paginación por clave, filtros por estado, tipo y texto, y
el número de vídeos y episodios detectados.

#### Scenario: Filtro por estado
- **WHEN** se pide `GET /api/groups?status=new`
- **THEN** solo aparecen grupos en estado `new`
