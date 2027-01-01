# Design

## Context

Comprobar un enlace hace `stat` del original, y eso despierta su disco. Una comprobación que se
lanza sola tiene que ser opcional y a la hora que diga el usuario. El servidor corre con un solo
worker de uvicorn y los trabajos ya tienen su gestor con límite por categoría.

## Decisions

### D-051: Comprobación de enlaces programada con cron, apagada por defecto
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:**
  - Dos ajustes: `link_check_auto` (sí/no, por defecto no) y `link_check_cron` (cron de 5 campos
    con `*`, rangos, pasos, listas, nombres en inglés y los atajos `@daily`, `@weekly`, `@monthly`
    y `@hourly`; por defecto `0 4 * * 0`). La expresión se valida al guardar.
  - Un hilo del servidor mira el reloj cada 30 s. Cuando llega la hora lanza `link_check` con
    autor `auto`. Si ya hay uno en cola o en marcha, esa hora se salta y queda anotada.
  - No se recuperan horas perdidas: si el contenedor estaba apagado, se espera a la siguiente.
    Encender la programación o cambiar la expresión cuenta desde ese momento.
  - Hora local del contenedor (`TZ`, que Unraid pasa a todos los contenedores). La imagen instala
    `tzdata`.
  - Solo comprueba. Reparar sigue siendo una acción del usuario o del agente con `mcp_allow_apply`.
  - El resultado se ve en la cabecera: un aviso si la última comprobación encontró enlaces rotos o
    desaparecidos.
  - El agente MCP puede leer la programación, pero no cambiarla (regla 5).
- **Alternativas:**
  - Cron del sistema dentro del contenedor. Se descarta: otro proceso, otra configuración y sin
    forma de verlo en la interfaz.
  - Intervalo fijo ("cada N horas"). Se descarta: el usuario quiere elegir la hora a la que los
    discos pueden despertar.
  - Dependencia externa (`croniter`). Se descarta: 150 líneas propias cubren lo necesario.
  - Webhook `ItemDeleted` de Jellyfin. Se deja para más adelante: llega cuando el episodio ya se ha
    quitado y la ruta que ve Jellyfin no es la del contenedor.

## Risks / Trade-offs

- Con la programación encendida, los discos se despiertan a la hora elegida.
- En el cambio de hora, una expresión en la hora que no existe o que se repite puede saltarse o
  adelantarse esa vez.
