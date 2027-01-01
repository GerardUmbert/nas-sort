# Spec Delta

## Purpose

Guardar lo que hace falta para clasificar una obra: géneros, idioma original y calificaciones.

## ADDED Requirements

### Requirement: Datos de clasificación
Al identificar una obra, el sistema SHALL guardar sus géneros, su idioma original y sus
calificaciones por edades por país. Para las obras ya identificadas, SHALL ofrecer un trabajo que
rellena esos datos, usando la caché.

#### Scenario: Identificar en TMDB
- **WHEN** se identifica una serie en TMDB
- **THEN** la obra (proveedor, ID y tipo) guarda los géneros, el idioma original y las
  calificaciones de `content_ratings`

#### Scenario: El proveedor no da los datos
- **WHEN** la petición de calificaciones falla por algo que no es la clave
- **THEN** la identificación sigue adelante y la obra queda sin datos de clasificación

#### Scenario: Obras ya identificadas
- **WHEN** se lanza el trabajo de datos de clasificación
- **THEN** las identificaciones que no los tienen los rellenan, sin repetir peticiones en caché
