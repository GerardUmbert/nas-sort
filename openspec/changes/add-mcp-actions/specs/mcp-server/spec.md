# Spec Delta

## Purpose

Que un agente pueda manejar nas-sort por MCP con los permisos que el usuario le conceda.

## MODIFIED Requirements

### Requirement: Lista cerrada de herramientas
El servidor SHALL ofrecer herramientas en una lista cerrada por niveles (`read`, `propose`, `jobs`
y `apply`). Los niveles `jobs` y `apply` MUST estar apagados hasta que el usuario active
`mcp_allow_jobs` o `mcp_allow_apply`, y ninguna herramienta MUST cambiar ajustes, el modo ni el
token (D-046).

#### Scenario: Sin permisos extra
- **WHEN** el cliente pide `tools/list` con los ajustes por defecto
- **THEN** recibe solo las herramientas de lectura y de propuesta

#### Scenario: Con permisos
- **WHEN** el usuario activa `mcp_allow_jobs` o `mcp_allow_apply`
- **THEN** `tools/list` incluye también las herramientas de ese nivel

#### Scenario: Herramienta desactivada
- **WHEN** se llama a una herramienta de un nivel no permitido
- **THEN** devuelve `isError` con el ajuste que hay que activar y no hace nada

#### Scenario: Herramienta desconocida
- **WHEN** se llama a una herramienta que no está en la lista
- **THEN** responde con error de parámetros y no hace nada

#### Scenario: Argumentos erróneos
- **WHEN** una herramienta recibe argumentos desconocidos o de tipo incorrecto
- **THEN** devuelve un resultado con `isError` y un mensaje que lo explica

#### Scenario: Lectura sin efectos
- **WHEN** se usan las herramientas de lectura
- **THEN** el origen no cambia

## ADDED Requirements

### Requirement: Trabajos y decisiones del agente
Con `mcp_allow_jobs`, el agente SHALL poder lanzar trabajos de análisis y decidir propuestas, y
todo MUST quedar con autor `ai`.

#### Scenario: Lanzar un análisis
- **WHEN** el agente lanza un escaneo, una agrupación o una identificación
- **THEN** se crea un trabajo con autor `ai`, su estado se consulta con `get_job` y el origen no
  cambia

#### Scenario: Decidir una propuesta
- **WHEN** el agente acepta una propuesta de episodio
- **THEN** la propuesta queda con `decided_by = 'ai'` y la asignación con autor `ai`

#### Scenario: Recalcular
- **WHEN** se recalculan las asignaciones automáticas de una serie
- **THEN** las asignaciones manuales del agente no cambian

### Requirement: Aplicar y deshacer desde el agente
Con `mcp_allow_apply`, el agente SHALL poder aplicar, deshacer y reparar con las mismas
comprobaciones y confirmaciones que la interfaz, y MUST NOT poder escribir en los originales.

#### Scenario: Aplicar
- **WHEN** el agente aplica un plan con `confirm` igual a las operaciones del preflight
- **THEN** la ejecución se hace en el destino con autor `ai` y los originales no cambian

#### Scenario: Confirmación errónea
- **WHEN** `confirm` no coincide
- **THEN** no se aplica nada y el agente recibe el número correcto que debe confirmar

#### Scenario: Modo solo lectura
- **WHEN** nas-sort está en modo solo lectura
- **THEN** aplicar falla y el agente recibe las comprobaciones que fallaron

#### Scenario: Deshacer
- **WHEN** el agente deshace una ejecución con `confirm` igual a las entradas de la vista previa
- **THEN** se quita solo lo que sigue siendo de nas-sort
