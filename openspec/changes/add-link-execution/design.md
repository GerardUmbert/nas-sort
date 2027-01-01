# Design

## Context

Es la primera fase que escribe fuera de `/config`. El FS Guard (fase 0) ya valida rutas, nunca
sobrescribe y es idempotente (`done`/`exists`/`gone`). Falta orquestarlo con el journal y con las
comprobaciones del PLAN.

## Decisions

### D-037: Orquestación sobre el FS Guard y el journal, por lotes durables
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:** las operaciones del plan van en lotes de 100. Todo el lote queda `pending` en el
  journal (jsonl con un solo fsync y una transacción en `journal.db`) antes de llamar al FS Guard;
  cada operación se verifica en disco (el enlace apunta al objetivo; el hash del fichero coincide),
  y al final del lote se registra `done` si cambió el disco o `skipped` si ya estaba igual. Un fsync
  por operación costaba unos 60 ms por operación (más de hora y media con 100.000); con lotes, la
  garantía es la misma, porque tras una caída la recuperación mira el disco (D-039). Si la
  ejecución se para a mitad de lote, lo que no llegó a ejecutarse se cierra como `skipped`.
  El enlace de prueba del preflight se crea al empezar la ejecución, con el journal, y su
  operación queda `undone` en cuanto se quita. Una carpeta solo es `done` si la creó esta
  ejecución: así deshacer nunca borra una carpeta ajena. Antes de enlazar o copiar se hace
  `lstat` del original: si su tamaño o su `mtime` no coinciden con el plan, la operación falla
  («el original ha cambiado»). `ENOSPC` detiene la ejecución; cualquier otro error falla solo esa operación. Un plan `blocked` no se
  aplica, y aplicar exige confirmar el número de operaciones.
- **Consecuencias:** repetir una ejecución es seguro: todo sale `skipped`.

### D-038: Deshacer y reparar solo lo que sigue siendo nuestro
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:** deshacer recorre en orden inverso las operaciones `done` de una ejecución (o de
  una carpeta) y crea una ejecución `undo` con su propio journal. Enlaces: solo si siguen apuntando
  al objetivo registrado. Ficheros: solo si su hash coincide. Carpetas: solo si están vacías. Lo
  demás se deja y se lista como «no deshecho, revisar». La vista previa (`dry_run`) hace las
  mismas comprobaciones sin escribir. Reparar un enlace roto es una ejecución `apply` con dos
  operaciones (quitar el enlace propio, crear el nuevo) y la operación original pasa a `undone`.

### D-039: Recuperación al arrancar sin repetir nada a ciegas
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:** al arrancar, cada operación `pending` se mira en disco: enlace con el objetivo
  registrado o fichero con el hash esperado → `done`; carpeta existente → `skipped` (no se sabe si
  la creamos: nunca se borrará); lo demás → `failed` («interrumpida»). Las ejecuciones que seguían
  en marcha pasan a `interrupted`. Nada se vuelve a ejecutar solo.

## Salud de enlaces

El trabajo `link_check` recorre los enlaces `done` de las ejecuciones `apply` y guarda su estado en
`link_health`: `ok`, `broken` (el objetivo no existe), `changed` (apunta a otro sitio) o `missing`
(el enlace ya no está). Para los rotos busca candidatos en el último escaneo: mismo inodo, o mismo
tamaño y mismo nombre. Comprobar los objetivos hace `stat` en los originales: puede despertar
discos, y la interfaz lo avisa.

## Esquema (migración 6)

- `link_health(run_id, seq, dst_path, target, state, candidate_file_id, candidate_path,
  checked_at)`, PK `(run_id, seq)`.
