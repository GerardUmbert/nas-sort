# Design

## Context

El parseo se ejecuta sobre cientos de miles de nombres ya guardados en `library.db`; no toca el
disco. La agrupación debe ser visible y corregible, y un reescaneo no puede deshacer lo que el
usuario ya corrigió.

## Decisions

### D-026: Parser propio con reglas versionadas en lugar de guessit
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Contexto:** PLAN §7.3 proponía `guessit` + reglas. `guessit` no conoce `Capítol`/`Episodi`,
  confunde títulos catalanes y tarda milisegundos por nombre; explicar qué decidió es difícil.
- **Decisión:** parser propio con expresiones regulares ordenadas por prioridad
  (`SxxEyy`, `NxNN`, `TNEyy`, palabras `Capítol/Capítulo/Episodi/Episodio/Ep`, absoluto). Cada
  resultado guarda la regla ganadora y una confianza. `PARSER_VERSION` sube con cada cambio de
  reglas; al cambiar, se reanaliza todo.
- **Alternativas:** `guessit` (dependencia pesada, menos control), modelos de IA (no deterministas).
- **Consecuencias:** corpus de nombres de prueba obligatorio (≥ 95 %); sin proceso auxiliar: en
  un solo hilo se analizan >10 000 nombres por segundo.

### D-027: Agrupación determinista y correcciones fijadas
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Contexto:** reescanear no debe romper lo que el usuario revisó.
- **Decisión:** cada grupo tiene una clave natural `(raíz, carpeta, clave de serie, variante)`.
  Reagrupar actualiza por esa clave y conserva estado, nombre editado e identificación. Los
  ficheros que el usuario movió (unir/separar) quedan `pinned` y la agrupación automática no los
  mueve. Un grupo automático sin ficheros se borra; uno editado por el usuario se conserva vacío.
- **Alternativas:** regenerar todo (pierde correcciones), no reagrupar (no ve cambios).
- **Consecuencias:** columnas `groups.series_key`, `groups.root_id`, `groups.media_type`,
  `groups.edited`, `group_files.pinned`.

### D-028: Películas como grupos propios
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Contexto:** la librería también tiene películas sueltas en carpetas planas.
- **Decisión:** un vídeo sin episodio detectado se trata como película (`media_type = movie`),
  agrupada por título normalizado y año. Las series siguen siendo el foco de las fases 3–6.
- **Consecuencias:** la bandeja filtra por tipo; el planificador tendrá un layout de películas.

## Reglas de agrupación

1. Por cada carpeta con vídeos se sube mientras el nombre sea de temporada (`Temporada N`,
   `Season N`, `S02`, `T2`): esa es la carpeta del grupo.
2. Si el nombre de la carpeta del grupo, sin etiquetas ni años, queda vacío o todas sus palabras
   están en el nombre del padre, la serie toma el nombre del padre y la carpeta aporta la
   variante (`Dragon Ball Z/HD` → serie `Dragon Ball Z`, variante `HD`).
3. Si no, la carpeta es la serie y sus etiquetas son la variante (`dragonball HD` → serie
   `dragonball`, variante `HD`). Las carpetas hermanas con la misma clave son variantes de la
   misma serie.
4. Dentro de una carpeta, los vídeos con títulos distintos (carpetas planas) se separan por título.
5. Las carpetas antecesoras solo aportan contexto (idioma).

## Locking

El análisis lee `files` por páginas de 5000 con lecturas cortas, calcula todo en memoria y
escribe `parses`, `groups` y `group_files` en lotes de 1000 por el escritor.
