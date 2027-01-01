# Spec Delta

## Purpose

Interpretar nombres de fichero y carpeta de series y películas, incluidos los formatos en catalán
y castellano, de forma determinista y explicable.

## ADDED Requirements

### Requirement: Episodio, temporada y rangos
El parser SHALL extraer temporada, episodio y episodio final de los formatos `SxxEyy`,
`SxxEyy-Eyy`, `NxNN`, `NxNN-NxNN`, `TN Eyy` y de las palabras `Capítol`, `Capítulo`, `Episodi`,
`Episodio`, `Cap.` y `Ep`, y SHALL registrar la regla que ganó.

#### Scenario: Formato catalán
- **WHEN** se analiza `L'Ofici d'Assassí 1x01-1x02 [Català].mkv`
- **THEN** la temporada es 1, el episodio 1, el episodio final 2 y la regla `NxNN`

#### Scenario: Palabra Capítol
- **WHEN** se analiza `Bola de Drac - Capítol 12.avi`
- **THEN** el episodio es 12 y no hay temporada

### Requirement: Numeración absoluta
El parser SHALL reconocer un número suelto como episodio absoluto cuando no hay otro formato, y
MUST NOT confundirlo con un año (1900–2099) ni con una resolución (`480`, `720`, `1080`, `2160`).

#### Scenario: Anime con absoluto
- **WHEN** se analiza `Bola de Drac Z 153 [SD].avi`
- **THEN** el absoluto es 153 y el título `Bola de Drac Z`

#### Scenario: Año y resolución
- **WHEN** se analiza `Akira.1988.1080p.BluRay.x264.mkv`
- **THEN** no hay episodio, el año es 1988 y la resolución `1080p`

### Requirement: Etiquetas de variante e idioma
El parser SHALL extraer etiquetas de resolución, fuente, idioma y edición del nombre y de las
carpetas, y el idioma de un subtítulo a partir de su sufijo (`.ca.srt`, `.cat.srt`, `.es.srt`).

#### Scenario: Subtítulo en catalán
- **WHEN** se analiza `Bola de Drac Z 001 [HD].ca.srt`
- **THEN** el idioma del subtítulo es `ca`

### Requirement: Contexto de carpeta
El análisis SHALL tomar la temporada de carpetas `Temporada N`, `Season N`, `SNN` o `TN` cuando el
nombre del fichero no la trae.

#### Scenario: Temporada en carpeta
- **WHEN** un fichero `05.mkv` está en `Serie/Temporada 2/`
- **THEN** la temporada es 2 y el episodio 5

### Requirement: Corpus de referencia
La batería de pruebas SHALL incluir un corpus de nombres con su resultado esperado, y el parser
MUST acertar al menos el 95 % de los casos.

#### Scenario: Corpus
- **WHEN** se ejecuta el test del corpus
- **THEN** la tasa de acierto es ≥ 95 %
