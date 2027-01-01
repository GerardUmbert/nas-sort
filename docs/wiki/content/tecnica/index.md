# Documentación técnica

Cómo está hecho nas-sort por dentro, para quien quiera entenderlo, auditarlo o colaborar.

| Página | Contenido |
| --- | --- |
| [Arquitectura](arquitectura.md) | Procesos, capas, módulos, trabajos de fondo y eventos |
| [Seguridad y FS Guard](seguridad.md) | Las capas que impiden tocar los originales; operaciones del FS Guard y modos |
| [Base de datos](base-de-datos.md) | Las tres bases de datos, el hilo escritor, los lectores, las migraciones y la prueba de estrés |
| [Journal y recuperación](journal.md) | Cómo se registra cada operación, cómo se deshace y cómo se recupera tras una caída |
| [Análisis e identificación](analisis.md) | Parser, agrupación, puntuación de candidatos y mapeo de episodios |
| [Planificador](planificador.md) | Cómo se construye un plan determinista, nombres y conflictos |
| [Reorganización](reorganizacion.md) | Cómo se calcula, aplica y deshace la reorganización de originales |
| [API REST](api.md) | Endpoints de `/api` |
| [Servidor MCP](mcp.md) | Protocolo, autenticación, niveles y herramientas |
| [Desarrollo](desarrollo.md) | Entorno, tests, lints, OpenSpec, versiones y CI |

Fuentes de verdad, por orden: las specs de OpenSpec (`openspec/`), las
[decisiones](../referencia/decisiones.md) `D-NNN`, el código y, por último, el plan maestro
`docs/PLAN.md`, que recoge la intención inicial.
