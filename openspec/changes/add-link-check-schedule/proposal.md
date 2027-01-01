# Proposal

## Why

Si alguien mueve o renombra un original fuera de nas-sort, su enlace se rompe sin que nada avise:
Linux no lo señala y Jellyfin solo se entera en su siguiente escaneo, cuando ya quita el episodio.
Hoy la comprobación de enlaces solo se lanza a mano. El usuario quiere que se haga sola, y poder
decidir cuándo.

## What Changes

- Ajustes `link_check_auto` (apagado por defecto) y `link_check_cron` (expresión cron de 5 campos,
  por defecto `0 4 * * 0`, domingo a las 4:00, hora del contenedor).
- Un reloj interno lanza el trabajo `link_check` con autor `auto` cuando toca. Solo comprueba: no
  repara nada.
- Si la última comprobación encontró enlaces rotos o desaparecidos, sale un aviso en la cabecera.
- API: `GET/PUT /api/links/schedule` y `GET /api/links/schedule/preview?cron=`. En la página
  *Salud de enlaces*, un panel para encenderla, elegir la expresión (con atajos) y ver las próximas
  horas.
- MCP: `get_link_health` devuelve también la programación. Ninguna herramienta la cambia.
- La imagen instala `tzdata` para respetar `TZ`.

Decisión nueva: D-051.

## Capabilities

### Modified Capabilities
- `link-health`: comprobación programada y aviso de enlaces rotos.

## Impact

- Sin dependencias nuevas: el intérprete de cron es propio.
- Con la programación encendida, la comprobación hace `stat` de cada original y despierta los discos
  del array a la hora elegida.
