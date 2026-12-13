# Arquitectura de EngiBot

## Vista de componentes

```mermaid
flowchart LR
    U[Usuario en Telegram] -->|comandos y botones| B[bot.py<br/>capa reactiva]
    B --> Q[questionnaire.py]
    B --> C[cv.py + profile.py]
    B --> D[(database.py<br/>SQLite)]
    J[JobQueue<br/>cada 6 h] --> S[search.py<br/>ciclo de búsqueda]
    B -->|/buscar| S
    S --> F[sources/greenhouse.py<br/>sources/lever.py]
    F --> H[sources/http.py<br/>reintentos y caché]
    H --> API[(APIs públicas)]
    S --> SC[scoring.py]
    SC --> L[learning.py]
    S --> D
    D --> B
    B --> E[export.py<br/>CSV]
```

## Responsabilidades

| Módulo | Responsabilidad |
|---|---|
| `main.py`, `config.py` | Arranque, configuración desde `.env` y logging. |
| `bot.py` | Comandos, botones y planificación del ciclo automático. |
| `search.py` | Recoger ofertas de las fuentes de forma concurrente, deduplicar, puntuar y guardar. |
| `sources/*` | Una clase por fuente. Descarga con reintentos, caché de 300 s y disyuntor tras fallos repetidos. |
| `scoring.py` | Nota 0 a 100 con motivos. Puerta de relevancia, ubicación, nivel y penalización por tecnologías ausentes. |
| `learning.py` | Ajuste acotado de la nota según el feedback del usuario. |
| `cv.py`, `profile.py`, `questionnaire.py` | Leer el CV, extraer el perfil y confirmarlo con el usuario. |
| `database.py` | Persistencia de ofertas, feedback, notificaciones, perfiles y ejecuciones. |
| `export.py` | Exportación a CSV con protección frente a inyección de fórmulas. |

## Ciclo del agente

1. **Percibir:** consultar las fuentes (nunca al arrancar; manual con `/buscar` o a las 6 h de iniciar el bot).
2. **Creer:** actualizar la base de datos con ofertas nuevas, sin duplicados.
3. **Decidir:** puntuar cada oferta para cada usuario con su perfil y su feedback.
4. **Actuar:** notificar las pendientes por encima de la nota mínima y registrar la notificación.
5. **Aprender:** el feedback del usuario modifica futuras notas.

## Decisiones de diseño

- **SQLite** de la biblioteca estándar: sin servidor y suficiente para el volumen esperado.
- **Polling de Telegram** en lugar de webhooks: no necesita URL pública.
- **Concurrencia** con `asyncio` y límite de tres fuentes simultáneas para respetar las APIs.
- **Privacidad:** el CV no se guarda; solo el perfil extraído. `/reset` borra los datos del usuario.
- **Reglas, no IA de pago:** todo el análisis es local y gratuito.