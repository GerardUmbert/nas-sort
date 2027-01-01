# Spec Delta

## Purpose

Define cómo nas-sort guarda su estado local: sin bloqueos bajo carga concurrente, con un journal
durable para deshacer operaciones, migraciones controladas y ubicación segura de las bases de datos.

## ADDED Requirements

### Requirement: Sin errores de bloqueo bajo carga
El sistema MUST NOT producir errores de base de datos bloqueada u ocupada en uso normal, incluido un
escaneo masivo concurrente con lecturas de la interfaz y escrituras de caché de metadatos.

#### Scenario: Prueba de estrés
- **GIVEN** 8 lectores concurrentes, la inserción de 200 000 filas en lotes y escrituras continuas en la caché
- **WHEN** la carga dura 60 segundos con checkpoints periódicos
- **THEN** no se registra ningún error de bloqueo
- **AND** el percentil 99 de las lecturas es inferior a 50 ms
- **AND** ninguna transacción de escritura supera 250 ms

### Requirement: Lecturas no bloqueadas por escrituras
Las lecturas SHALL poder ejecutarse mientras hay una escritura en curso, viendo el último estado
confirmado, y una lectura MUST NOT impedir que las escrituras continúen.

#### Scenario: Lectura durante escaneo
- **WHEN** se consulta la bandeja de series mientras un escaneo inserta archivos
- **THEN** la consulta responde con los datos confirmados hasta ese momento sin esperar al fin del escaneo

### Requirement: La API no se congela por la base de datos
Las peticiones HTTP SHALL seguir respondiendo mientras hay trabajos de escritura en cola. `/health`
MUST responder en menos de 200 ms aunque haya un escaneo en curso.

#### Scenario: Salud durante carga
- **WHEN** se llama a `/health` durante la prueba de estrés
- **THEN** responde correctamente en menos de 200 ms

### Requirement: Journal durable
Cada operación de disco SHALL registrarse en el journal antes de ejecutarse y su resultado después.
El journal MUST sobrevivir a una caída del proceso y SHALL mantenerse también en un fichero de texto
de solo añadido, legible sin la base de datos.

#### Scenario: Caída a mitad
- **GIVEN** un registro de intención confirmado en el journal
- **WHEN** el proceso muere antes de registrar el resultado
- **THEN** tras reiniciar, la intención sigue presente en la base de datos y en el fichero de texto

#### Scenario: Base de datos perdida
- **WHEN** se borra `journal.db`
- **THEN** el fichero de texto del journal contiene todas las operaciones con rutas, dispositivo e inodo

### Requirement: Fallo aislado en escrituras agrupadas
Si una escritura de un lote agrupado falla, el sistema SHALL confirmar el resto de escrituras del
lote y devolver el error solo a quien envió la que falló.

#### Scenario: Una escritura inválida entre varias
- **WHEN** se envían 10 escrituras y una viola una restricción
- **THEN** las otras 9 quedan confirmadas y solo la inválida recibe el error

### Requirement: Migraciones versionadas
El sistema SHALL aplicar al arrancar, antes de aceptar peticiones, las migraciones pendientes de cada
base de datos en orden, y MUST negarse a arrancar si la base de datos es de una versión más nueva
que la soportada.

#### Scenario: Base de datos de una versión futura
- **WHEN** la versión de esquema guardada es mayor que la última conocida
- **THEN** el sistema no arranca la API y explica el motivo en el log, sin modificar la base de datos

### Requirement: Ubicación segura de las bases de datos
El sistema SHALL guardar sus bases de datos en `/config` y SHALL avisar en el log y en `/api/status`
si `/config` está en un sistema de ficheros FUSE o de red.

#### Scenario: Config en FUSE
- **WHEN** `/config` está en un sistema de ficheros FUSE
- **THEN** `/api/status` incluye un aviso que recomienda mapearlo a un pool o caché local

### Requirement: Métricas de contención
El sistema SHALL exponer la profundidad de la cola de escritura, la duración de las últimas
transacciones y el tamaño del WAL de cada base de datos, y SHALL registrar un aviso cuando una
transacción supere 200 ms.

#### Scenario: Transacción lenta
- **WHEN** una transacción de escritura tarda más de 200 ms
- **THEN** se registra un aviso con la base de datos, la duración y el tipo de trabajo
