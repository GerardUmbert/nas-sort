# Spec Delta

## Purpose

Aplicar un plan en el destino y poder deshacerlo, sin tocar nunca los originales.

## ADDED Requirements

### Requirement: Preflight
Antes de aplicar, el sistema SHALL comprobar el modo `write`, que todos los orígenes montados
están en solo lectura, que la raíz de destino del plan existe y es escribible, que el plan no está
bloqueado, que sus objetivos están dentro de orígenes montados, que un enlace de prueba se crea,
resuelve y quita, y que hay espacio. Si algo falla, aplicar MUST NOT empezar.

#### Scenario: Origen escribible
- **WHEN** un origen está montado con escritura
- **THEN** el preflight falla y aplicar responde 409

#### Scenario: Plan de inventario
- **WHEN** el plan sale de una raíz importada por inventario
- **THEN** el preflight falla porque los objetivos no están montados

### Requirement: Confirmación
Aplicar SHALL exigir el número exacto de operaciones aplicables.

#### Scenario: Número equivocado
- **WHEN** se confirma con otro número
- **THEN** se responde 422 y no se escribe nada

### Requirement: Journal antes de escribir
Cada operación SHALL quedar `pending` en el journal, de forma durable, antes de tocar el disco, y
`done`, `skipped` o `failed` después, verificada en disco. Una ejecución que se detiene MUST NOT
dejar operaciones `pending`.

#### Scenario: Aplicar y verificar
- **WHEN** se aplica un plan
- **THEN** cada enlace apunta a su original, cada copia tiene el hash registrado y los originales
  no han cambiado (listado, `stat` y contenido)

#### Scenario: Repetir
- **WHEN** se aplica dos veces el mismo plan
- **THEN** la segunda ejecución solo tiene operaciones `skipped`

#### Scenario: Cancelar
- **WHEN** se cancela la ejecución a mitad
- **THEN** lo hecho queda `done`, lo no ejecutado queda `skipped` y no queda nada `pending`

### Requirement: Nunca sobrescribir
Si el destino ya existe y es otra cosa, la operación SHALL fallar y MUST NOT modificarlo.

#### Scenario: Fichero ajeno
- **WHEN** en la ruta de un enlace ya hay un fichero del usuario
- **THEN** esa operación falla y el fichero sigue igual

### Requirement: Original cambiado
Si el tamaño o el `mtime` de un original no coinciden con el plan, su operación SHALL fallar.

#### Scenario: Cambiado después del escaneo
- **WHEN** un original cambia entre el plan y la ejecución
- **THEN** su operación falla con «el original ha cambiado» y las demás siguen

### Requirement: Sin espacio
Un error `ENOSPC` SHALL detener la ejecución y marcarla `failed`.

#### Scenario: Disco lleno
- **WHEN** el destino se llena a mitad
- **THEN** la ejecución se detiene y lo ya hecho queda en el journal

### Requirement: Deshacer
Deshacer SHALL quitar, en orden inverso, solo lo creado por la ejecución que siga igual, y MUST
listar lo que no se deshace. La vista previa MUST NOT escribir.

#### Scenario: Ida y vuelta
- **WHEN** se aplica un plan y se deshace
- **THEN** el destino queda como estaba y los originales no han cambiado

#### Scenario: Enlace sustituido por el usuario
- **WHEN** el usuario cambia un enlace por un fichero propio
- **THEN** deshacer lo conserva y lo lista como no deshecho

### Requirement: Recuperación
Al arrancar, las operaciones `pending` SHALL cerrarse mirando el disco y MUST NOT repetirse.

#### Scenario: Caída tras crear el enlace
- **WHEN** hay una operación `pending` cuyo enlace existe con el objetivo registrado
- **THEN** pasa a `done` y su ejecución a `interrupted`
