# Spec Delta

## Purpose

Calcular, revisar y exportar la librería ordenada antes de escribir nada.

## ADDED Requirements

### Requirement: Sin escritura
Generar, ver y exportar un plan MUST NOT escribir nada fuera de `/config` ni usar el FS Guard.

#### Scenario: Modo inventario
- **WHEN** se genera un plan de una raíz importada por inventario y sin raíz de destino
- **THEN** el plan se crea con rutas relativas al destino y no se accede al disco

### Requirement: Layout split
El planificador SHALL crear una carpeta por variante de serie con nombre
`Título (año) [tmdbid-N] - Variante`, temporadas `Season NN`, episodios `Título SxxEyy.ext` como
symlink al original y un `tvshow.nfo` con el título con variante y el ID del proveedor.

#### Scenario: Dos variantes
- **WHEN** se planifica `Dragon Ball Z` con variantes `HD` y `SD`
- **THEN** hay dos carpetas `Dragon Ball Z (1989) [tmdbid-1001] - HD` y `… - SD`

#### Scenario: Una variante
- **WHEN** una serie solo tiene una variante
- **THEN** su carpeta no lleva sufijo de variante

### Requirement: Subtítulos y carátulas
El planificador SHALL copiar cada subtítulo cuyo nombre base coincide con un vídeo con el nombre
del enlace de ese vídeo más su idioma, y las imágenes `folder`, `poster`, `cover` y `fanart` de la
carpeta del grupo.

#### Scenario: Subtítulo catalán
- **WHEN** junto a `Bola de Drac Z 001 [HD].mkv` hay `Bola de Drac Z 001 [HD].ca.srt`
- **THEN** se copia como `… S01E01.ca.srt` junto al enlace del episodio

### Requirement: Saneado y límites
Los nombres MUST NOT contener `< > : " / \ | ? *` ni caracteres de control; un nombre de más de 255
bytes SHALL acortarse con aviso y una ruta de más de 4096 bytes SHALL ser un conflicto.

#### Scenario: Dos puntos
- **WHEN** el título es `Star Trek: Voyager`
- **THEN** la carpeta es `Star Trek Voyager (…)`

### Requirement: Determinismo y colisiones
El mismo estado SHALL producir las mismas operaciones y el mismo hash. Dos orígenes con el mismo
destino SHALL marcarse como conflicto y dejar el plan `blocked`.

#### Scenario: Dos veces
- **WHEN** se genera el plan dos veces sin cambios
- **THEN** los dos planes tienen el mismo hash

#### Scenario: Duplicado
- **WHEN** dos ficheros de la misma variante están mapeados al mismo episodio
- **THEN** sus dos operaciones tienen conflicto y el plan queda `blocked`

### Requirement: Exclusiones
Los grupos sin identificar o ignorados, los ficheros sin mapear y los mapeos con confianza < 0,8
MUST NOT entrar en el plan y SHALL contarse en sus estadísticas.

#### Scenario: Mapeo dudoso
- **WHEN** un fichero tiene un mapeo con confianza 0,6
- **THEN** no hay operación para él y las estadísticas cuentan un mapeo dudoso

### Requirement: Exportación
El plan SHALL exportarse a CSV, JSON y a un script `sh` que hace lo mismo sin sobrescribir nada
(`ln -s` sin `-f`, `set -C` para las copias y los NFO).

#### Scenario: Script equivalente
- **WHEN** se ejecuta el script exportado sobre un destino vacío
- **THEN** el árbol resultante coincide con las operaciones del plan
