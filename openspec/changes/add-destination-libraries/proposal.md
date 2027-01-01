# Proposal

## Why

Hoy la librería ordenada tiene siempre la misma forma: `Series/` y `Movies/` en la raíz de destino.
Cada usuario quiere otra, porque cada carpeta de primer nivel acaba siendo una biblioteca de
Jellyfin:

- una sola carpeta de películas, o películas HD y 4K por separado;
- series, y aparte anime.

Lo infantil no necesita carpeta propia. Jellyfin tiene control parental por usuario: una
calificación máxima y la opción de bloquear lo que no tiene calificación. Basta con que cada obra
lleve bien su calificación por edades, y que sea de verdad para niños, no cualquier anime
inocente.

## What Changes

- **Bibliotecas de destino**: en *Ajustes → Organización*, una lista ordenada de reglas. Cada regla
  tiene una carpeta dentro de la raíz de destino (`Películas`, `Películas 4K`, `Series/Anime`…),
  un tipo (series o películas) y condiciones opcionales:
  - **origen**: raíces de originales de las que viene;
  - **resolución**: SD, HD o 4K, según el análisis de calidad o las etiquetas del nombre;
  - **anime**: animación con idioma original japonés, según el proveedor;
  - **etiqueta de variante** (por ejemplo `ca`).
- **Calificación por edades en el NFO** (`<mpaa>`), del país elegido (`ES` por defecto) o de
  EE. UU. si no hay, para el control parental de Jellyfin. Sin calificación, no se inventa ninguna.
- Cada grupo va a la primera regla que encaja. Al final siempre están `Series` y `Movies`, así que
  sin reglas todo queda como hoy.
- La identificación guarda también los géneros, el idioma original y las calificaciones. Un trabajo
  rellena esos datos en las obras ya identificadas, desde la caché cuando puede.
- Vista previa: cuántas obras van a cada biblioteca antes de generar el plan.
- Se avisa si la carpeta de una regla está dentro de la de otra (`Películas` y `Películas/4K`).
  Una biblioteca de Jellyfin que apunta a `Películas` también vería las de `4K`.

Decisiones nuevas: D-058, D-059, D-060, D-061.

## Capabilities

### New Capabilities
- `destination-libraries`: reglas de bibliotecas de destino y su vista previa.

### Modified Capabilities
- `metadata-identification`: géneros, idioma original y calificaciones por edades.
- `organization-plan`: carpeta de cada obra según su biblioteca y calificación en el NFO.

## Impact

- Código: metadatos (TMDB y TheTVDB), migración de `library.db` (datos de clasificación de cada
  identificación), ajustes, planificador, API e interfaz de *Ajustes* y *Plan*.
- Red: una petición más por obra a cada proveedor, con caché. Ninguna nueva si ya está en caché.
- Lo ya aplicado no se mueve solo. Si cambias una regla, el plan nuevo tiene otros destinos: para
  pasar a ellos, se deshace la ejecución y se vuelve a aplicar.
- MCP: el agente ve en qué biblioteca acaba cada obra, pero no puede cambiar las reglas (son
  ajustes, regla 5).
