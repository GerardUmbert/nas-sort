# Spec Delta

## Purpose

Agrupar bien una librería ya ordenada usando lo que dicen sus carpetas.

## ADDED Requirements

### Requirement: Número inicial por consenso
En una carpeta con al menos 3 vídeos que empiezan por un número, si esos números son distintos en
al menos el 80 % de ellos, el sistema SHALL tomar el número inicial como episodio de los vídeos
leídos como número suelto. Si todos empiezan por el mismo número, MUST NOT cambiar su lectura.

#### Scenario: Título con otro número
- **GIVEN** una carpeta con `01 La invasió.mkv` … `12 El valor d'un miracle.mkv`
- **WHEN** se agrupa `06 La batalla de Ciutat-3 - Part II [1080p].mkv`
- **THEN** su episodio es 6 y la regla `numero-inicial+carpeta`

#### Scenario: Título que empieza por un número
- **WHEN** se agrupan `86 Vuitanta 01.mkv`, `86 Vuitanta 02.mkv` y `86 Vuitanta 03.mkv`
- **THEN** sus episodios son 1, 2 y 3

### Requirement: Subcarpetas de la serie
Los vídeos de las subcarpetas de temporada y de especiales de una carpeta con nombre de serie
SHALL ir al grupo de esa serie aunque su título sea otro. La separación por título MUST aplicarse
solo a los vídeos sueltos de la carpeta o a carpetas genéricas.

#### Scenario: Especiales de la secuela
- **WHEN** se agrupa `Ciutat Nocturna (2010)/Specials/[Grup] Ciutat Nocturna x2 - 04.5.mp4`
- **THEN** va al grupo `Ciutat Nocturna`

### Requirement: Temporadas dobladas
Si una serie tiene dos carpetas de temporada con el mismo número, la que lleva etiquetas SHALL dar
una variante propia. Una carpeta de temporada sin pareja MUST NOT crear variante.

#### Scenario: Temporada en catalán
- **WHEN** se agrupan `Abril Mentider (2014)/Season 01/…` y `Abril Mentider (2014)/Season 01 Catala/…`
- **THEN** hay dos grupos de `Abril Mentider`, con variantes vacía y `ca`, y el subtítulo `.ca.srt`
  de `Season 01 Catala` va con la variante `ca`

### Requirement: Extras en su serie
Los extras SHALL ir al grupo de la serie de su carpeta (o a la película, si es la única) con rol
`extra`, y MUST NOT contar como episodios ni crear grupos. Si la carpeta no tiene ningún grupo, el
vídeo se trata como película.

#### Scenario: Carpeta Extras
- **WHEN** se agrupa `Fortalesa de Ferro (2016)/` con `Season 01/` y `Extras/`
- **THEN** hay un solo grupo, con 3 vídeos de episodio y 4 extras
