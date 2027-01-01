# Spec Delta

## Purpose

Que cualquiera pueda entender qué hace nas-sort, instalarlo y usarlo, y que quien colabore tenga
una descripción técnica al día.

## ADDED Requirements

### Requirement: Web y documentación
El repositorio SHALL contener una web con las funciones y la instalación, y una documentación con
la guía de uso y la descripción técnica. La construcción MUST fallar si hay enlaces internos rotos
(D-050).

#### Scenario: Construir en local
- **WHEN** se ejecuta `python docs/build.py`
- **THEN** en `_site/` quedan la web en la raíz y la documentación en `wiki/`, sin avisos

#### Scenario: Enlace roto
- **WHEN** una página de la documentación enlaza a una página que no existe
- **THEN** la construcción falla

### Requirement: Publicación solo con versiones
La web SHALL publicarse en GitHub Pages solo al empujar un tag `v*.*.*`, y MUST NOT publicarse con
commits, ramas, pull requests, horarios ni tags `dev-v*.*.*` (D-050).

#### Scenario: Tag de versión
- **WHEN** se empuja el tag `v1.2.3`
- **THEN** el job `pages` construye y publica la web

#### Scenario: Commit en main
- **WHEN** se empuja un commit que cambia `docs/`
- **THEN** no se lanza ningún workflow
