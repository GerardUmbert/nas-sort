# Spec Delta

## Purpose

Saber qué ficheros hay en cada raíz de origen, sin abrirlos ni modificarlos, ya sea escaneando un
montaje o importando un inventario de texto, y poder explorarlos por carpetas.

## ADDED Requirements

### Requirement: Registro de raíces
El sistema SHALL permitir registrar raíces de origen y destino con ruta absoluta, y MUST rechazar
rutas relativas, con `..`, duplicadas o que se solapen entre origen y destino.

#### Scenario: Registro válido
- **WHEN** se registra `/mnt/user/media/anime catala` como origen
- **THEN** aparece en `GET /api/roots` con su `writable`, `dev` y `origin: mount`

#### Scenario: Destino dentro del origen
- **WHEN** se registra como destino una carpeta dentro de un origen registrado
- **THEN** el registro se rechaza con `409` y un mensaje que explica el solapamiento

### Requirement: Escaneo sin abrir ficheros
El escaneo de una raíz montada SHALL recorrer sus carpetas sin abrir ningún fichero, sin seguir
enlaces simbólicos de carpeta y sin modificar nada en la raíz, y SHALL guardar por fichero su
ruta relativa, tamaño, mtime, dev, ino, nº de enlaces, extensión y tipo.

#### Scenario: Árbol sintético
- **GIVEN** un árbol sintético con su listado y `stat` registrados
- **WHEN** se escanea
- **THEN** cada fichero aparece en la BD con su tamaño y tipo
- **AND** el listado y el contenido del árbol son idénticos a los registrados

#### Scenario: Enlace de carpeta
- **WHEN** el árbol contiene un symlink de carpeta que apunta fuera de la raíz
- **THEN** no se recorre y el escaneo lo informa como aviso

### Requirement: Escaneo incremental
Un reescaneo SHALL conservar los ficheros cuyo `(ruta, tamaño, mtime)` no cambió, actualizar los
que cambiaron, añadir los nuevos y marcar como `gone` los que ya no existen, sin borrarlos.

#### Scenario: Fichero borrado y fichero nuevo
- **GIVEN** una raíz ya escaneada
- **WHEN** desaparece un fichero, aparece otro y se reescanea
- **THEN** el primero queda `gone = 1`, el segundo se añade y el resto conserva su `id`

### Requirement: Escaneo sin bloqueos
El escaneo SHALL escribir en lotes cortos y la API MUST seguir respondiendo a lecturas mientras
escanea.

#### Scenario: 200 000 ficheros
- **WHEN** se escanea un árbol sintético de 200 000 ficheros mientras se consulta el explorador
- **THEN** no hay errores `database is locked` y ninguna transacción supera 250 ms

### Requirement: Importación de inventario
El sistema SHALL importar un TSV con columnas tamaño, mtime, inodo, nº de enlaces y ruta como una
raíz de origen de tipo `inventory`, y MUST rechazar líneas mal formadas indicando su número sin
importar nada.

#### Scenario: Inventario válido
- **WHEN** se sube un TSV con 3 líneas bajo `/mnt/user/media/anime catala`
- **THEN** se crea la raíz `inventory` con esa ruta común y 3 ficheros

#### Scenario: Raíz de inventario no escaneable
- **WHEN** se pide escanear una raíz `inventory`
- **THEN** se responde `409`

### Requirement: Explorador de origen
El sistema SHALL listar, para una carpeta de una raíz, sus subcarpetas con nº de ficheros y bytes
y sus ficheros, con paginación por clave.

#### Scenario: Navegar
- **WHEN** se pide `GET /api/roots/{id}/tree?path=dragon ball`
- **THEN** la respuesta incluye las subcarpetas `Dragon Ball Z`, `Dragon Ball Kai` con sus totales
