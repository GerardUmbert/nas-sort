# Tasks

> Todo en árboles sintéticos de `tmp_path`; el sondeo de escritura simula orígenes `ro`.

## 1. Ejecución

- [x] 1.1 Preflight con enlace de prueba registrado; tests
- [x] 1.2 Trabajo `apply` por lotes durables: journal, verificación, idempotencia, original
  cambiado, ENOSPC, EACCES, cancelación; tests
- [x] 1.3 Confirmación y 409/422 en la API; tests

## 2. Deshacer y recuperación

- [x] 2.1 Deshacer completo o por carpeta con vista previa; tests de ida y vuelta
- [x] 2.2 Recuperación de `pending` al arrancar; tests

## 3. Salud de enlaces

- [x] 3.1 Migración 6 y trabajo `link_check`; tests
- [x] 3.2 Candidatos y reparación deshacible; tests

## 4. Interfaz

- [x] 4.1 Aplicar desde el plan (preflight + confirmación), Ejecuciones, Salud de enlaces

## 5. Cierre

- [x] 5.1 `openspec validate add-link-execution --strict`
