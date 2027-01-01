# Spec Delta

## Purpose

Leer bien los nombres de una librería ya ordenada: sufijos de copia, especiales `.5` y extras.

## ADDED Requirements

### Requirement: Sufijos de copia
El parser MUST NOT tomar como episodio un sufijo de copia al final del nombre (` (N)` o `_N`, con N
de una cifra) cuando el nombre tiene otro número.

#### Scenario: Copia con paréntesis
- **WHEN** se analiza `10 Submarinista [1080p] (1).mkv`
- **THEN** el absoluto es 10

#### Scenario: Sin otro número
- **WHEN** se analiza `Serie_2.mkv`
- **THEN** el absoluto es 2

### Requirement: Episodios decimales
El parser SHALL tratar un número seguido de `.5` como un especial sin número: temporada 0, sin
episodio ni absoluto y con la regla `decimal`.

#### Scenario: Recopilatorio 12.5
- **WHEN** se analiza `[Grup] Ciutat Nocturna - 12.5 (BD 1280x720 x265 10bit AAC).mp4`
- **THEN** la temporada es 0, no hay episodio y la regla es `decimal`

### Requirement: Extras
El parser SHALL marcar como extra (`media_type` `extra`) un vídeo con `NCOP`, `NCED` o `Creditless`
en el nombre, o cuya carpeta directa es de extras (`Extras`, `Featurettes`, `Trailers`,
`Behind the Scenes`, `Deleted Scenes`, `Interviews`, `Bonus`, `Making of`). Una carpeta de extras
MUST NOT aportar la temporada 0.

#### Scenario: Opening sin créditos
- **WHEN** se analiza `[DB]Fortalesa de Ferro_-_NCOP01_(10bit_BD1080p_x265).mkv`
- **THEN** el tipo es `extra`

#### Scenario: Película en Extras
- **WHEN** se analiza `Fortalesa de Ferro (2016)/Extras/[DB]Fortalesa de Ferro Movie 1 Llum_-_01_.mkv`
- **THEN** el tipo es `extra` y no hay temporada ni episodio
