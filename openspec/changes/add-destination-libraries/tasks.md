# Tasks

> Proveedores con respuestas grabadas (`tests/fakes.py`); nunca red real en los tests.

## 1. Metadatos

- [x] 1.1 Contrastar con la documentación los endpoints de géneros, idioma original y
  calificaciones (TMDB `content_ratings`, `release_dates`; TheTVDB ficha extendida), y el formato
  de calificaciones que reconoce Jellyfin por país
- [x] 1.2 Migración: datos de clasificación por obra (`work_info`); guardarlos al identificar
- [x] 1.3 Trabajo que rellena los datos de las obras ya identificadas, con caché (`classify`)

## 2. Reglas

- [x] 2.1 Ajuste `libraries` con validación de carpetas (saneado, anidadas)
- [x] 2.2 Resolución de grupo (medida o por etiqueta) y anime según el proveedor
- [x] 2.3 Evaluación: primera regla que encaja y `Series`/`Movies` implícitas; vista previa

## 3. Plan

- [x] 3.1 El planificador usa la carpeta de la biblioteca; `versions` solo dentro de la misma
  biblioteca
- [x] 3.2 `<mpaa>` en los NFO con `rating_country` y respaldo `US`; sin calificación, nada

## 4. Interfaz y API

- [x] 4.1 *Ajustes → Organización*: editor de reglas con atajos (películas 4K, anime), país de
  la calificación, vista previa y avisos
- [x] 4.2 API de reglas y vista previa; el MCP ve la biblioteca de cada obra, sin cambiar reglas

## 5. Cierre

- [x] 5.1 Tests, `ruff`, build del frontend y `openspec validate add-destination-libraries --strict`
- [x] 5.2 Guía (ajustes, plan, Jellyfin: una biblioteca por carpeta y control parental con
  *bloquear sin calificación*), técnica y CHANGELOG
- [x] 5.3 D-058 a D-061 en `openspec/decisions.md`
