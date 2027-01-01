# Spec Delta

## Purpose

Que una IA pueda analizar la librería y proponer cambios sin poder aplicar nada por su cuenta.

## ADDED Requirements

### Requirement: Acceso con token
El servidor MCP SHALL responder solo a peticiones con el token configurado y MUST estar apagado
mientras no haya token (D-044).

#### Scenario: Sin token configurado
- **WHEN** llega una petición a `/mcp` y `mcp_token` está vacío
- **THEN** responde `403` con un mensaje que explica cómo encenderlo

#### Scenario: Token incorrecto
- **WHEN** la petición no trae el token o trae otro
- **THEN** responde `401` con `WWW-Authenticate: Bearer`

#### Scenario: Otro origen
- **WHEN** la petición trae una cabecera `Origin` de otro host
- **THEN** responde `403`

#### Scenario: El token no se expone
- **WHEN** se leen los ajustes o se llama a cualquier herramienta
- **THEN** la respuesta no contiene el token ni las claves de los proveedores

### Requirement: Protocolo
El servidor SHALL implementar `initialize`, `ping`, `tools/list` y `tools/call` de MCP sobre
JSON-RPC 2.0 por `POST` (D-043).

#### Scenario: Inicializar
- **WHEN** el cliente pide `initialize` con una versión admitida
- **THEN** responde esa versión, la capacidad `tools` y el nombre `nas-sort`

#### Scenario: Notificación
- **WHEN** llega una notificación (sin `id`)
- **THEN** responde `202` sin cuerpo

#### Scenario: Petición no válida
- **WHEN** el cuerpo no es JSON, es un lote o pide un método desconocido
- **THEN** responde con el error JSON-RPC correspondiente

### Requirement: Lista cerrada de herramientas
El servidor SHALL ofrecer solo herramientas de lectura y de propuesta, y MUST NOT ofrecer ninguna
que aplique, deshaga o repare, escanee, cambie ajustes o escriba en disco (D-045).

#### Scenario: Listar herramientas
- **WHEN** el cliente pide `tools/list`
- **THEN** recibe las herramientas de lectura y de propuesta, todas con `destructiveHint` falso

#### Scenario: Herramienta desconocida
- **WHEN** se llama a una herramienta que no está en la lista, como `apply_plan`
- **THEN** responde con error de parámetros y no hace nada

#### Scenario: Argumentos erróneos
- **WHEN** una herramienta recibe argumentos desconocidos o de tipo incorrecto
- **THEN** devuelve un resultado con `isError` y un mensaje que lo explica

#### Scenario: Lectura sin efectos
- **WHEN** se usan las herramientas de lectura
- **THEN** el origen no cambia

### Requirement: Propuestas de la IA
Las propuestas de la IA SHALL quedar pendientes con autor `ai` hasta que el usuario las acepte o
las rechace, y al aceptarlas el cambio MUST quedar con autor `user`.

#### Scenario: Proponer un episodio
- **WHEN** la IA propone asignar un vídeo a un episodio
- **THEN** se crea una propuesta `mapping` pendiente y la asignación del vídeo no cambia

#### Scenario: Aceptar
- **WHEN** el usuario acepta una propuesta `mapping` o `group_edit`
- **THEN** el cambio se aplica en la base de datos con autor `user` y la propuesta queda aceptada

#### Scenario: Rechazar
- **WHEN** el usuario rechaza una propuesta
- **THEN** no cambia nada más que el estado de la propuesta

#### Scenario: Propuesta no válida
- **WHEN** la IA propone sobre un grupo o fichero que no existe, o con valores sin sentido
- **THEN** no se crea la propuesta y la IA recibe el motivo

#### Scenario: Plan borrador
- **WHEN** la IA genera un plan borrador
- **THEN** el plan queda en la base de datos con autor `ai` y no se escribe nada en el destino
