# Spec Delta

## Purpose

Garantiza que nas-sort nunca modifica, mueve, renombra ni borra los ficheros originales de la
librería, y que cualquier escritura en disco es explícita, acotada a la raíz de destino y reversible.

## ADDED Requirements

### Requirement: Modo solo lectura por defecto
El sistema SHALL arrancar en modo `readonly` salvo que `NASSORT_MODE=write` esté definido. En modo
`readonly` el sistema MUST NOT realizar ninguna escritura fuera de `/config`, y las operaciones de la
API que escriben en disco MUST responder con error sin efectuar cambios.

#### Scenario: Arranque sin configuración
- **WHEN** el contenedor arranca sin la variable `NASSORT_MODE`
- **THEN** `/api/status` informa `mode: readonly`
- **AND** cualquier petición de ejecución de un plan responde `409` sin crear ni modificar ficheros

#### Scenario: Valor desconocido
- **WHEN** `NASSORT_MODE` tiene un valor distinto de `readonly` o `write`
- **THEN** el sistema arranca en `readonly` y registra un aviso

### Requirement: Detección de raíces escribibles
El sistema SHALL detectar en el arranque y al registrar una raíz si es escribible por el proceso, sin
crear ficheros en raíces de origen, y SHALL exponer para cada raíz su ruta, tipo (origen/destino),
`writable` y el identificador de dispositivo.

#### Scenario: Montaje de solo lectura
- **GIVEN** la raíz de origen está montada en solo lectura
- **WHEN** se consulta `/api/status`
- **THEN** la raíz aparece con `writable: false`
- **AND** el árbol de origen no contiene ningún fichero nuevo

### Requirement: Orígenes de solo lectura para aplicar
El sistema MUST negarse a ejecutar cualquier operación de disco si alguna raíz de origen registrada
es escribible por el proceso, e informar de qué raíz lo impide.

#### Scenario: Origen montado con escritura
- **GIVEN** el modo es `write` y una raíz de origen es escribible
- **WHEN** se pide ejecutar un plan
- **THEN** la ejecución se rechaza antes de la primera operación, nombrando esa raíz
- **AND** no se crea ningún fichero ni carpeta

### Requirement: Escritura en disco por un único punto
Toda escritura en disco fuera de `/config` MUST pasar por el FS Guard. El FS Guard SHALL admitir solo
`mkdir`, `symlink`, `copy_small_file`, `write_nfo`, `remove_own_symlink`, `remove_own_file` y
`rmdir_own_empty`, y MUST NOT ofrecer renombrar, mover, cambiar permisos ni borrar de forma genérica.

#### Scenario: Operación no admitida
- **WHEN** se solicita al FS Guard una operación fuera de la lista
- **THEN** la operación se rechaza con error y no se toca el disco

#### Scenario: Comprobación estática
- **WHEN** se ejecuta la batería de lint de seguridad
- **THEN** falla si algún módulo fuera del FS Guard usa llamadas de escritura, borrado, enlace o renombrado del sistema de ficheros

### Requirement: Destinos confinados a la raíz de destino
El FS Guard MUST rechazar cualquier operación cuyo destino, una vez resuelto su directorio padre, no
esté dentro de una raíz de destino registrada, contenga `..`, atraviese un enlace simbólico en algún
directorio del camino o esté dentro de una raíz de origen.

#### Scenario: Escape con ruta relativa
- **WHEN** se pide crear un enlace en `<destino>/../anime catala/x.mkv`
- **THEN** la operación se rechaza y no se crea ningún fichero

#### Scenario: Destino dentro del origen
- **WHEN** el destino resuelto está bajo una raíz de origen
- **THEN** la operación se rechaza

#### Scenario: Rutas arbitrarias
- **WHEN** se generan rutas de destino arbitrarias en una prueba de propiedades
- **THEN** ninguna aceptada queda fuera de la raíz de destino ni dentro de una raíz de origen

### Requirement: Raíces que no se solapan
El sistema MUST rechazar registrar una raíz de destino que esté dentro de una raíz de origen o que
contenga una raíz de origen.

#### Scenario: Destino que contiene el origen
- **WHEN** se registra como destino `/mnt/user/media` existiendo el origen `/mnt/user/media/anime catala`
- **THEN** el registro se rechaza con un mensaje que explica el solapamiento

### Requirement: Enlaces simbólicos a originales
El FS Guard SHALL crear cada enlace como symlink con ruta absoluta a un fichero existente dentro de
una raíz de origen, y MUST rechazar un objetivo que no exista, no sea un fichero regular o esté fuera
de las raíces de origen.

#### Scenario: Objetivo fuera del origen
- **WHEN** se pide un symlink cuyo objetivo es `/etc/passwd`
- **THEN** la operación se rechaza

#### Scenario: Enlace correcto
- **WHEN** se pide un symlink a un vídeo de origen existente
- **THEN** el destino es un symlink cuyo contenido es la ruta absoluta del original y que resuelve a él

### Requirement: Originales intactos
Ninguna operación del FS Guard SHALL modificar el contenido, nombre, ubicación, permisos, fechas o
existencia de un fichero de origen. Copiar un fichero pequeño MUST abrir el origen solo para lectura.

#### Scenario: Plan completo sobre árbol sintético
- **GIVEN** un árbol de origen sintético con su listado, `stat` y hash registrados
- **WHEN** el FS Guard crea symlinks de todos sus vídeos y copia sus subtítulos en la raíz de destino
- **THEN** el listado, los `stat` completos y el contenido del origen son idénticos a los registrados

### Requirement: Copias solo de ficheros pequeños
`copy_small_file` SHALL copiar únicamente ficheros de las extensiones permitidas (subtítulos e
imágenes) y de tamaño no superior al límite configurado, y MUST rechazar los demás.

#### Scenario: Intento de copiar un vídeo
- **WHEN** se pide copiar un `.mkv` de 1 GB
- **THEN** la operación se rechaza y no se crea ningún fichero

### Requirement: Borrado solo de lo propio y sin seguir enlaces
El FS Guard MUST borrar solo entradas que consten como creadas por nas-sort y que coincidan con lo
registrado (symlink con el mismo objetivo, o fichero con el mismo hash), y MUST NOT seguir un symlink
al borrar.

#### Scenario: Deshacer un symlink
- **WHEN** se pide `remove_own_symlink` sobre un symlink creado por nas-sort
- **THEN** se elimina el symlink y el original al que apuntaba sigue intacto

#### Scenario: Fichero sustituido o modificado
- **GIVEN** un subtítulo copiado por nas-sort que después fue editado por otra aplicación
- **WHEN** se pide `remove_own_file`
- **THEN** la operación se rechaza porque el hash no coincide y el fichero se conserva

### Requirement: Sin sobrescritura
El FS Guard MUST NOT sobrescribir una entrada existente. Si el destino ya es un symlink al mismo
objetivo, o un fichero con el mismo hash, la operación SHALL considerarse ya hecha; si es otra cosa,
SHALL fallar.

#### Scenario: Destino ocupado por otro fichero
- **WHEN** se pide un symlink en una ruta de destino ocupada por un fichero distinto
- **THEN** la operación falla, la entrada existente no cambia y se informa el conflicto
