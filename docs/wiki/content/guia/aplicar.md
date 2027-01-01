# Aplicar, deshacer y reparar

Aplicar crea la librería ordenada en `/dest`. Necesita `NASSORT_MODE=write` (o `reorganize`) y,
en modo `write`, que todos los originales montados estén en **solo lectura**.

## Comprobar antes de aplicar

*Comprobar antes de aplicar*, en el detalle del plan, revisa:

| Comprobación | Si falla |
| --- | --- |
| Modo de escritura | Arranca con `NASSORT_MODE=write` |
| Originales en solo lectura | Monta los originales en `ro`. En modo `reorganize` solo es un aviso |
| Destino escribible y montado | Revisa la ruta `/dest` |
| Plan sin conflictos | Resuélvelos y genera el plan de nuevo |
| Originales montados | Un plan de un inventario necesita los originales montados para aplicarse |
| Espacio libre | Los symlinks ocupan poco, pero las copias y los NFO suman |
| Muestra de originales sin cambios | Si han cambiado desde el escaneo, esas operaciones fallarán: vuelve a escanear |

Al empezar se crea, se comprueba y se quita un **enlace de prueba** en el destino.

## Aplicar

Escribe el número de operaciones del plan y pulsa *Aplicar*.

- Se aplica en **lotes de 100**. Cada lote queda apuntado en el journal antes de tocar el disco, y
  cada operación se verifica al terminar.
- **Nunca se sobrescribe nada.** Si el destino ya es lo mismo (el mismo enlace, el mismo
  fichero), la operación queda *sin cambios*. Si es otra cosa, *fallida*.
- Si un original ha cambiado desde el escaneo, su operación falla y las demás siguen.
- Si el destino se llena, se para.
- Se puede cancelar: para entre operaciones, nunca a medias de una.
- *Pausa entre operaciones al aplicar* (en Ajustes) lo frena.

## Ejecuciones

Cada vez que se aplica, se deshace, se repara o se reorganiza algo, queda una **ejecución** con
todas sus operaciones y su estado:

| Estado de la ejecución | Significado |
| --- | --- |
| Hecha | Todo bien |
| Con fallos | Alguna operación falló; el resto se hizo |
| Fallida | No se pudo completar |
| Cancelada | La paraste |
| Interrumpida | El contenedor se reinició a mitad; se cerró al arrancar |

| Estado de una operación | Significado |
| --- | --- |
| Hecha | Se hizo y se verificó |
| Sin cambios | Ya estaba así |
| Fallida | No se hizo; el motivo está en *Detalle* |
| Deshecha | Se quitó al deshacer |
| Pendiente | En curso (o pendiente de recuperar) |

## Deshacer

En el detalle de una ejecución, *Deshacer*. Se puede deshacer **entera** o **solo una carpeta**
(por ejemplo `Series/Nombre (año) [tmdbid-N]`).

1. *Ver qué se quitaría*: cuántas entradas se quitarían, cuántas ya no están y cuántas se
   conservan, con el motivo.
2. Escribe el número para confirmar.

Reglas:

- Se recorre en orden inverso.
- Un symlink solo se quita si sigue siendo un symlink al mismo original.
- Una copia o un NFO solo se quitan si su contenido es el que escribió nas-sort.
- Una carpeta solo se quita si la creó nas-sort y está vacía.
- Lo que alguien haya cambiado después se conserva y se lista.
- Deshacer nunca toca los originales.

## Recuperación tras un reinicio

Si el contenedor se para a mitad (un corte de luz, una actualización), al arrancar:

1. Cada operación *pendiente* se comprueba en disco y se marca hecha o fallida. No se repite nada
   a ciegas.
2. La ejecución queda *interrumpida*, y la barra de avisos lo indica.
3. Desde *Ejecuciones* puedes deshacerla o volver a aplicar el plan: lo que ya estaba queda *sin
   cambios*.

## Salud de enlaces

Si un original se mueve o se renombra **fuera** de nas-sort (Sonarr, unBALANCE, a mano), su
symlink se rompe. El original no sufre nada.

*Salud de enlaces → Comprobar* revisa los symlinks creados por nas-sort:

| Estado | Significado |
| --- | --- |
| Bien | El enlace apunta a su original y el original existe |
| Roto | El original ya no está en esa ruta (se movió o se renombró fuera de nas-sort) |
| Cambiado | En esa ruta ya no está el enlace de nas-sort: alguien lo cambió, y no se toca |
| Desaparecido | El enlace ya no existe |
| Reparado | Se reparó en esta comprobación |

Para cada enlace roto se propone un **candidato** del último escaneo. Solo se propone cuando hay
exactamente uno:

1. El fichero con el mismo inode. Un `rename` o un `mv` dentro del mismo share conserva el inode,
   así que se encuentra **aunque el nombre cambie del todo** (por ejemplo, de catalán a inglés).
2. Si no, uno con el mismo tamaño y el mismo nombre. Es el caso de un fichero copiado a otro share
   o disco, que tiene otro inode.

Si el fichero cambió de disco **y** de nombre, no hay candidato. Se puede indicar la ruta nueva
desde la API (`POST /api/links/repair` con `path`) o con el agente MCP (`repair_links`).

*Reparar* vuelve a apuntar **el mismo enlace**, y su nombre no cambia, porque sale de los metadatos
y no del nombre del original. Jellyfin sigue viendo la misma ruta. Es una ejecución más (quitar el
enlace propio y crear el nuevo) y también se puede deshacer. Nada repara solo.

!!! note
    Comprobar los enlaces consulta cada original y puede despertar discos. Escanea antes para que
    haya candidatos.

### Comprobación programada

Por defecto solo se comprueba cuando pulsas *Comprobar*. En el panel *Comprobación programada*
de la misma página puedes encenderla y elegir cuándo:

- **Comprobar automáticamente**: apagada por defecto, porque despierta los discos del array a la
  hora elegida.
- **Cuándo**: una expresión cron de 5 campos, `minuto hora día-del-mes mes día-de-la-semana`, en
  la hora del contenedor (la variable `TZ`, que Unraid pone sola). Debajo se ven las próximas cinco
  horas antes de guardar. Hay atajos para cada día, cada domingo o cada mes a las 4:00.

| Expresión | Cuándo |
| --- | --- |
| `0 4 * * 0` | Domingos a las 4:00 (por defecto) |
| `0 4 * * *` | Cada día a las 4:00 |
| `30 3 * * 1-5` | De lunes a viernes a las 3:30 |
| `0 4 1 * *` | El día 1 de cada mes a las 4:00 |
| `0 */6 * * *` | Cada 6 horas |
| `@daily`, `@weekly`, `@monthly` | A las 0:00 cada día, cada domingo o cada día 1 |

Cómo se comporta:

- **Solo comprueba**: no repara nada. Si encuentra enlaces rotos o desaparecidos, sale un aviso en
  la cabecera hasta que los repares y vuelvas a comprobar.
- La comprobación queda en la lista de trabajos con autor `auto`, y el panel muestra la última.
- Si a esa hora ya hay una comprobación en marcha, esa hora se salta y el panel lo indica.
- Si el contenedor estaba apagado a la hora prevista, esa comprobación no se recupera: se espera a
  la siguiente. Encender la programación o cambiar la expresión cuenta desde ese momento.
- El agente MCP ve la programación en `get_link_health`, pero no puede cambiarla.
