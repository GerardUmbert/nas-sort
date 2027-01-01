# Spec Delta

## Purpose

Llevar los extras a la carpeta que Jellyfin reconoce.

## ADDED Requirements

### Requirement: Carpeta de extras
El plan SHALL enlazar cada vídeo con rol `extra` en `<carpeta de la obra>/extras/` con su nombre
original saneado, y SHALL copiar sus subtítulos junto a él. Los extras MUST NOT ir a una carpeta de
temporada.

#### Scenario: Opening sin créditos con subtítulo
- **WHEN** una serie tiene el extra `Extras/[DB]Fortalesa_-_NCOP01_.mkv` y su `.en.ass`
- **THEN** el plan crea el enlace `Series/<serie>/extras/[DB]Fortalesa_-_NCOP01_.mkv` y copia
  `Series/<serie>/extras/[DB]Fortalesa_-_NCOP01_.en.ass`
