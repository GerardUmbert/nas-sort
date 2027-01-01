# Series e identificación

## Grupos y variantes

Un **grupo** es un conjunto de ficheros que nas-sort cree que son *una variante de una obra*:
`Dragon Ball Z / HD`, `Dragon Ball Z / SD`, `dragonball SD`… Las variantes de la misma obra
comparten identificación, pero cada una tiene sus ficheros y, en el layout por defecto, su carpeta.

La lista de *Series* se puede filtrar por estado, por tipo (series o películas) y por nombre o
carpeta.

| Estado | Significado |
| --- | --- |
| Nueva | Recién detectada, sin revisar |
| Revisar | Algo no está claro (identificación dudosa, episodios sin asignar) |
| Lista | Revisada |
| Ignorada | No entra en ningún plan |

En el detalle de un grupo puedes:

- **Renombrar** la serie o la variante.
- **Cambiar el estado**.
- **Unir** el grupo con otro o **separar** ficheros a un grupo nuevo.
- Ver los vídeos, subtítulos e imágenes del grupo con el episodio que se les ha asignado. Los
  extras (`Extras/`, `NCOP`, `NCED`…) salen con los otros ficheros: no son episodios y no hay que
  mapearlos.

Si una serie tiene la misma temporada en dos carpetas que solo cambian en una etiqueta
(`Season 01` y `Season 01 Catala`), cada carpeta es una variante: con el layout *versions* se ven
como dos versiones de cada episodio.

Cómo se forman los grupos: [análisis](../tecnica/analisis.md#agrupacion).

## Identificación

Tras el análisis se busca cada obra en TMDB y/o TheTVDB, en los idiomas de *Ajustes*, con los
nombres de la carpeta y de los ficheros.

- Cada candidato recibe una puntuación de 0 a 100: parecido del título, año, número de episodios
  compatible y, si la hay, pista de Jellyfin.
- Si el mejor supera el **umbral** (por defecto 80) y saca ventaja suficiente al siguiente de su
  proveedor, se identifica solo (autor `auto`).
- Si no, queda una **propuesta** con los mejores candidatos.

Para corregirla a mano, en el panel *Identificación* del grupo:

1. Busca por título (y año) en TMDB o TheTVDB, como serie o como película.
2. Elige el resultado y el **orden de episodios**: emisión, DVD, absoluto o un grupo de episodios
   de TMDB. Tiene que coincidir con el que use tu Jellyfin.
3. *Aplicar a esta serie y sus variantes*.

Una identificación manual (autor `user`) no la cambia ninguna identificación automática posterior.

## Matriz de episodios

*Episodios × variantes* cruza el catálogo del proveedor con tus ficheros:

| Celda | Significado |
| --- | --- |
| Presente | Hay un fichero para ese episodio |
| Falta | El proveedor tiene el episodio y la variante no |
| Duplicado | Dos ficheros para el mismo episodio en la misma variante |
| Conflicto | Un multiepisodio se solapa con otro fichero |
| Baja confianza | Asignado por título o por numeración absoluta con poca seguridad; no entra en el plan |

Cómo se asigna cada fichero: por `SxxEyy`, por número absoluto según el orden elegido, o por
título del episodio en tus idiomas. Puedes asignarlo a mano. Un mapeo manual no se recalcula.
Detalles: [mapeo](../tecnica/analisis.md#mapeo-de-episodios).

## Propuestas

*Propuestas* reúne lo que espera una decisión tuya:

| Tipo | Qué propone | Al aceptar |
| --- | --- | --- |
| Identificación | Candidatos para una obra | Se identifica con el elegido (y su orden) |
| Episodio | Asignar un fichero a un episodio | Se guarda como mapeo manual |
| Cambio de grupo | Renombrar, cambiar el estado, unir o separar | Se hace el cambio |

Las propuestas pueden venir de las reglas automáticas (autor `auto`) o de un agente de IA por MCP
(autor `ai`), y muestran su motivo. Nada dudoso entra en un plan sin que lo aceptes.
