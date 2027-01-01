# Tasks

> Tests con `tests/trees/organized.yaml` (nombres inventados). El inventario real solo se usa en
> local y nunca se sube.

## 1. Parser

- [x] 1.1 Sufijos de copia, episodios `.5`, tokens `NCOP`/`NCED`/`Creditless` y carpetas de
  extras; `PARSER_VERSION` 2; corpus ampliado

## 2. Agrupación

- [x] 2.1 Número inicial por consenso de carpeta
- [x] 2.2 Separación por título solo con los vídeos sueltos de la carpeta
- [x] 2.3 Variantes por temporada doblada
- [x] 2.4 Extras con rol `extra` en el grupo de su serie; tests con `organized.yaml`

## 3. Plan

- [x] 3.1 Extras en `extras/` con sus subtítulos; tests

## 4. Cierre

- [x] 4.1 Tests, `ruff` y `openspec validate fix-organized-library-analysis --strict`
- [x] 4.2 Documentación: técnica (análisis y planificador), guía y CHANGELOG
- [x] 4.3 D-052 a D-056 en `openspec/decisions.md`
- [x] 4.4 Volver a pasar el inventario real en local: sin colisiones de episodio
