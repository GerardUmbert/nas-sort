# Spec Delta

## Purpose

Aprovechar lo que ya sabe un Jellyfin existente sin escribir en él, sin permisos de administrador
y sin darle la última palabra.

## ADDED Requirements

### Requirement: Solo lectura
El sistema MUST usar únicamente peticiones `GET` contra Jellyfin y MUST NOT usar endpoints de
administración.

#### Scenario: Consulta directa
- **WHEN** se sincroniza con URL y token configurados
- **THEN** solo se llama a `GET /Items` paginado

### Requirement: Importación del JSON del navegador
El sistema SHALL aceptar el JSON de `/Items` (objeto con `Items` o lista) descargado por un usuario
cualquiera, con o sin `Path`, validarlo entero antes de guardar nada y reemplazar la importación
anterior.

#### Scenario: Sin rutas
- **WHEN** se importa un JSON cuyos elementos no tienen `Path`
- **THEN** se guardan y se emparejan con los grupos por nombre

#### Scenario: JSON no válido
- **WHEN** el JSON no tiene `Items` ni es una lista de elementos con `Id` y `Type`
- **THEN** se rechaza con `422` y no se cambia nada

### Requirement: Pista con ventaja
Los IDs de Jellyfin SHALL entrar como candidatos con ventaja y MUST pasar por la misma puntuación
que el resto.

#### Scenario: Jellyfin equivocado
- **WHEN** Jellyfin da un ID cuyo título no se parece nada al del grupo
- **THEN** ese candidato no se acepta solo por venir de Jellyfin

#### Scenario: Ruta de otra raíz
- **WHEN** Jellyfin ve la serie en `/media/anime catala/dragonball HD` y nas-sort en
  `/mnt/user/media/anime catala/dragonball HD`
- **THEN** se emparejan por los últimos componentes de la ruta
