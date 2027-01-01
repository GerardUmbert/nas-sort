# Tasks

## 1. Backend

- [x] 1.1 `services/cron.py`: intérprete de cron de 5 campos, con atajos y mensajes en castellano
- [x] 1.2 Ajustes `link_check_auto` y `link_check_cron`, validados al guardar
- [x] 1.3 `services/schedule.py`: reloj de 30 s, lanza `link_check` con autor `auto`, salta si ya
  hay una, no recupera horas perdidas
- [x] 1.4 Aviso en el estado si la última comprobación tiene enlaces rotos o desaparecidos
- [x] 1.5 API `GET/PUT /api/links/schedule` y `GET /api/links/schedule/preview`
- [x] 1.6 MCP: `get_link_health` incluye la programación (solo lectura)
- [x] 1.7 Imagen con `tzdata`

## 2. Interfaz

- [x] 2.1 Panel *Comprobación programada* en *Salud de enlaces*: encender, expresión, atajos,
  próximas horas y última automática
- [x] 2.2 Etiquetas de los ajustes nuevos

## 3. Pruebas

- [x] 3.1 Cron: próximas horas, errores y normalización
- [x] 3.2 Reloj: apagada, a su hora, sin recuperar, saltar si hay otra, cambiar expresión
- [x] 3.3 API de la programación
- [x] 3.4 Original renombrado con otro nombre: se encuentra por inodo y el enlace conserva su
  nombre (solo en Linux)

## 4. Documentación

- [x] 4.1 Guía: salud de enlaces y ajustes; técnica: programación; CHANGELOG 0.3.0
- [x] 4.2 D-051 en `openspec/decisions.md`
