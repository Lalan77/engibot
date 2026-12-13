# Diagramas UML de EngiBot

## Clases principales

```mermaid
classDiagram
    class JobOffer {
        +source_id
        +title
        +company
        +location
        +job_type
        +work_mode
        +description
        +unique_id
    }
    class ProfessionalProfile {
        +focus_areas
        +technologies
        +seeking
        +education
        +experience
        +strict_location
    }
    class ScoreResult {
        +score
        +reasons
        +excluded
        +gated
        +confidence
        +explanation()
    }
    class Database {
        +save_offer()
        +set_feedback()
        +get_profile()
        +save_profile()
        +reset_user()
    }
    class JobSource {
        <<abstract>>
        +search()
        +download()
    }
    class GreenhouseSource
    class LeverSource
    JobSource <|-- GreenhouseSource
    JobSource <|-- LeverSource
    JobSource ..> JobOffer : produce
    ProfessionalProfile ..> ScoreResult : condiciona
    JobOffer ..> ScoreResult : se puntúa
    Database o-- JobOffer
    Database o-- ProfessionalProfile
```

## Secuencia: ciclo de búsqueda

```mermaid
sequenceDiagram
    participant J as JobQueue (6 h) / /buscar
    participant S as search.py
    participant F as Fuentes
    participant SC as scoring.py
    participant D as Database
    participant T as Telegram
    J->>S: run_search()
    S->>F: collect_offers() (concurrente)
    F-->>S: ofertas (fallos aislados)
    S->>S: deduplicar
    S->>D: guardar ofertas
    loop cada usuario
        S->>D: perfil y feedback
        S->>SC: score_offer()
        SC-->>S: nota y motivos
        S->>D: pendientes por encima del mínimo
        S->>T: enviar lote con botones
    end
    T-->>D: feedback (guardar o descartar)
```

## Secuencia: alta del usuario con CV

```mermaid
sequenceDiagram
    actor U as Usuario
    participant B as bot.py
    participant CV as cv.py / profile.py
    participant Q as questionnaire.py
    participant D as Database
    U->>B: envía PDF o DOCX
    B->>CV: extract_text() y extract_profile()
    CV-->>B: perfil (el archivo no se guarda)
    B->>Q: cuestionario de confirmación
    U->>Q: pulsa botones
    Q->>D: guardar perfil confirmado
    B-->>U: resumen del perfil
```