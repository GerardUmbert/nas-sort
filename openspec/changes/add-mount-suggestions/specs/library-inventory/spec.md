# Spec Delta

## Purpose

Proponer como raíces las carpetas montadas en el contenedor, para no tener que escribir rutas.

## ADDED Requirements

### Requirement: Propuestas de raíces desde los montajes
El sistema SHALL proponer como raíces los puntos de montaje del contenedor que son carpetas y aún
no están registrados, con su acceso (`ro` o `rw`) y un tipo propuesto (*Originales* si es `ro`,
*Librería ordenada* si es `rw`). MUST NOT proponer montajes del sistema ni `/config`, y MUST NOT
registrar ninguna raíz sin que el usuario lo pida.

#### Scenario: Tres carpetas de originales
- **GIVEN** el contenedor tiene montadas en `ro` `/mnt/user/movies`, `/mnt/user/anime` y
  `/mnt/user/downloads/completed_and_sharing`, y en `rw` `/dest` y `/config`
- **WHEN** se pide `GET /api/roots/suggestions` sin raíces registradas
- **THEN** se proponen las tres como `source` y `/dest` como `dest`, y no aparece `/config`

#### Scenario: Ya registrada
- **WHEN** `/mnt/user/anime` ya es una raíz
- **THEN** no aparece entre las propuestas

#### Scenario: Dentro de una raíz registrada
- **WHEN** `/mnt/user` es una raíz y se monta `/mnt/user/anime`
- **THEN** `/mnt/user/anime` se propone con el aviso de que está dentro de `/mnt/user`

#### Scenario: Nada se registra solo
- **WHEN** se piden las propuestas
- **THEN** la lista de raíces no cambia
