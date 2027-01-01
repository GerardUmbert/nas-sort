# Guía de uso

El flujo completo, de izquierda a derecha. Cada paso tiene su sección en la interfaz y su página
en esta guía.

```mermaid
flowchart LR
  A[Fuentes<br/>escanear o inventario] --> B[Series<br/>grupos y variantes]
  B --> C[Identificación<br/>TMDB · TheTVDB]
  C --> D[Propuestas<br/>lo dudoso]
  D --> E[Plan<br/>vista previa]
  C --> E
  E --> F[Aplicar]
  F --> G[Ejecuciones<br/>deshacer]
  F --> H[Salud de enlaces<br/>reparar]
  F -.opcional.-> I[Reorganizar originales]
```

| Sección | Qué haces | Escribe en disco |
| --- | --- | --- |
| [Fuentes](fuentes.md) | Escanear los originales o subir un inventario | No |
| [Series](identificacion.md) | Revisar grupos, variantes, identificación y episodios | No |
| [Propuestas](identificacion.md#propuestas) | Aceptar o rechazar lo dudoso | No |
| [Plan](plan.md) | Ver la librería que se crearía y exportarla | No |
| [Aplicar](aplicar.md) | Crear la librería en `/dest` | Sí, solo en `/dest` y con modo `write` |
| [Ejecuciones](aplicar.md#deshacer) | Ver y deshacer lo aplicado | Sí, solo en `/dest` |
| [Salud de enlaces](aplicar.md#salud-de-enlaces) | Encontrar y reparar enlaces rotos | Reparar, sí |
| [Reorganizar originales](reorganizar.md) | Mover los ficheros reales a la misma estructura | Sí, en los originales y solo con modo `reorganize` |
| [Ajustes](ajustes.md) | Claves de metadatos, idiomas, ritmo, MCP | No |

!!! tip "Empieza pequeño"
    La primera vez, aplica el plan de **una sola serie** en una biblioteca de Jellyfin aparte,
    revísala, deshazlo y vuelve a aplicarlo. Solo entonces amplía por lotes.
