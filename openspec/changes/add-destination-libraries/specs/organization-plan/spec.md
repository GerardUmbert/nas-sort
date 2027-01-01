# Spec Delta

## Purpose

Usar la biblioteca de cada grupo como carpeta de primer nivel del plan, y dejar en el NFO la
calificación por edades para el control parental de Jellyfin.

## ADDED Requirements

### Requirement: Carpeta por biblioteca
El plan SHALL usar como carpeta de cada obra la de su biblioteca (D-058) en lugar de `Series` o
`Movies` fijos, y el layout `versions` MUST juntar solo las variantes que acaban en la misma
biblioteca.

#### Scenario: Variantes en bibliotecas distintas
- **GIVEN** una película con variantes 4K y HD, y las reglas `Películas 4K` y `Películas`
- **WHEN** se genera el plan con el layout `versions`
- **THEN** cada variante tiene su carpeta en su biblioteca y no se juntan como versiones

### Requirement: Calificación por edades en el NFO
El `tvshow.nfo` y el `movie.nfo` SHALL llevar en `<mpaa>` la calificación del país de
`rating_country` o, si no hay, la de `US`, en el formato que Jellyfin reconoce. MUST NOT llevar
ninguna calificación si la obra no tiene, ni una deducida del género.

#### Scenario: Calificación del país elegido
- **WHEN** una serie tiene `7` en `ES` y `TV-Y7` en `US`, y `rating_country` es `ES`
- **THEN** su `tvshow.nfo` lleva `<mpaa>ES-7</mpaa>`

#### Scenario: Anime inocente calificado para adolescentes
- **WHEN** una serie de animación japonesa solo tiene `TV-14` en `US`
- **THEN** su `tvshow.nfo` lleva `<mpaa>US-TV-14</mpaa>`

#### Scenario: Valor con barra
- **WHEN** la calificación española es `A/i`
- **THEN** el NFO lleva `<mpaa>A/i</mpaa>`, sin prefijo

#### Scenario: Sin calificación
- **WHEN** una obra no tiene calificación en ningún país
- **THEN** su NFO no lleva `<mpaa>`
