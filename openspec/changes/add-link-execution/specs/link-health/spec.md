# Spec Delta

## Purpose

Detectar enlaces rotos cuando un original se mueve o se renombra fuera de nas-sort, y repararlos
de forma registrada y deshacible.

## ADDED Requirements

### Requirement: Comprobación
El sistema SHALL clasificar cada enlace creado como `ok`, `broken`, `changed` o `missing`.

#### Scenario: Original renombrado
- **WHEN** un original se renombra fuera de nas-sort
- **THEN** su enlace aparece como `broken`

### Requirement: Candidatos
Para cada enlace roto el sistema SHALL proponer un candidato del último escaneo con el mismo
inodo o con el mismo tamaño y nombre.

#### Scenario: Movido de carpeta
- **WHEN** el original se movió a otra carpeta y se reescaneó
- **THEN** el candidato es el fichero en su nueva ruta

### Requirement: Reparación
Reparar SHALL quitar el enlace propio y crear uno nuevo al candidato dentro de una ejecución con
journal, y MUST NOT tocar un enlace que ya no apunte al objetivo registrado.

#### Scenario: Reparar
- **WHEN** se repara un enlace roto con su candidato
- **THEN** el enlace apunta al nuevo original y la reparación puede deshacerse
