# Spec Delta

## Purpose

Que el agente pueda preparar y, si el usuario lo permite, aplicar la reorganización de originales.

## ADDED Requirements

### Requirement: Reorganización desde el agente
El agente SHALL poder generar y consultar planes de reorganización con el token. Aplicar o
deshacer una reorganización MUST requerir el ajuste `mcp_allow_reorganize` y el modo
`reorganize`.

#### Scenario: Sin permiso
- **WHEN** el agente intenta aplicar una reorganización sin `mcp_allow_reorganize`
- **THEN** recibe un error que dice qué ajuste activar y no se mueve nada

#### Scenario: Deshacer una reorganización
- **WHEN** el agente usa `undo_run` sobre una reorganización sin `mcp_allow_reorganize`
- **THEN** se rechaza aunque tenga permiso para deshacer planes de enlaces
