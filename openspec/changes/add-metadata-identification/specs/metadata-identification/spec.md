# Spec Delta

## Purpose

Identificar cada serie o película en TMDB o TheTVDB de forma explicable, sin exponer las claves
del usuario y sin bloquear la BD.

## ADDED Requirements

### Requirement: Claves protegidas
Las claves de TMDB, TheTVDB y Jellyfin MUST NOT aparecer en logs, respuestas de la API, la caché
HTTP ni mensajes de error.

#### Scenario: Caché sin clave
- **WHEN** se guarda en `cache.db` una respuesta pedida con `api_key`
- **THEN** ni la clave de la caché ni la URL guardada contienen la clave

#### Scenario: Error sin clave
- **WHEN** el proveedor responde `401`
- **THEN** el error del trabajo dice que la clave no es válida sin mostrarla

### Requirement: Caché y límite de ritmo
El cliente SHALL servir desde `cache.db` las respuestas vigentes (búsquedas 1 día, fichas 7 días),
limitar las peticiones por proveedor a `metadata_rate_per_s` y reintentar `429` y `5xx` con espera.
Ninguna petición HTTP MUST ocurrir dentro de una transacción.

#### Scenario: Segunda búsqueda
- **WHEN** se repite la misma búsqueda dentro del día
- **THEN** no se hace ninguna petición de red

#### Scenario: Límite del proveedor
- **WHEN** el proveedor responde `429` con `Retry-After: 1`
- **THEN** el cliente espera y repite la petición

### Requirement: Identificación automática
El sistema SHALL buscar cada serie en los idiomas configurados, puntuar los candidatos por título
(incluidos los alternativos), año y número de episodios, e identificar el grupo si el mejor llega
a `identify_threshold` con una ventaja ≥ 5 sobre el segundo.

#### Scenario: Título en catalán
- **WHEN** un grupo se llama `Bola de Drac Z` y el candidato tiene ese título alternativo
- **THEN** el grupo queda identificado con ese candidato y su confianza

#### Scenario: Variantes hermanas
- **WHEN** se identifica `dragonball` con variantes `HD` y `SD`
- **THEN** los dos grupos reciben la misma identificación con una sola búsqueda

### Requirement: Propuestas por debajo del umbral
Si la identificación no es segura, el sistema SHALL crear una propuesta `identification` pendiente
con los mejores candidatos, marcar el grupo `review` y MUST NOT identificarlo.

#### Scenario: Dos candidatos empatados
- **WHEN** dos candidatos obtienen la misma puntuación
- **THEN** hay una propuesta pendiente con ambos y el grupo no tiene identificación

#### Scenario: Aceptar
- **WHEN** el usuario acepta un candidato de la propuesta
- **THEN** el grupo queda identificado con autor `user` y la propuesta pasa a `accepted`

### Requirement: Identificación manual
El usuario SHALL poder buscar en un proveedor y fijar proveedor, ID y orden de un grupo (y
opcionalmente de sus hermanos). La identificación automática MUST NOT reemplazar una manual.

#### Scenario: Reidentificar
- **WHEN** se relanza la identificación tras fijar una manual
- **THEN** la identificación manual sigue igual

### Requirement: Sin claves
Sin ninguna clave de proveedor, el trabajo de identificación SHALL terminar con un mensaje que
indica configurar una en Ajustes, sin fallar el resto de la aplicación.

#### Scenario: Sin claves
- **WHEN** se lanza la identificación sin claves configuradas
- **THEN** el trabajo termina como fallido con ese mensaje
