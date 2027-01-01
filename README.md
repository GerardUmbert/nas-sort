# nas-sort

Ordena una librería de series y anime para Jellyfin **sin tocar los originales**.

nas-sort crea en el pool (SSD) una librería paralela:

- **Carpetas reales** con los nombres que entiende Jellyfin.
- **Vídeos como symlinks** a los originales, que nunca se mueven, renombran ni modifican.
- **Subtítulos, carátulas y NFO** como ficheros pequeños copiados al pool.

Se puede deshacer todo: cada operación queda registrada en un journal.

**Documentación:** [web](https://gerardumbert.github.io/nas-sort/) ·
[guía de uso](https://gerardumbert.github.io/nas-sort/wiki/guia/) ·
[documentación técnica](https://gerardumbert.github.io/nas-sort/wiki/tecnica/). Las fuentes
están en [`docs/`](docs/README.md) y se publican con cada versión.

## Cómo funciona

```
/mnt/user/media/anime catala/dragon ball/Dragon Ball Z/SD/01.avi    ← original (solo lectura)
                ▲
                │ symlink
/mnt/cache/nas-sort/Series/Dragon Ball Z (1989) [tmdbid-N] - SD/Season 01/
    Dragon Ball Z S01E01.avi     →  /mnt/user/media/.../SD/01.avi
    Dragon Ball Z S01E01.ca.srt     (copia pequeña)
```

Jellyfin lee la librería del pool. Los symlinks solo ocupan bytes, y el árbol de carpetas vive en
el SSD: navegarlo no despierta los discos del array. Un disco solo arranca cuando se reproduce o se
analiza su vídeo.

## Instalación en Unraid

1. **La imagen** se publica en `ghcr.io/gerardumbert/nas-sort` (ver [Versiones](#versiones)).
   El repositorio es privado, así que el paquete también lo es al principio. Elige una:
   - En GitHub → *Packages → nas-sort → Package settings*, cambia la visibilidad del paquete a
     *Public*. El código sigue privado.
   - O, en el terminal de Unraid, ejecuta `docker login ghcr.io` con tu usuario y un token con
     permiso `read:packages`.
2. **Crea el share de destino** (p. ej. `nas-sort`) con *Primary storage* en el pool (`cache`) y
   *Secondary storage* en *None*, para que el mover nunca lo pase al array.
3. **Copia la plantilla** [`unraid/my-nas-sort.xml`](unraid/my-nas-sort.xml) con **ese nombre
   exacto** a `/boot/config/plugins/dockerMan/templates-user/my-nas-sort.xml`.
   - Deja **una sola plantilla** con `<Name>nas-sort</Name>` en esa carpeta.
   - Si hay otra copia con otro nombre, Unraid puede usarla al actualizar y recrear el contenedor
     sin tus rutas.
4. En *Docker → Add Container* elige la plantilla `nas-sort` y revisa las rutas:

| Ruta en el contenedor | Ruta en el host | Modo | Notas |
|---|---|---|---|
| `/config` | `/mnt/cache/appdata/nas-sort` | rw | En el pool, **nunca** `/mnt/user/appdata`: SQLite y FUSE no se llevan bien |
| `/mnt/user/media` | `/mnt/user/media` | **ro** | Los originales. En solo lectura (salvo para [reorganizarlos](#reorganizar-los-originales)) y en la **misma ruta** que en el host |
| `/dest` | `/mnt/cache/nas-sort` | rw | La librería ordenada |

5. **En Jellyfin**:
   - Monta también `/mnt/user/media` en la **misma ruta** (puede ser `ro`). Si no, los symlinks
     apuntarán a una ruta que Jellyfin no ve.
   - Añade como biblioteca la carpeta de destino.
   - Deja desactivada la opción de fusionar series repartidas en varias carpetas.

### Tailscale e icono

- Para entrar por Tailscale, activa la integración de Tailscale de Unraid en el contenedor. No
  hace falta configurar nada en nas-sort: la interfaz usa rutas relativas y no comprueba el
  host, así que funciona con la IP de la red local, la de Tailscale o el nombre MagicDNS.
- Deja el puerto igual a los dos lados (`8737:8737`). Serve apunta al puerto del host, y el
  icono de la plantilla lo sirve el propio contenedor en `http://127.0.0.1:8737/icon.png`. Con
  otro puerto en el host, la URL de Tailscale y el icono fallan aunque en la red local vaya bien.

### Identificación (TMDB, TheTVDB y Jellyfin)

- En *Ajustes* pon una clave de **TMDB** (clave v3 o token de lectura, gratis con una cuenta de
  TMDB) y/o de **TheTVDB**. Sin ninguna, nas-sort agrupa pero no identifica.
- Tras cada escaneo se identifica solo lo que está claro. Lo dudoso queda en *Propuestas* hasta que
  lo decides; nada dudoso entra en un plan.
- Las variantes (HD, SD…) de una misma serie comparten identificación, y la matriz muestra qué
  episodios tiene cada una.
- **Jellyfin es opcional y solo se lee.** No hace falta ser administrador:
  - Con la web de Jellyfin abierta y tu sesión iniciada, pega en la consola del navegador (F12) el
    fragmento que aparece en *Fuentes → Pistas de Jellyfin*. Descarga `jellyfin-items.json`.
  - Súbelo en esa misma sección.
  - También puedes poner en *Ajustes* la URL y un token (de API o de sesión) para consultarlo
    directamente.
- Lo que dice Jellyfin es una pista, no la verdad: si se equivoca, nas-sort no le hace caso.

### Modo de escritura

- **Solo lectura (por defecto):** el contenedor arranca en `NASSORT_MODE=readonly`. No escribe nada
  fuera de `/config`.
- **Escritura:** para aplicar planes, cambia a `NASSORT_MODE=write`.
- **Comprobación:** aunque estés en modo `write`, nas-sort **se niega a aplicar** si detecta que los
  originales están montados con escritura.
- **Reorganizar originales:** `NASSORT_MODE=reorganize`, con los originales montados en `rw`. Es el
  único modo que puede mover tus ficheros reales. Mira
  [Reorganizar los originales](#reorganizar-los-originales).

### Calidad y versiones

- En el detalle de una serie identificada, *Analizar calidad* pasa `ffprobe` por los vídeos de la
  obra y de todas sus variantes, y guarda la resolución, el códec, la tasa de bits y las pistas.
  - Solo lee la cabecera de cada vídeo, pero despierta los discos donde estén.
  - No se repite si los ficheros no han cambiado.
- La tabla *Por episodio* compara las variantes: marca la mejor versión (★) y los episodios que
  faltan en cada una.
- Al generar el plan puedes elegir entre dos layouts:
  - **Una carpeta por variante** (por defecto): `Serie (año) [tmdbid-N] - HD/` y `… - SD/`.
  - **Variantes como versiones:** una sola carpeta por obra, con `Serie S01E01 - 1080p.mkv` y
    `Serie S01E01 - 480p.avi` juntos, para que Jellyfin los muestre como versiones del mismo
    episodio. Sin análisis de calidad, la etiqueta es la de la variante (HD, SD). Las ediciones
    distintas (Z, Kai) nunca se juntan.
  - Antes de usarlo en toda la librería, pruébalo con una sola serie en Jellyfin.

### Aplicar, deshacer y reparar

1. En el detalle de un plan, pulsa *Comprobar antes de aplicar*. Se comprueba:
   - el modo de escritura;
   - que los orígenes están en solo lectura;
   - que el destino es escribible;
   - que el plan no tiene conflictos;
   - que los originales están montados;
   - el espacio libre;
   - una muestra de originales sin cambios.
2. Para aplicar, escribe el número de operaciones. Al empezar se crea y se quita un enlace de
   prueba. Después se aplica en lotes de 100: cada lote queda en el journal antes de tocar el disco,
   y cada operación se verifica al terminar. Nunca se sobrescribe nada. Si un original ha cambiado
   desde el escaneo, su operación falla y las demás siguen. Si el destino se llena, se para.
3. En *Ejecuciones* puedes deshacer una ejecución entera o una sola carpeta. Primero ves qué se
   quitaría. Solo se quita lo que sigue siendo nuestro; lo que alguien haya cambiado se conserva.
4. Si el contenedor se reinicia a mitad, al arrancar mira el disco, cierra lo que quedó a medias y
   no repite nada.
5. *Salud de enlaces* detecta los enlaces rotos cuando un original se mueve o se renombra fuera de
   nas-sort, y propone el fichero nuevo a partir del último escaneo. Comprobar puede despertar los
   discos. Reparar es una ejecución más, y también se puede deshacer.

### Reorganizar los originales

Cuando la librería de enlaces ya está como quieres, puedes ordenar también los ficheros **reales**
con la misma estructura. nas-sort mueve cada original a la ruta de su enlace, dentro de la misma
carpeta de origen, y vuelve a apuntar el enlace allí. Jellyfin sigue usando la librería de
enlaces y no nota nada.

- **Cómo mueve:** solo con `rename` dentro de la misma raíz de origen. En Unraid, dentro de un
  mismo share, eso no copia datos: cada fichero se queda en su disco.
  - Nunca copia ni sobrescribe.
  - Si un movimiento cambiaría de disco o de share (`EXDEV`), se para sin copiar nada.
  - Antes de mover cada fichero comprueba que sigue siendo el del escaneo.
- **Adónde:** a `<origen>/<subcarpeta>/<ruta del enlace>`. La subcarpeta es `Organizado` por
  defecto, y puede quedar vacía para usar la raíz. Lo que no tiene enlace (extras, ficheros sin
  identificar) se queda donde está. Las carpetas que quedan vacías se quitan, si quieres.
- **Lo que se conserva:** la BD sigue a los ficheros, así que se conservan los grupos, los
  episodios y las identificaciones. No hace falta volver a escanear.

Pasos:

1. **Para el contenedor.** En Unraid, edita el contenedor:
   - Cambia la ruta de los originales de `ro` a `rw` (*Access Mode: Read/Write*).
   - Pon `NASSORT_MODE=reorganize`.
   - No crees otra plantilla: edita la misma (`my-nas-sort.xml`, una sola con ese `<Name>`).
2. En *Reorganizar originales*, elige el origen, la subcarpeta y, si quieres empezar por poco, una
   sola carpeta de la librería (por ejemplo `Series/Nombre (año) [tmdbid-N]`). Pulsa
   *Calcular plan*: no mueve nada.
3. Revisa las operaciones y los conflictos. Si algo ya ocupa un destino o dos ficheros irían al
   mismo sitio, el plan queda bloqueado.
4. Pulsa *Comprobar antes de mover* y escribe el número de ficheros para confirmar.
5. En *Ejecuciones* puedes **deshacerlo**: cada fichero vuelve a su ruta y cada enlace a apuntar
   allí. Solo vuelve lo que sigue como se dejó.
6. **Al terminar, vuelve a `ro` y `NASSORT_MODE=readonly`** (o `write`).

> **Ojo:** cualquier otro programa que use las rutas antiguas deja de encontrar esos ficheros:
> otro Jellyfin o Plex que indexe los originales, Sonarr o Radarr, o un cliente de torrents que
> todavía los esté compartiendo. Páralos o actualízalos antes.

### Servidor MCP (para una IA)

Un agente de IA compatible con MCP puede manejar nas-sort por ti, con los permisos que le des en
*Ajustes*:

| Permiso | Qué puede hacer el agente |
| --- | --- |
| Solo el token | Leer todo, proponer (identificar, asignar episodios, renombrar, unir o separar grupos) y generar planes sin aplicarlos. |
| + *Permitir al agente lanzar análisis y decidir propuestas* | Escanear, agrupar, identificar, analizar la calidad, comprobar enlaces, aceptar o rechazar propuestas y cancelar trabajos. Solo lee los originales. |
| + *Permitir al agente aplicar, deshacer y reparar* | Aplicar planes, deshacer ejecuciones y reparar enlaces en el destino. Necesita el modo escritura, pasa por el mismo preflight y tiene que confirmar el número de operaciones, igual que tú en la interfaz. |
| + *Permitir al agente mover los ficheros originales* | Aplicar y deshacer [reorganizaciones de los originales](#reorganizar-los-originales). Necesita el modo `reorganize` y confirmar el número de ficheros. Calcular y revisar el plan no necesita este permiso. |

El agente nunca puede cambiar ajustes, el modo ni el token. Todo lo que hace queda con autor
`ai`, y en *Ejecuciones* ves y puedes deshacer lo que haya aplicado. Si cambias un permiso,
reconecta el cliente para que vea la lista nueva de herramientas.

1. En *Ajustes*, pon un token MCP largo y aleatorio (por ejemplo, el resultado de
   `openssl rand -hex 32`). Mientras esté vacío, el MCP está apagado.
2. Configura tu cliente MCP con transporte HTTP:

   ```json
   {
     "mcpServers": {
       "nas-sort": {
         "type": "http",
         "url": "http://<ip-del-nas>:8737/mcp",
         "headers": { "Authorization": "Bearer <tu-token>" }
       }
     }
   }
   ```

   A través de Tailscale, usa la URL de Tailscale del contenedor con `/mcp` al final.
3. Para apagarlo, borra el token.

## Desarrollo

Reglas para personas e IAs: [AGENTS.md](AGENTS.md). La más importante: **nunca probar contra
carpetas reales ni contra el NAS**. Todo test usa árboles sintéticos en carpetas temporales.

```sh
# Backend (Python 3.14)
cd backend
python -m venv .venv && .venv/bin/pip install -e ".[dev]"   # Windows: .venv\Scripts\pip
python -m pytest                   # tests rápidos
python -m pytest -m stress         # estrés de BD (60 s; NASSORT_STRESS_SECONDS para acortar)
ruff check . && ruff format --check .

# Frontend
cd frontend && npm ci && npm run dev    # proxy a la API en 127.0.0.1:8737

# API local con datos sintéticos
python -m devtools.synth tests/trees/dragon-ball.yaml /tmp/nassort-demo/media
NASSORT_CONFIG_DIR=/tmp/nassort-demo/config NASSORT_SOURCE=/tmp/nassort-demo/media \
  NASSORT_DEST=/tmp/nassort-demo/dest python -m nassort.app
```

### Probar con la estructura real sin tocarla

En el NAS se puede generar un inventario de solo texto, que nunca debe subirse al repo:

```sh
nice -n 19 ionice -c3 find "/mnt/user/media/anime catala" -type f \
  -printf '%s\t%T@\t%i\t%n\t%p\n' > /mnt/user/appdata/inventario-anime.tsv
```

Luego, en tu equipo, se recrea la estructura con ficheros vacíos:

```sh
python -m devtools.synth inventario-anime.tsv /tmp/nassort-inventario
```

### Versiones

No hay CI en los commits, ramas ni pull requests: el único workflow
([`release.yml`](.github/workflows/release.yml)) se lanza al empujar un tag de versión.
Pasa los tests, el frontend y OpenSpec, construye la imagen, la prueba con un árbol sintético en
solo lectura y después la publica.

| Tag | Imagen | Release |
|---|---|---|
| `v1.2.3` | `:1.2.3` y `:latest` | Sí, con las notas de `CHANGELOG.md` |
| `dev-v1.2.3` | `:dev` (siempre el mismo tag, para probar en el NAS) | No |

```bash
# 1. Añade la sección "## [1.2.3]" a CHANGELOG.md y haz commit.
# 2. Crea el tag y súbelo:
git tag v1.2.3 && git push origin v1.2.3
```

La versión que muestra la aplicación (`/api/status`) sale del tag.

### Decisiones y cambios

Todo cambio de comportamiento pasa por [OpenSpec](openspec/):

- `openspec list`: cambios en curso.
- `openspec validate <cambio> --strict`: comprueba un cambio.
- [openspec/decisions.md](openspec/decisions.md): índice de decisiones (D-001…).
