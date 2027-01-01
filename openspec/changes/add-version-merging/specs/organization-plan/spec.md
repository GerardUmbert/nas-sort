# Spec Delta

## Purpose

Añadir al plan el layout `versions`, que junta las variantes de una obra como versiones de
Jellyfin.

## ADDED Requirements

### Requirement: Layout versions
Con el layout `versions`, las variantes de una misma identificación SHALL ir a una sola carpeta,
con cada vídeo como `Título SxxEyy - <etiqueta>.ext`, y MUST NOT colisionar entre ellas.

#### Scenario: HD y SD juntas
- **WHEN** se genera un plan `versions` de una serie con HD (1080p) y SD (480p)
- **THEN** hay una sola carpeta de serie con `S01E01 - 1080p` y `S01E01 - 480p`, un solo
  `tvshow.nfo` y ningún conflicto

#### Scenario: Sin análisis de calidad
- **WHEN** no se ha analizado la calidad
- **THEN** la etiqueta es la de la variante (HD, SD)

#### Scenario: Ediciones distintas
- **WHEN** dos grupos tienen identificaciones distintas (Z y Kai)
- **THEN** siguen en carpetas distintas

#### Scenario: Subtítulos
- **WHEN** una versión tiene subtítulo
- **THEN** el subtítulo toma el nombre de esa versión
