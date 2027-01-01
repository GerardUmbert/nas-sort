# Design

## Context

El parser (D-026) mira cada nombre por separado, y la agrupación (D-027, D-028) reparte los vídeos
por carpeta. Con una librería ya ordenada, las carpetas dicen mucho más que cada nombre suelto: una
carpeta `Season 01` con `01 …` a `26 …` numera por delante, y todo lo que está dentro de
`Serie (2010)/` es de esa serie. Estos casos salieron de un inventario real (solo texto, nunca
subido al repo). Los tests los reproducen con nombres inventados en `tests/trees/organized.yaml`.

## Decisions

### D-052: El número inicial gana por consenso de carpeta, y los sufijos de copia no cuentan
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:**
  - Un sufijo de copia al final del nombre (` (N)` o `_N`, con N de una cifra) se ignora si queda
    otro número en el nombre. `Serie_2.mkv` sigue siendo el episodio 2.
  - En una carpeta con al menos 3 vídeos que empiezan por un número, si esos números iniciales son
    distintos en al menos el 80 % de los vídeos, el número inicial es el episodio de todos los que
    tienen una lectura de número suelto (`absoluto` o `absoluto-ambiguo`). La regla queda como
    `numero-inicial`.
  - Si todos empiezan por el mismo número (`86 Vuitanta 01`, `86 Vuitanta 02`), ese número es del
    título y no cambia nada.
- **Alternativas:**
  - Preferir siempre el número inicial. Se descarta: rompe las series cuyo título empieza por un
    número.
  - Mirar el nombre de la carpeta de la serie. Se descarta: la carpeta `Season 01` no lo tiene, y
    el consenso funciona igual en carpetas planas.

### D-053: Los episodios `.5` son especiales sin número
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:** un número suelto seguido de `.5` (`12.5`, `04.5`) da temporada 0, sin episodio y
  con la regla `decimal`. El mapeo lo intenta por título. Si no encaja, queda sin mapear para que el
  usuario lo asigne en la matriz.
- **Alternativas:** asignarlo a `S00E12`. Se descarta: en el catálogo, el especial 12 casi nunca es
  el episodio 12.5, y un enlace erróneo es peor que uno pendiente.

### D-054: Extras de Jellyfin en `extras/`
- **Fecha:** 2027-01-01 · **Estado:** aceptada. Acota D-028: un extra no forma una película aparte.
- **Decisión:**
  - Son extras los vídeos cuya carpeta directa se llama `Extras`, `Extra`, `Featurettes`,
    `Trailers`, `Behind the Scenes`, `Deleted Scenes`, `Interviews`, `Bonus` o `Making of`, y los
    que llevan `NCOP`, `NCED` o `Creditless` en el nombre.
  - `Extras` deja de ser la temporada 0. `Specials`, `Especiales`, `OVA` y `Season 0` lo siguen
    siendo.
  - Las carpetas de extras no crean grupos. Sus vídeos van al grupo de la serie de su carpeta (o a
    la película, si solo hay una) con rol `extra`. Si no hay ninguno, el vídeo se trata como antes,
    como película.
  - El rol `extra` no se identifica, no se mapea, no se analiza con `ffprobe` y no cuenta como
    episodio.
  - En el plan, cada extra se enlaza en `<carpeta de la obra>/extras/<nombre original>`. Sus
    subtítulos lo siguen, igual que en los episodios.
- **Alternativas:** carpetas por tipo de Jellyfin (`trailers/`, `featurettes/`…). Se descarta por
  ahora: `extras/` vale para todos y el origen casi nunca distingue el tipo.

### D-055: Las subcarpetas de temporada son de la serie de su carpeta
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:** la separación por título (regla 4 de la agrupación) solo mira los vídeos sueltos de
  la carpeta. Si la carpeta tiene nombre de serie, los vídeos de sus subcarpetas de temporada y de
  especiales van a esa serie, aunque su título sea otro (`Serie x2 - 04.5`). En las carpetas
  genéricas (`anime/`, `Descargas/`) se sigue separando por título.
- **Alternativas:** unir títulos que empiezan igual. Se descarta: `Naruto` y `Naruto Shippuden`
  sueltos en una carpeta son dos series.

### D-056: Dos carpetas con la misma temporada dan variantes
- **Fecha:** 2027-01-01 · **Estado:** aceptada
- **Decisión:** si en una serie hay dos carpetas de temporada con el mismo número (`Season 01` y
  `Season 01 Catala`), la que lleva etiquetas aporta una variante (`ca`). La etiqueta se une a la
  variante de la carpeta, si la tiene. Los subtítulos van con los vídeos de su carpeta. Una
  temporada sola con etiquetas (`Season 2 [720p]`) no crea variante: se quedaría con la serie
  partida en dos carpetas.
- **Alternativas:** dejar las dos en un grupo y resolverlo en el plan como versiones. Se descarta:
  con el layout `split` el plan choca en cada episodio, y las variantes ya tienen su camino
  (`versions`, D-042).

## Risks / Trade-offs

- El reanálisis al arrancar puede mover ficheros de grupo en series que ya se habían revisado. Las
  correcciones del usuario quedan fijadas y no se pisan (D-027).
- Con el layout `versions`, dos variantes con un extra de igual nombre chocan en `extras/`. El
  plan lo marca como conflicto, como cualquier otro destino repetido.
- El umbral del 80 % y el mínimo de 3 vídeos del consenso son heurísticos. Los tests cubren los
  dos lados: títulos con número y numeración inicial.
