# nas-sort

Ordena una librería de series y anime para Jellyfin **sin tocar los originales**.

nas-sort crea en el pool (SSD) una librería paralela:

- **Carpetas reales** con los nombres que entiende Jellyfin.
- **Vídeos como symlinks** a los originales, que nunca se mueven, renombran ni modifican.
- **Subtítulos, carátulas y NFO** como ficheros pequeños copiados al pool.

Se puede deshacer todo: cada operación queda registrada en un journal.

> Estado: fase 0 (cimientos). Todavía no escanea ni ordena nada. Ver [docs/PLAN.md](docs/PLAN.md).

## Cómo funciona

```
/mnt/user/media/anime catala/dragon ball/Dragon Ball Z/SD/01.avi    ← original (solo lectura)
                ▲
                │ symlink
/mnt/cache/nas-sort/Series/Dragon Ball Z (1989)/Season 01/
    Dragon Ball Z - S01E01 [SD].avi  →  /mnt/user/media/.../SD/01.avi
    Dragon Ball Z - S01E01 [SD].ca.srt   (copia pequeña)
```

Jellyfin lee la librería del pool. Los symlinks solo ocupan bytes, y el árbol de carpetas vive en
el SSD: navegarlo no despierta los discos del array. Un disco solo arranca cuando se reproduce o se
analiza su vídeo.

## Instalación en Unraid

1. **Construye la imagen** hasta que se publique en un registro:
   `docker build -f docker/Dockerfile -t nas-sort:latest .`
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
| `/mnt/user/media` | `/mnt/user/media` | **ro** | Los originales. Siempre en solo lectura y en la **misma ruta** que en el host |
| `/dest` | `/mnt/cache/nas-sort` | rw | La librería ordenada |

5. **En Jellyfin**:
   - Monta también `/mnt/user/media` en la **misma ruta** (puede ser `ro`). Si no, los symlinks
     apuntarán a una ruta que Jellyfin no ve.
   - Añade como biblioteca la carpeta de destino.
   - Deja desactivada la opción de fusionar series repartidas en varias carpetas.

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

### Decisiones y cambios

Todo cambio de comportamiento pasa por [OpenSpec](openspec/):

- `openspec list`: cambios en curso.
- `openspec validate <cambio> --strict`: comprueba un cambio.
- [openspec/decisions.md](openspec/decisions.md): índice de decisiones (D-001…).
