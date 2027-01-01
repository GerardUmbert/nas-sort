# Brief de diseño: interfaz de nas-sort

## 1. Qué es

nas-sort es una aplicación web que corre en un contenedor Docker en un NAS con Unraid. Sirve para
ordenar una librería grande de series y anime que está organizada de forma caótica, para que
Jellyfin la reconozca bien. La gestiona una sola persona, desde un navegador de escritorio, en su
red de casa.

Ejemplo real de cómo está la librería:

```
anime catala/dragon ball/Dragon Ball Z/HD/Capítol 001.mkv
anime catala/dragon ball/Dragon Ball Z/SD/Capítol 001.avi
anime catala/dragon ball/dragonball HD/…
anime catala/dragon ball/Bola de Drac Kai/Temporada 2/Capítol 12 - El retorn.avi
```

Lo que hace la app, en orden:

1. **Lee** las carpetas (o un inventario en texto) sin tocarlas.
2. **Detecta** series, sus **variantes** (HD, SD, Kai, Remaster…) y sus episodios.
3. **Identifica** cada serie en bases de datos públicas (TMDB, TheTVDB), con póster y lista de episodios.
4. **Propone** una librería ordenada nueva y la enseña como vista previa.
5. **Aplica** la propuesta creando una librería nueva en una carpeta aparte (normalmente en un SSD):
   los vídeos son *enlaces* a los originales (no se copian, no ocupan espacio), y los archivos
   pequeños (subtítulos, carátulas, `.nfo`) se guardan ahí de verdad. Los originales nunca se tocan.
   Los originales están repartidos entre muchos discos que se duermen cuando no se usan; la
   librería nueva permite navegar sin despertarlos.
6. **Deshace** cualquier aplicación cuando se quiera.

## 2. Lo más importante: transmitir seguridad

El usuario tiene miedo, con razón, de estropear una librería irreemplazable. La interfaz tiene que
dejar claro en todo momento:

- **En qué modo está**: `Solo lectura` (por defecto, no puede escribir nada) o `Escritura`.
  Indicador permanente en la cabecera: verde con candado en solo lectura; ámbar en escritura.
- **Que los originales no se tocan**: lenguaje y señales visuales del tipo "Original intacto".
- **Qué va a pasar antes de que pase**: toda acción que escribe tiene vista previa, número exacto de
  operaciones y confirmación tecleando ese número.
- **Que se puede deshacer**: el historial y el botón Deshacer son fáciles de encontrar.

Las acciones peligrosas no están escondidas, pero tampoco a un clic despistado. En modo solo lectura,
el botón "Aplicar" aparece deshabilitado con una explicación ("Para aplicar, arranca el contenedor
en modo escritura y con /media en lectura-escritura").

## 3. Usuario y contexto

- Una persona técnica pero no programadora: usa Unraid, Docker, Jellyfin, Sonarr.
- Pantallas de escritorio de 1440–1920 px; debe funcionar a 1280 px. Tablet, aceptable; móvil, no
  hace falta.
- Sesiones largas revisando cientos de series: densidad de información alta, teclado útil, nada de
  animaciones que frenen.
- Idioma de la interfaz: castellano. Los nombres de las series y carpetas suelen estar en catalán.

## 4. Estilo visual

- Tema **oscuro por defecto** (como Unraid, Jellyfin y las apps *arr*), con tema claro disponible.
- Aspecto de herramienta profesional: sobria, densa, legible. Referencias de tono: Sonarr/Radarr,
  Linear, Grafana. Sin ilustraciones decorativas.
- Rutas de fichero en fuente monoespaciada, con la parte que cambia resaltada.
- Colores con significado fijo, usados igual en toda la app:
  - Verde: presente / correcto / original intacto.
  - Ámbar: confianza baja / requiere revisión / modo escritura.
  - Rojo: conflicto / error / bloqueado.
  - Gris: falta / sin datos.
  - Azul o violeta: acción principal y selección.
- Los colores siempre van acompañados de icono o texto (accesibilidad).
- Pósters pequeños de las series (proporción 2:3) donde ayuden a reconocerlas.

## 5. Estructura general

- **Barra lateral** izquierda con las secciones: Inicio, Fuentes, Series, Plan, Ejecuciones,
  Ajustes. Contadores en las que tienen pendientes (p. ej. "Series · 37 por revisar").
- **Cabecera**: nombre de la app, indicador de modo (Solo lectura / Escritura), indicador de trabajos
  en curso (p. ej. "Escaneando · 42 %") que abre un panel con todos los trabajos, y botón de tema.
- **Panel de trabajos** desplegable: lista de trabajos con barra de progreso, velocidad, tiempo
  restante y botón cancelar.

## 6. Pantallas

### 6.1 Inicio

Resumen del estado:

- Tarjeta de modo grande: "Solo lectura: nas-sort no puede modificar ningún archivo" o, en escritura,
  "Modo escritura: solo se escribe en la carpeta de destino (SSD); los originales siguen en solo lectura".
- Contadores: archivos de vídeo, series detectadas, identificadas, por revisar, con conflictos,
  episodios que faltan en alguna variante.
- Próximo paso sugerido (p. ej. "37 series necesitan revisión → Ir a Series").
- Avisos del sistema: "/config está en /mnt/user (FUSE). Recomendado: /mnt/cache/appdata".
- Última ejecución y acceso a Deshacer.

### 6.2 Fuentes

- Lista de **raíces de origen** (carpetas a analizar) y la **raíz de destino** (dónde se crea la
  librería ordenada). Por cada una: ruta, etiqueta "Solo lectura" o "Escribible", nº de archivos,
  último escaneo, botón Escanear. Los orígenes muestran en cuántos discos del array están
  repartidos (p. ej. "disk1–disk9") y la raíz de destino si está en SSD/pool o en el array.
- Selector de **tipo de enlace** para la raíz de destino, con una línea de explicación cada uno:
  "Enlace simbólico: destino en SSD, los discos solo se despiertan al reproducir" (recomendado) y
  "Hardlink: destino en el mismo disco que cada original".
- Navegador de carpetas para añadir raíces (selector tipo árbol).
- Validación visible: si el destino está dentro de un origen, error explicado.
- Alternativa **Importar inventario**: zona para arrastrar un `inventario.tsv`, con el comando que hay
  que ejecutar en Unraid para generarlo y un botón copiar.
- Explorador del origen: árbol de carpetas original, con chips junto a cada carpeta según lo detectado
  (`Serie`, `Variante: HD`, `Temporada 2`, `Ignorada`).

### 6.3 Series (bandeja de revisión), la pantalla principal

Tabla densa y virtualizada (cientos o miles de filas):

| Columna | Contenido |
|---|---|
| Póster | miniatura o hueco gris |
| Serie | título identificado + año; debajo, en gris, la carpeta original |
| Variantes | chips: `HD` `SD` `Kai` |
| Episodios | barra segmentada: presentes / faltan, p. ej. "276 / 291" |
| Identificación | proveedor + ID, con medidor de confianza (alta, media, baja) |
| Estado | `Nuevo`, `Revisar`, `OK`, `Conflicto`, `Ignorada` |

- Filtros arriba: estado, confianza, con huecos, con conflictos, texto libre.
- Selección múltiple y acciones en lote: Marcar OK, Ignorar, Volver a identificar.
- Atajos de teclado (j/k para moverse, Enter para abrir, o para marcar OK), con su ayuda visible.

### 6.4 Detalle de serie

Tres zonas:

- **Izquierda: origen**. Carpetas originales que forman la serie, agrupadas por variante. Se puede
  renombrar una variante, unir dos grupos o separar uno.
- **Centro: matriz episodios × variantes**. Filas = episodios (agrupados por temporada, plegables),
  columnas = variantes. Cada celda: presente (verde), falta (gris), duplicado (ámbar, dos archivos),
  conflicto (rojo), baja confianza (borde ámbar). Al pasar el ratón: ruta original, tamaño, cómo se
  ha deducido el episodio ("por número", "por título 92 %", "manual"). Una celda se puede corregir
  arrastrando un archivo sin asignar sobre ella. Columna final "Mejor disponible" con lo que se
  usaría si se fusionaran.
- **Derecha: identificación**. Póster grande, título, año, proveedor e ID, orden de episodios
  (emisión, DVD, absoluto). Botón "Cambiar" que abre un buscador con resultados de TMDB y TheTVDB
  (póster, título, año, nº de temporadas y episodios, idioma). Si Jellyfin ya la tiene identificada,
  se muestra "Jellyfin usa: …".
- Abajo: **vista previa de cómo quedará** esta serie en destino (árbol de carpetas resultante).
- Lista "Archivos sin asignar" plegable.

### 6.5 Plan

Vista previa de todo lo que se aplicaría:

- Selector de **formato de librería**: "Una carpeta por variante" (por defecto) o "Versiones juntas"
  (marcado como "próximamente" en la primera versión). Con un mini-ejemplo de cada uno.
- Resumen: nº de series, carpetas a crear, enlaces a crear, subtítulos/carátulas a copiar, `.nfo` a
  escribir, espacio necesario en destino ("≈ 140 MB: solo archivos pequeños; los vídeos son
  enlaces") y espacio libre en el SSD, avisos y bloqueos.
- **Vista antes / después**: dos árboles lado a lado (origen a la izquierda, destino a la derecha);
  al seleccionar un archivo en uno se resalta su pareja en el otro.
- Tabla de operaciones (virtualizada): tipo (`Crear carpeta`, `Enlazar`, `Escribir NFO`), origen,
  destino, motivo, confianza. Filtrable.
- Bloqueos en rojo arriba ("3 colisiones: dos archivos irían al mismo destino") con enlace a resolverlos.
- Botones: Exportar (CSV, JSON, script `.sh`), **Comprobar** (preflight) y **Aplicar**.
- **Comprobación previa**: lista de verificaciones con check o cruz (modo escritura, destino
  escribible, originales en solo lectura, espacio suficiente, sin colisiones, originales sin cambios
  desde el escaneo; si el tipo es hardlink, además "mismo disco que los originales").
- **Diálogo de aplicar**: resumen, recordatorio de que los originales no se tocan, y campo donde hay
  que escribir el número de operaciones (p. ej. "1 284") para habilitar el botón final.

### 6.6 Ejecuciones (historial)

- Lista de ejecuciones: fecha, plan, operaciones hechas, fallidas y omitidas, estado, duración.
- Ejecución en curso: progreso grande, operación actual, registro en vivo, pausar y cancelar.
- Detalle de una ejecución: tabla de operaciones con su resultado y error.
- **Deshacer** (ejecución entera o por serie): primero muestra la vista previa de lo que se quitará y
  lo que no se quitará y por qué ("este subtítulo se modificó después de crearlo: se conserva").
  Deshacer nunca toca los originales.
- **Salud de la librería**: enlaces rotos (el original se movió, renombró o borró) con su ruta
  antigua, la candidata nueva si se encuentra, y acción "Reparar enlace".

### 6.7 Ajustes

- Metadatos: claves de TMDB y TheTVDB (campos ocultos con botón Probar), idiomas preferidos en orden
  (catalán, castellano, inglés), proveedor por defecto.
- Jellyfin (opcional, solo lectura): URL, clave, botón Probar, librería a consultar.
- Reglas de detección: etiquetas de variante reconocidas (HD, SD, 720p, Kai…), palabras de episodio
  (Capítol, Episodi, Cap.), editables como lista de chips.
- Nombres de salida: plantilla de carpeta y de archivo con vista previa en vivo.
- Rendimiento: ritmo de escaneo, peticiones por segundo a cada proveedor.
- Diagnóstico: estado de las bases de datos (cola de escritura, última transacción, tamaño), versión.
- Guía "Configurar Jellyfin": pasos para crear la librería nueva y qué opción desactivar.

## 7. Estados que hay que diseñar

- Primer arranque vacío (sin fuentes): bienvenida con 2 caminos, "Añadir carpeta" o "Importar inventario".
- Cargando / escaneando (con datos parciales ya visibles).
- Errores: proveedor de metadatos sin clave o caído; carpeta desaparecida; colisiones en el plan;
  enlaces rotos; SSD de destino casi lleno.
- Modo solo lectura (Aplicar deshabilitado y explicado) frente a modo escritura.
- Serie sin identificar, con confianza baja y con conflicto.

## 8. Datos de ejemplo para las maquetas

- *Dragon Ball Z*: variantes `HD` (276 de 291 episodios) y `SD` (291 de 291); identificada en TMDB con
  confianza alta. Carpeta original `anime catala/dragon ball/Dragon Ball Z/HD`.
- *Bola de Drac Kai* → identificada como *Dragon Ball Z Kai*, confianza media, estado Revisar,
  episodios con títulos en catalán ("Capítol 12 - El retorn").
- *dragonball HD* y *dragonball SD*: carpetas hermanas detectadas como dos variantes de *Dragon Ball*.
- *Doraemon (Català)*: sin identificar, 1 040 archivos.
- *Shin-chan*: conflicto, dos archivos para S03E14.
- Librería total: 48 210 archivos de vídeo, 612 series, 37 por revisar, 5 con conflictos.

## 9. Entregables pedidos

Maquetas a 1440 px, tema oscuro, de:

1. Inicio (modo solo lectura)
2. Fuentes, con importación de inventario
3. Series: bandeja de revisión con filtros y selección múltiple
4. Detalle de serie con la matriz episodios × variantes (*Dragon Ball Z*, HD + SD)
5. Buscador de identificación (diálogo)
6. Plan: vista antes/después y tabla de operaciones
7. Comprobación previa + diálogo de aplicar (modo escritura)
8. Ejecución en curso y detalle con Deshacer
9. Ajustes
10. Primer arranque vacío

Más una hoja de componentes: indicador de modo, chips de variante, medidor de confianza, celda de la
matriz en sus 5 estados, barra de episodios, fila de operación, panel de trabajos.
