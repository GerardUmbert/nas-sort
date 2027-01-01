# Spec Delta

## Purpose

Asignar cada fichero de vídeo de una serie identificada a su episodio según el orden elegido, y
enseñar qué episodios tiene cada variante.

## ADDED Requirements

### Requirement: Catálogo por orden
El sistema SHALL guardar los episodios de cada serie identificada según su orden (`aired`, `dvd`,
`absolute` o `group:<id>`), con número absoluto calculado si el proveedor no lo da.

#### Scenario: Absoluto calculado
- **WHEN** una serie tiene 2 temporadas de 10 episodios sin absoluto
- **THEN** el episodio S02E01 tiene absoluto 11 y los especiales (temporada 0) no tienen

### Requirement: Mapeo por número, absoluto y título
El sistema SHALL mapear cada fichero por `SxxEyy` si existe en el catálogo, si no por absoluto y si
no por título de episodio (similitud ≥ 85 en cualquier idioma del catálogo).

#### Scenario: Anime en absoluto
- **WHEN** un fichero tiene absoluto 153 y la serie tiene 39 + 35 + 33 + 46 episodios
- **THEN** se mapea a S04E46 con método `absolute`

#### Scenario: Solo título
- **WHEN** un fichero de `Temporada 2/` se llama `El retorn.avi` y el catálogo tiene ese título
- **THEN** se mapea a ese episodio con método `title`

#### Scenario: Número y título en desacuerdo
- **WHEN** el número apunta a un episodio y el título a otro distinto
- **THEN** gana el número con confianza menor que 0,8

### Requirement: Mapeo manual
El usuario SHALL poder fijar temporada y episodio de un fichero; ese mapeo MUST NOT cambiar en
recálculos posteriores hasta que el usuario lo quite.

#### Scenario: Recalcular
- **WHEN** se cambia el orden de la serie tras un mapeo manual
- **THEN** el fichero conserva su mapeo manual

### Requirement: Matriz episodios × variantes
El sistema SHALL devolver, para una serie identificada, una fila por episodio del catálogo y una
columna por grupo con esa identificación, con estado `present`, `missing`, `duplicate` (dos
ficheros en la celda), `conflict` (multiepisodio solapado con otro fichero) o `low` (confianza
< 0,8), y la lista de ficheros sin mapear.

#### Scenario: Falta en HD
- **WHEN** la variante HD no tiene el episodio 42 y la SD sí
- **THEN** la celda HD del 42 es `missing` y la SD `present`
