# Spec Delta

## Purpose

Poder ordenar los ficheros reales igual que la librería de symlinks ya validada, de forma
deshacible y sin copiar ni borrar datos.

## ADDED Requirements

### Requirement: Modo de reorganización
El sistema SHALL escribir en los originales solo en el modo `reorganize`, y MUST rechazar las
operaciones de reorganización en `readonly` y en `write` (D-047).

#### Scenario: Modo normal
- **WHEN** nas-sort está en `write` y se intenta aplicar una reorganización
- **THEN** se rechaza y los originales no cambian

#### Scenario: Orígenes en solo lectura en modo write
- **WHEN** nas-sort está en `write` y el origen está montado con escritura
- **THEN** aplicar un plan de enlaces se sigue rechazando

### Requirement: Plan de reorganización
El plan SHALL llevar cada original a la ruta de su enlace dentro de la misma raíz de origen, y
MUST marcar como conflicto cualquier destino ocupado o repetido (D-048).

#### Scenario: Calcular el plan
- **WHEN** se genera el plan de una raíz con enlaces aplicados
- **THEN** cada vídeo y cada subtítulo copiado tiene un movimiento a
  `<raíz>/<subcarpeta>/<ruta del enlace>` y sus enlaces tienen un reapuntado

#### Scenario: Destino ocupado
- **WHEN** en el destino de un movimiento ya hay otro fichero
- **THEN** el movimiento queda en conflicto y el plan no se puede aplicar

#### Scenario: Una sola serie
- **WHEN** se genera el plan limitado a una carpeta de la librería
- **THEN** solo incluye los originales de los enlaces de esa carpeta

### Requirement: Aplicar la reorganización
Aplicar SHALL mover cada original con `rename` en el mismo origen, sin sobrescribir, reapuntar sus
enlaces y conservar su identidad en la base de datos, y MUST NOT copiar ni borrar ficheros.

#### Scenario: Aplicar
- **WHEN** se aplica un plan sin conflictos con la confirmación correcta
- **THEN** los originales están en sus rutas nuevas con el mismo inode y contenido, los enlaces
  apuntan a ellas y los episodios e identificaciones no cambian

#### Scenario: Otro disco
- **WHEN** un `rename` falla con `EXDEV`
- **THEN** la ejecución se detiene, nada se copia y lo movido hasta entonces se puede deshacer

#### Scenario: Original cambiado
- **WHEN** un original ya no coincide con el escaneo
- **THEN** ese movimiento falla y los demás siguen

#### Scenario: Carpetas vacías
- **WHEN** una carpeta de origen queda vacía tras los movimientos
- **THEN** se borra; si no queda vacía, se conserva

### Requirement: Deshacer y recuperar
Deshacer una reorganización SHALL devolver cada fichero y cada enlace a su estado anterior, y
tras una caída el sistema SHALL resolver lo pendiente mirando el disco (D-049).

#### Scenario: Deshacer
- **WHEN** se deshace una reorganización con la confirmación correcta
- **THEN** cada original vuelve a su ruta con el mismo inode, los enlaces apuntan a ellos y las
  carpetas borradas se recrean

#### Scenario: Caída a mitad
- **WHEN** nas-sort se reinicia con un movimiento `pending` que llegó a hacerse
- **THEN** se marca como hecho y la ruta del fichero en la base de datos es la nueva
