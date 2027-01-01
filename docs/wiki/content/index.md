# nas-sort

nas-sort es un contenedor con interfaz web para Unraid (o cualquier Docker). Ordena una librería
de series, anime y películas para Jellyfin **sin tocar los originales**. Crea en el pool (SSD) una
librería paralela con:

- **Carpetas reales** con los nombres que entiende Jellyfin.
- **Vídeos como symlinks** a los originales, que no se mueven, no se renombran y no se modifican.
- **Subtítulos, carátulas y NFO** como ficheros pequeños copiados o generados en el pool.

Todo lo que escribe queda en un journal y se puede deshacer.

```mermaid
flowchart LR
  O["/mnt/user/media<br/>originales (ro)"] -->|escanear| N[nas-sort]
  M[(TMDB · TheTVDB)] -->|identificar| N
  J[Jellyfin] -.->|pistas, solo lectura| N
  N -->|symlinks, subtítulos, NFO| D["/dest<br/>librería ordenada (SSD)"]
  D --> JF[Jellyfin]
  O -.->|el vídeo, al reproducir| JF
```

## Por dónde empezar

<div class="grid cards" markdown>

- **Quiero usarlo**

    Instálalo y sigue la [guía de primeros pasos](guia/primeros-pasos.md). Cada sección de la
    interfaz tiene su página en la [guía de uso](guia/index.md).

- **Quiero saber cómo funciona**

    Empieza por la [arquitectura](tecnica/arquitectura.md) y la
    [seguridad de los ficheros](tecnica/seguridad.md).

- **Quiero colaborar**

    Lee [desarrollo](tecnica/desarrollo.md) y `AGENTS.md` en la raíz del repositorio: son las
    reglas para personas y para asistentes de IA.

- **Quiero que lo maneje una IA**

    Configura el [servidor MCP](guia/mcp.md) y elige qué permisos darle.

</div>

## Principios

| Principio | Cómo se cumple |
| --- | --- |
| Los originales no se tocan | Se montan en solo lectura; solo el FS Guard escribe, y solo en el destino ([D-017](referencia/decisiones.md), D-018) |
| Ver antes de hacer | Cada acción tiene vista previa; el plan se puede exportar |
| Todo se puede deshacer | Journal en `journal.db` y `journal.jsonl`, con `fsync` (D-009) |
| La base de datos no se bloquea | Un escritor por BD, transacciones cortas, lecturas paginadas (D-008, D-010) |
| Solo datos sintéticos en las pruebas | Los tests generan árboles en `tmp_path`; nunca se prueba contra un NAS real (D-004) |
| Lo dudoso lo decides tú | Bajo el umbral de confianza, todo queda como propuesta |

La única excepción a "los originales no se tocan" es el modo
[reorganizar originales](guia/reorganizar.md): lo activas tú a propósito para mover los ficheros
reales a la estructura que ya has revisado (D-047).
