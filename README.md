# EngiBot — Engineering Opportunity Bot

Robot software autónomo, controlado por Telegram, que **busca, puntúa, explica y recuerda** ofertas de empleo y prácticas en ingeniería, personalizadas a partir de tu currículum.

Proyecto de la asignatura **Robótica** — Grado en Ingeniería de Computadores, Universidad Politécnica de Madrid. Autor: Alejandro Lalana Sáez.

## ¿Qué hace?

1. Lee tu CV (PDF o Word) y construye un **perfil**: áreas, tecnologías, idiomas, nivel, objetivo (prácticas o empleo) y ciudad. Nada de IA de pago: reglas y un catálogo.
2. Consulta periódicamente las fuentes de empleo, **puntúa** cada oferta de 0 a 100 y te **explica** por qué.
3. Te envía por Telegram las mejores, con botones para guardar, descartar o marcar candidatura.
4. **Aprende** de tu feedback (con el motivo de cada descarte) y ajusta las notas.

## Arquitectura (ciclo percepción → decisión → acción)

```mermaid
flowchart LR
    subgraph Percepción
        S[Fuentes: Greenhouse, Lever] -->|JSON| C[Búsqueda concurrente\ncaché, reintentos, cortacircuitos]
        U[Usuario: CV y botones] --> T[Telegram]
    end
    subgraph Decisión
        C --> P[Puntuación explicable]
        PF[Perfil del CV y cuestionario] --> P
        L[Aprendizaje por feedback] --> P
        P --> Q[Cola de ofertas pendientes]
    end
    subgraph Acción
        Q -->|lotes de 10| N[Notificación con botones]
        N --> T
    end
    T --> DB[(SQLite)]
    DB --> L
    C --> DB
```

Módulos principales (`engibot/`): `bot.py` (Telegram), `search.py` (motor de búsqueda), `sources/` (conectores), `scoring.py` (puntuación), `profile.py` y `cv.py` (perfil), `questionnaire.py` (cuestionario), `learning.py` (aprendizaje), `database.py` (SQLite) y `export.py` (CSV). Datos configurables en `resource/`.

## Instalación

Requiere Python 3.12 o superior.

```bash
git clone <URL-del-repositorio>
cd engibot
python -m venv .venv
source .venv/bin/activate
pip install -e .
cp .env.example .env      # y rellena los valores
```

### Configuración (`.env`)

| Variable | Significado |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Token del bot, de [@BotFather](https://t.me/BotFather). **Secreto.** |
| `TELEGRAM_ALLOWED_USER_IDS` | IDs de Telegram autorizados, separados por comas. |
| `SEARCH_INTERVAL_HOURS` | Horas entre búsquedas automáticas (por defecto 6, contadas desde que arranca el bot). |
| `MINIMUM_SCORE` | Nota mínima para notificar (por defecto 70; con las fuentes actuales conviene 50). |

## Uso

```bash
engibot
```

Al arrancar **no busca**: la primera búsqueda automática es a las N horas; `/buscar` la lanza a mano.

| Comando | Qué hace |
|---|---|
| `/start`, `/help` | Bienvenida y ayuda |
| `/buscar` | Busca ahora |
| `/modo` | Prácticas, trabajo o ambos |
| `/perfil` | Ver el perfil de tu CV (envía el CV como documento para crearlo) |
| `/cuestionario` | Confirmar o ajustar tipo de oferta, áreas y ciudad (con ciudad obligatoria opcional) |
| `/ofertas` | Mejores ofertas pendientes |
| `/guardadas`, `/candidaturas` | Ofertas guardadas y candidaturas |
| `/estadisticas`, `/exportar` | Estadísticas personales y CSV |
| `/aprendizaje` | Qué ha aprendido el bot de tu feedback |
| `/estado` | Estado del robot y próxima búsqueda |
| `/reset` | Reinicia tu seguimiento o borra todo |

## Pruebas

```bash
pip install pytest
python -m pytest -q
```

## Probar el bot

**Opción 1: usar el bot ya en marcha (no hace falta ningún token).**
1. Pide al autor que añada tu ID de Telegram a `TELEGRAM_ALLOWED_USER_IDS` (lo ves escribiendo a `@userinfobot`).
2. Abre el bot en Telegram, escribe `/start` y envía tu CV en PDF o DOCX.
3. Confirma el perfil con `/cuestionario` y lanza `/buscar`.

**Opción 2: ejecutarlo en tu ordenador.**
1. Crea tu propio bot con `@BotFather` y copia su token.
2. Copia `.env.example` a `.env` y rellena `TELEGRAM_BOT_TOKEN` y `TELEGRAM_ALLOWED_USER_IDS`.
3. Instala con `pip install -e .` y arranca con `engibot`.

El token no se incluye en el repositorio. Si se comparte un token para la evaluación, debe ser el de un bot de pruebas que se revoque después con `/revoke` en `@BotFather`. No pueden ejecutarse dos instancias con el mismo token a la vez.

## Privacidad y seguridad

- Acceso restringido a los usuarios de `TELEGRAM_ALLOWED_USER_IDS`, solo en chat privado.
- El CV se analiza **en local**; no se guarda su texto, solo el perfil derivado.
- Los archivos se validan por contenido y tamaño (máx. 5 MB) y el texto del CV u ofertas nunca se interpreta como instrucciones.
- Token y credenciales solo en `.env` (ignorado por git). Los registros no incluyen URLs con el token.
- Peticiones con User-Agent propio, tiempos máximos, reintentos con espera y sin saltarse ningún control de acceso.
- `/reset` borra tus datos.

## Limitaciones conocidas

- **Fuentes:** solo tablones públicos de Greenhouse y Lever (empresas configuradas en `resource/companies.json`). Hay pocas ofertas en España y casi ninguna de hardware o embebidos; InfoJobs, Adzuna y Arbeitnow se estudiaron y no sirven (ver la memoria).
- Los **pesos de la puntuación son decisiones de diseño**, no están validados con datos reales.
- El análisis del CV es por reglas: un PDF escaneado (solo imagen) no se puede leer.
- Un solo proceso con *long polling*; no hay despliegue en servidor.

## Licencia

MIT License

Copyright (c) 2026 Alejandro Lalana Sáez

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.