# Análisis PEAS de EngiBot

EngiBot es un **agente de software (softbot)** que opera en un entorno digital: busca, analiza, puntúa y recomienda ofertas de prácticas y empleo de ingeniería.

| Elemento | Descripción |
|---|---|
| **Performance (medida de rendimiento)** | Relevancia de las ofertas recomendadas (las que el usuario guarda o solicita frente a las que descarta), ausencia de duplicados, fiabilidad del ciclo (que una fuente caída no detenga la búsqueda), explicabilidad de cada nota y respeto de las normas de las fuentes (límites de peticiones, `User-Agent` identificado). |
| **Environment (entorno)** | Parcialmente observable (las fuentes solo exponen lo que publican), dinámico (las ofertas aparecen y desaparecen), estocástico (las fuentes fallan o cambian de formato), multiagente débil (varios usuarios con perfiles propios) y discreto en sus acciones. Incluye las APIs públicas de Greenhouse y Lever, Telegram y la base de datos local. |
| **Actuators (actuadores)** | Mensajes y botones de Telegram, archivos CSV exportados, escritura en SQLite (ofertas, feedback, perfil, notificaciones) y trazas en el log. |
| **Sensors (sensores)** | Peticiones HTTP a las fuentes de ofertas, mensajes y pulsaciones de botón del usuario, CVs en PDF o DOCX, preferencias del `.env` y de `resource/*.json`. |

## Tipo de agente

Arquitectura **híbrida con rasgos BDI**:

- **Creencias:** el perfil extraído del CV, las preferencias y el estado guardado en la base de datos.
- **Deseos:** el modo de búsqueda (prácticas, trabajo o ambos), las áreas y la nota mínima.
- **Intenciones:** el lote concreto de ofertas pendientes que se notifica en cada ciclo.
- **Capa reactiva:** los manejadores de comandos y botones, que responden de inmediato.
- **Capa deliberativa:** el scoring explicable y el aprendizaje a partir del feedback, que deciden qué merece la pena.

No es un agente de aprendizaje por refuerzo ni usa modelos de lenguaje. El "aprendizaje" es un ajuste acotado y explicable de la nota según lo que el usuario guarda o descarta.

## Limitaciones declaradas

- La cobertura en España depende de las empresas configuradas en Greenhouse y Lever. No se pudo integrar InfoJobs (registro de apps cerrado) ni Adzuna (sin endpoint para España).
- Los pesos del scoring son decisiones de diseño, no están validados estadísticamente.
- El análisis del CV se basa en reglas y en un catálogo, no en comprensión semántica.