# Glosario

| Término | Significado |
| --- | --- |
| **Original** | Un fichero de la librería tal como está en el NAS. nas-sort no lo modifica |
| **Raíz de origen** | Carpeta de originales montada en el contenedor (p. ej. `/mnt/user/media/anime catala`) |
| **Raíz de destino** | Carpeta donde se crea la librería ordenada (p. ej. `/dest`, en el pool) |
| **Librería ordenada** | Carpetas reales con symlinks a los originales, subtítulos y NFO, que lee Jellyfin |
| **Symlink** (enlace) | Un fichero diminuto que solo guarda la ruta del original. Moverlo o borrarlo no afecta al original |
| **Inventario** | `inventario.tsv`: lista de ficheros generada con `find` en el NAS, para analizar sin montar nada |
| **Grupo** | Ficheros que nas-sort cree que son una variante de una obra |
| **Obra** | La serie o película identificada en TMDB o TheTVDB |
| **Variante** | Una edición concreta en el origen: `HD`, `SD`, `Català`, `Remaster`… |
| **Familia** | Las variantes de una misma obra, que se identifican juntas |
| **Orden de episodios** | Cómo numera el proveedor: emisión, DVD, absoluto o un grupo de episodios |
| **Mapeo** | Fichero → temporada y episodio (y episodio final si es multiepisodio) |
| **Matriz** | Tabla episodios × variantes: presentes, faltan, duplicados, dudosos |
| **Propuesta** | Cambio sugerido (por una regla o por un agente) que espera tu decisión |
| **Plan** | Lista determinista de operaciones (`mkdir`, `symlink`, `copy_small_file`, `write_nfo`) con un hash |
| **Layout** | Forma de la librería: `split` (una carpeta por variante) o `versions` (variantes como versiones) |
| **Preflight** | Comprobaciones antes de aplicar; nada se escribe si fallan |
| **Ejecución** | La aplicación de un plan, un deshacer, una reparación o una reorganización, registrada en el journal |
| **Journal** | Registro de cada operación de disco en `journal.db` y `journal.jsonl` |
| **FS Guard** | El único módulo del código que puede escribir fuera de `/config` |
| **Salud de enlaces** | Comprobación de que cada symlink creado sigue resolviendo a su original |
| **Reorganización** | Mover los originales a la estructura de la librería ordenada (modo `reorganize`) |
| **Autor** | Quién hizo un cambio: `user` (la interfaz), `ai` (el MCP) o `auto` (reglas) |
| **MCP** | Model Context Protocol: cómo un agente de IA usa las herramientas de nas-sort |
| **Pool** | En Unraid, el almacenamiento en SSD (`/mnt/cache`) fuera del array |
| **Spin down** | Discos del array parados para ahorrar; leerlos los despierta |
| **`D-NNN`** | Identificador de una [decisión](decisiones.md) del proyecto |
