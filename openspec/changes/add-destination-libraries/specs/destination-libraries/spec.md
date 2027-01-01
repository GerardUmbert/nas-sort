# Spec Delta

## Purpose

Que el usuario decida en qué carpeta de la librería ordenada acaba cada obra, para tener en
Jellyfin las bibliotecas que quiera.

## ADDED Requirements

### Requirement: Reglas de bibliotecas
El sistema SHALL colocar cada grupo en la carpeta de la primera regla de `libraries` cuyo tipo
coincide y cuyas condiciones se cumplen todas, y si ninguna encaja, en `Series` o `Movies`.

#### Scenario: Sin reglas
- **WHEN** no hay reglas
- **THEN** las series van a `Series/` y las películas a `Movies/`, como antes

#### Scenario: Películas 4K aparte
- **GIVEN** las reglas `Películas 4K` (películas, resolución `4k`) y `Películas` (películas)
- **WHEN** una película tiene una variante 2160p y otra 1080p
- **THEN** la 2160p va a `Películas 4K/` y la 1080p a `Películas/`

#### Scenario: Anime por carpeta de origen
- **GIVEN** la regla `Series/Anime` (series, origen `/mnt/user/anime`)
- **WHEN** se planifica una serie de esa raíz
- **THEN** va a `Series/Anime/Título (año) [id]/`

### Requirement: Carpetas válidas
Las carpetas de las reglas MUST ser relativas, sin `..`, y se sanean como los demás nombres. El
sistema MUST rechazar una carpeta dentro de otra de tipo distinto, y SHALL avisar si está dentro de
otra del mismo tipo.

#### Scenario: Carpeta dentro de otra
- **WHEN** se guardan las reglas `Películas` y `Películas/4K`
- **THEN** se guardan con el aviso de que una biblioteca de Jellyfin en `Películas` vería también
  las de `Películas/4K`

### Requirement: Vista previa
El sistema SHALL mostrar, antes de generar un plan, cuántas obras irían a cada biblioteca y cuáles.

#### Scenario: Reparto
- **WHEN** se piden las bibliotecas con la vista previa
- **THEN** cada regla indica el número de grupos que le tocan
