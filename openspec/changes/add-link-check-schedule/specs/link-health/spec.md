# Spec Delta

## Purpose

Comprobar los enlaces solo, a la hora que elija el usuario, y avisar si alguno se ha roto.

## ADDED Requirements

### Requirement: Comprobación programada
El sistema SHALL lanzar la comprobación de enlaces con autor `auto` cuando la expresión cron del
usuario lo indique, y MUST NOT lanzarla si la programación está apagada, que es el valor por
defecto.

#### Scenario: Llega la hora
- **WHEN** la programación está encendida con `0 4 * * 0` y son las 4:00 del domingo
- **THEN** se lanza un trabajo `link_check` con autor `auto`

#### Scenario: Apagada
- **WHEN** la programación está apagada
- **THEN** no se lanza ninguna comprobación automática

#### Scenario: Ya hay una en marcha
- **WHEN** llega la hora y ya hay una comprobación en cola o en marcha
- **THEN** esa hora se salta y queda anotada

#### Scenario: Contenedor apagado
- **WHEN** el contenedor estaba apagado a la hora prevista
- **THEN** no se recupera esa comprobación y se espera a la siguiente

### Requirement: Expresión validada
El sistema SHALL rechazar al guardar una expresión cron que no tenga 5 campos válidos o que no
coincida con ninguna fecha, y SHALL mostrar las próximas horas de una expresión antes de guardarla.

#### Scenario: Expresión no válida
- **WHEN** el usuario guarda `0 25 * * *`
- **THEN** se rechaza con un mensaje que dice qué campo está mal y se conserva la anterior

### Requirement: Solo comprueba
La comprobación programada MUST NOT reparar ni cambiar ningún enlace.

#### Scenario: Enlace roto
- **WHEN** la comprobación automática encuentra un enlace roto
- **THEN** queda como `broken` y la interfaz lo avisa, sin repararlo

### Requirement: Aviso de enlaces rotos
El estado del sistema SHALL incluir un aviso mientras la última comprobación tenga enlaces rotos o
desaparecidos.

#### Scenario: Después de reparar
- **WHEN** se reparan los enlaces rotos y se vuelve a comprobar
- **THEN** el aviso desaparece
