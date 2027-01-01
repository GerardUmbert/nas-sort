# Spec Delta

## Purpose

Conocer la calidad real de cada vídeo y comparar las variantes de una misma obra.

## ADDED Requirements

### Requirement: Análisis bajo demanda
El sistema SHALL analizar con `ffprobe` solo los vídeos que el usuario pida, como trabajo de
lectura, y MUST NOT escribir en el origen.

#### Scenario: Analizar una serie
- **WHEN** se analiza la calidad de una serie
- **THEN** cada vídeo queda con resolución, códec, duración, tasa de bits y pistas, y el origen
  no cambia

#### Scenario: Sin cambios
- **WHEN** se vuelve a analizar y los ficheros tienen el mismo tamaño y mtime
- **THEN** no se ejecuta `ffprobe` otra vez

#### Scenario: Sin ffprobe
- **WHEN** `ffprobe` no está instalado
- **THEN** el trabajo falla con un mensaje que lo dice

### Requirement: Etiqueta de calidad
La etiqueta SHALL salir de la resolución según D-041.

#### Scenario: Panorámico
- **WHEN** un vídeo mide 1920×800
- **THEN** su etiqueta es 1080p

### Requirement: Comparación de variantes
Para una obra identificada, el sistema SHALL mostrar por episodio la versión de cada variante,
su calidad y cuál es la mejor.

#### Scenario: HD y SD
- **WHEN** una serie tiene variante HD y SD analizadas
- **THEN** cada episodio presente en las dos marca la HD como mejor y los que solo están en una
  se señalan
