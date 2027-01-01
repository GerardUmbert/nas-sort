# Spec Delta

## Purpose

Permite ejecutar trabajos largos (escaneos, parseo, metadatos, planes, ejecuciones) sin bloquear la
API, con progreso en vivo, cancelación segura y estado que sobrevive a un reinicio.

## ADDED Requirements

### Requirement: Trabajos asíncronos
Las operaciones largas SHALL lanzarse como trabajos que responden de inmediato con un identificador,
y su estado SHALL poder consultarse (`queued`, `running`, `cancelling`, `done`, `failed`,
`cancelled`) con porcentaje y mensaje.

#### Scenario: Lanzar un trabajo
- **WHEN** se lanza un trabajo de prueba de 30 segundos
- **THEN** la API responde en menos de 200 ms con su identificador y estado `queued` o `running`

### Requirement: Progreso en vivo
El sistema SHALL emitir eventos de progreso por Server-Sent Events, al menos uno por segundo
mientras un trabajo avanza y uno al terminar.

#### Scenario: Suscripción
- **WHEN** un cliente se suscribe a los eventos mientras corre un trabajo
- **THEN** recibe actualizaciones de progreso y un evento final con el estado

### Requirement: Cancelación segura
Cancelar un trabajo SHALL detenerlo en el siguiente punto seguro, sin dejar transacciones abiertas
ni operaciones de disco a medias, y lo confirmado hasta entonces SHALL conservarse.

#### Scenario: Cancelar a mitad
- **WHEN** se cancela un trabajo que procesa lotes
- **THEN** el trabajo termina como `cancelled`, los lotes confirmados permanecen y no queda ninguna transacción abierta

### Requirement: Concurrencia limitada por tipo
El sistema SHALL limitar cuántos trabajos de cada tipo corren a la vez y MUST NOT permitir más de un
trabajo que escriba en disco al mismo tiempo.

#### Scenario: Dos ejecuciones simultáneas
- **WHEN** se lanza una ejecución de plan mientras otra está en curso
- **THEN** la segunda queda en `queued` hasta que la primera termine

### Requirement: Estado tras reinicio
Un trabajo en curso cuando el proceso se detiene SHALL aparecer tras el reinicio como `failed` con
motivo "interrumpido", y MUST NOT reanudarse automáticamente.

#### Scenario: Reinicio durante un trabajo
- **WHEN** el contenedor se reinicia con un trabajo en `running`
- **THEN** tras arrancar el trabajo figura como `failed` por interrupción y no se relanza solo
