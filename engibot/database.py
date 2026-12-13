import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from engibot.models import SEARCH_MODES, JobOffer, JobType, WorkMode


# ==================================================
# ESTADOS DE FEEDBACK
# ==================================================

FEEDBACK_STATES = ("saved", "discarded", "applied")


# ==================================================
# ESQUEMA
# ==================================================

SCHEMA = """
CREATE TABLE IF NOT EXISTS offers (
    unique_id     TEXT PRIMARY KEY,
    source        TEXT NOT NULL,
    source_id     TEXT NOT NULL,
    title         TEXT NOT NULL,
    company       TEXT NOT NULL DEFAULT '',
    url           TEXT NOT NULL,
    location      TEXT NOT NULL DEFAULT '',
    description   TEXT NOT NULL DEFAULT '',
    job_type      TEXT NOT NULL DEFAULT 'unknown',
    work_mode     TEXT NOT NULL DEFAULT 'unknown',
    salary_min    REAL,
    salary_max    REAL,
    currency      TEXT,
    salary_period TEXT,
    published_at  TEXT,
    discovered_at TEXT NOT NULL,
    technologies  TEXT NOT NULL DEFAULT '[]',
    score         REAL,
    notified      INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_offers_score
    ON offers (score);

CREATE TABLE IF NOT EXISTS feedback (
    user_id    INTEGER NOT NULL,
    offer_id   TEXT NOT NULL,
    state      TEXT NOT NULL
               CHECK (state IN ('saved', 'discarded', 'applied')),
    updated_at TEXT NOT NULL,
    reason     TEXT,
    PRIMARY KEY (user_id, offer_id),
    FOREIGN KEY (offer_id) REFERENCES offers (unique_id)
        ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS notifications (
    user_id  INTEGER NOT NULL,
    offer_id TEXT NOT NULL,
    sent_at  TEXT NOT NULL,
    PRIMARY KEY (user_id, offer_id),
    FOREIGN KEY (offer_id) REFERENCES offers (unique_id)
        ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS profiles (
    user_id    INTEGER PRIMARY KEY,
    data       TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_settings (
    user_id     INTEGER PRIMARY KEY,
    search_mode TEXT NOT NULL
                CHECK (search_mode IN ('internships', 'jobs', 'both'))
);

CREATE TABLE IF NOT EXISTS search_runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source      TEXT NOT NULL,
    query       TEXT NOT NULL,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    found       INTEGER NOT NULL DEFAULT 0,
    new         INTEGER NOT NULL DEFAULT 0,
    error       TEXT
);
"""
# Tablas con datos propios de cada usuario (se vacían en /reset).
USER_TABLES = ("feedback", "notifications", "user_settings", "profiles")

def _now() -> str:
    """Devuelve la fecha actual en ISO 8601 (UTC)."""

    return datetime.now(timezone.utc).isoformat()


def _dt_to_text(value: datetime | None) -> str | None:
    """Convierte una fecha a texto ISO."""

    return value.isoformat() if value else None


def _text_to_dt(value: str | None) -> datetime | None:
    """Convierte texto ISO a fecha."""

    return datetime.fromisoformat(value) if value else None


# ==================================================
# BASE DE DATOS
# ==================================================

class Database:
    """Acceso a la base de datos SQLite de EngiBot."""

    def __init__(self, path: Path | str):
        """Abre (o crea) la base de datos.

        Usa ':memory:' para tests.
        """

        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)

        self._conn = sqlite3.connect(str(path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")

        self._conn.executescript(SCHEMA)
        self._migrate()
        self._conn.commit()


    def _migrate(self):
        """Actualiza bases de datos creadas con versiones anteriores."""

        columns = {
            row["name"]
            for row in self._conn.execute("PRAGMA table_info(feedback)")
        }

        if "reason" not in columns:
            self._conn.execute("ALTER TABLE feedback ADD COLUMN reason TEXT")


    def close(self):
        """Cierra la conexión."""

        self._conn.close()


    def __enter__(self):
        return self


    def __exit__(self, exc_type, exc, tb):
        self.close()


    # ----------------------------------------------
    # OFERTAS
    # ----------------------------------------------

    def save_offer(self, offer: JobOffer) -> bool:
        """Guarda una oferta. Devuelve True si es nueva."""

        cursor = self._conn.execute(
            """
            INSERT OR IGNORE INTO offers (
                unique_id, source, source_id, title, company, url,
                location, description, job_type, work_mode,
                salary_min, salary_max, currency, salary_period,
                published_at, discovered_at, technologies, score
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                offer.unique_id, offer.source, offer.source_id,
                offer.title, offer.company, offer.url,
                offer.location, offer.description,
                offer.job_type.value, offer.work_mode.value,
                offer.salary_min, offer.salary_max,
                offer.currency, offer.salary_period,
                _dt_to_text(offer.published_at),
                _dt_to_text(offer.discovered_at),
                json.dumps(offer.technologies),
                offer.score,
            ),
        )
        self._conn.commit()

        return cursor.rowcount == 1


    def save_offers(self, offers: list[JobOffer]) -> list[JobOffer]:
        """Guarda varias ofertas y devuelve solo las nuevas."""

        return [offer for offer in offers if self.save_offer(offer)]


    def get_offer(self, unique_id: str) -> JobOffer | None:
        """Obtiene una oferta por su identificador."""

        row = self._conn.execute(
            "SELECT * FROM offers WHERE unique_id = ?",
            (unique_id,),
        ).fetchone()

        return self._row_to_offer(row) if row else None


    def find_offer_id(self, prefix: str) -> str | None:
        """Devuelve el unique_id que empieza por el prefijo, si es único."""

        rows = self._conn.execute(
            "SELECT unique_id FROM offers WHERE unique_id LIKE ? LIMIT 2",
            (prefix + "%",),
        ).fetchall()

        return rows[0]["unique_id"] if len(rows) == 1 else None


    def list_offers(
        self,
        min_score: float | None = None,
        only_unnotified: bool = False,
        user_id: int | None = None,
        limit: int = 20,
    ) -> list[JobOffer]:
        """Lista ofertas ordenadas por puntuación descendente.

        Si se indica user_id, excluye las descartadas por ese usuario.
        """

        conditions = []
        params: list = []

        if min_score is not None:
            conditions.append("o.score >= ?")
            params.append(min_score)

        if only_unnotified:
            conditions.append("o.notified = 0")

        if user_id is not None:
            conditions.append(
                "NOT EXISTS (SELECT 1 FROM feedback f "
                "WHERE f.offer_id = o.unique_id "
                "AND f.user_id = ? AND f.state = 'discarded')"
            )
            params.append(user_id)

        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

        rows = self._conn.execute(
            f"SELECT o.* FROM offers o {where} "
            "ORDER BY o.score IS NULL, o.score DESC, o.discovered_at DESC "
            "LIMIT ?",
            (*params, limit),
        ).fetchall()

        return [self._row_to_offer(row) for row in rows]


    def update_score(self, unique_id: str, score: float):
        """Actualiza la puntuación de una oferta."""

        if not 0 <= score <= 100:
            raise ValueError(
                "La puntuación debe estar entre 0 y 100."
            )

        self._conn.execute(
            "UPDATE offers SET score = ? WHERE unique_id = ?",
            (score, unique_id),
        )
        self._conn.commit()


    def mark_notified(self, unique_id: str):
        """Marca una oferta como notificada."""

        self._conn.execute(
            "UPDATE offers SET notified = 1 WHERE unique_id = ?",
            (unique_id,),
        )
        self._conn.commit()


    def count_offers(self) -> int:
        """Devuelve el número total de ofertas."""

        return self._conn.execute(
            "SELECT COUNT(*) FROM offers"
        ).fetchone()[0]


    def list_unseen(
        self, user_id: int, min_score: float | None = None
    ) -> list[JobOffer]:
        """Ofertas no enviadas a este usuario y sin feedback suyo.

        Si se indica min_score, filtra por la puntuación almacenada.
        """

        score_filter = "o.score >= ? AND " if min_score is not None else ""
        params = ([min_score] if min_score is not None else []) + [
            user_id, user_id,
        ]

        rows = self._conn.execute(
            "SELECT o.* FROM offers o WHERE " + score_filter +
            "NOT EXISTS (SELECT 1 FROM notifications n "
            "WHERE n.offer_id = o.unique_id AND n.user_id = ?) "
            "AND NOT EXISTS (SELECT 1 FROM feedback f "
            "WHERE f.offer_id = o.unique_id AND f.user_id = ?) "
            "ORDER BY o.score DESC, o.discovered_at DESC",
            params,
        ).fetchall()

        return [self._row_to_offer(row) for row in rows]


    def mark_sent(self, user_id: int, offer_id: str):
        """Registra que una oferta se ha enviado a un usuario."""

        self._conn.execute(
            "INSERT OR IGNORE INTO notifications "
            "(user_id, offer_id, sent_at) VALUES (?, ?, ?)",
            (user_id, offer_id, _now()),
        )
        self._conn.commit()


    # ----------------------------------------------
    # FEEDBACK
    # ----------------------------------------------

    def set_feedback(
        self,
        user_id: int,
        offer_id: str,
        state: str,
        reason: str | None = None,
    ):
        """Registra o actualiza el estado de una oferta para un usuario."""

        if state not in FEEDBACK_STATES:
            raise ValueError(
                f"Estado no válido: {state}. "
                f"Válidos: {', '.join(FEEDBACK_STATES)}."
            )

        self._conn.execute(
            """
            INSERT INTO feedback (user_id, offer_id, state, updated_at, reason)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (user_id, offer_id)
            DO UPDATE SET state = excluded.state,
                          updated_at = excluded.updated_at,
                          reason = excluded.reason
            """,
            (user_id, offer_id, state, _now(), reason),
        )
        self._conn.commit()


    def set_feedback_reason(self, user_id: int, offer_id: str, reason: str):
        """Guarda el motivo de un feedback ya registrado."""

        self._conn.execute(
            "UPDATE feedback SET reason = ? "
            "WHERE user_id = ? AND offer_id = ?",
            (reason, user_id, offer_id),
        )
        self._conn.commit()


    def list_feedback(
        self, user_id: int
    ) -> list[tuple[JobOffer, str, str | None]]:
        """Todo el feedback de un usuario: (oferta, estado, motivo)."""

        rows = self._conn.execute(
            "SELECT o.*, f.state AS fb_state, f.reason AS fb_reason "
            "FROM offers o JOIN feedback f ON f.offer_id = o.unique_id "
            "WHERE f.user_id = ? ORDER BY f.updated_at",
            (user_id,),
        ).fetchall()

        return [
            (self._row_to_offer(row), row["fb_state"], row["fb_reason"])
            for row in rows
        ]

    def export_rows(self, user_id: int) -> list[dict]:
        """Ofertas con feedback del usuario, listas para mostrar o exportar."""

        rows = self._conn.execute(
            """
            SELECT o.title, o.company, o.location, o.job_type, o.work_mode,
                   o.source, o.url, o.score, o.published_at,
                   o.discovered_at, f.state, f.reason,
                   f.updated_at AS feedback_at, n.sent_at
            FROM offers o
            JOIN feedback f ON f.offer_id = o.unique_id
            LEFT JOIN notifications n
                   ON n.offer_id = o.unique_id AND n.user_id = f.user_id
            WHERE f.user_id = ?
            ORDER BY f.updated_at DESC
            """,
            (user_id,),
        ).fetchall()

        return [dict(row) for row in rows]


    def user_stats(self, user_id: int) -> dict:
        """Estadísticas de un usuario: feedback, motivos y notas medias."""

        def one(query: str) -> int:
            return self._conn.execute(query, (user_id,)).fetchone()[0]

        states = {
            row["state"]: row["n"]
            for row in self._conn.execute(
                "SELECT state, COUNT(*) AS n FROM feedback "
                "WHERE user_id = ? GROUP BY state", (user_id,)
            )
        }
        reasons = {
            row["reason"] or "none": row["n"]
            for row in self._conn.execute(
                "SELECT reason, COUNT(*) AS n FROM feedback "
                "WHERE user_id = ? AND state = 'discarded' "
                "GROUP BY reason", (user_id,)
            )
        }
        average = {
            row["state"]: row["avg"]
            for row in self._conn.execute(
                "SELECT f.state, AVG(o.score) AS avg FROM feedback f "
                "JOIN offers o ON o.unique_id = f.offer_id "
                "WHERE f.user_id = ? AND o.score IS NOT NULL "
                "GROUP BY f.state", (user_id,)
            )
        }

        return {
            "notified": one(
                "SELECT COUNT(*) FROM notifications WHERE user_id = ?"
            ),
            "states": states,
            "reasons": reasons,
            "average_score": average,
        }



    def get_feedback(self, user_id: int, offer_id: str) -> str | None:
        """Devuelve el estado de una oferta para un usuario."""

        row = self._conn.execute(
            "SELECT state FROM feedback "
            "WHERE user_id = ? AND offer_id = ?",
            (user_id, offer_id),
        ).fetchone()

        return row["state"] if row else None


    def list_by_state(
        self, user_id: int, state: str, limit: int = 20
    ) -> list[JobOffer]:
        """Lista las ofertas de un usuario en un estado dado."""

        rows = self._conn.execute(
            "SELECT o.* FROM offers o "
            "JOIN feedback f ON f.offer_id = o.unique_id "
            "WHERE f.user_id = ? AND f.state = ? "
            "ORDER BY f.updated_at DESC LIMIT ?",
            (user_id, state, limit),
        ).fetchall()

        return [self._row_to_offer(row) for row in rows]


    def get_search_mode(self, user_id: int, default: str = "both") -> str:
        """Devuelve el modo de búsqueda de un usuario."""

        row = self._conn.execute(
            "SELECT search_mode FROM user_settings WHERE user_id = ?",
            (user_id,),
        ).fetchone()

        return row["search_mode"] if row else default


    def set_search_mode(self, user_id: int, mode: str):
        """Guarda el modo de búsqueda de un usuario."""

        if mode not in SEARCH_MODES:
            raise ValueError(f"Modo de búsqueda no válido: {mode}")

        self._conn.execute(
            """
            INSERT INTO user_settings (user_id, search_mode)
            VALUES (?, ?)
            ON CONFLICT (user_id) DO UPDATE
            SET search_mode = excluded.search_mode
            """,
            (user_id, mode),
        )
        self._conn.commit()


    # ----------------------------------------------
    # REGISTRO DE BÚSQUEDAS
    # ----------------------------------------------

    def save_profile(self, user_id: int, data: dict):
        """Guarda (o sustituye) el perfil profesional de un usuario."""

        self._conn.execute(
            """
            INSERT INTO profiles (user_id, data, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT (user_id) DO UPDATE
            SET data = excluded.data, updated_at = excluded.updated_at
            """,
            (user_id, json.dumps(data, ensure_ascii=False), _now()),
        )
        self._conn.commit()


    def get_profile(self, user_id: int) -> dict | None:
        """Devuelve el perfil guardado de un usuario, si existe."""

        row = self._conn.execute(
            "SELECT data FROM profiles WHERE user_id = ?", (user_id,)
        ).fetchone()

        return json.loads(row["data"]) if row else None


    def reset_user(self, user_id: int) -> dict[str, int]:
        """Borra los datos de un usuario (feedback, envíos y ajustes)."""

        deleted = {}

        for table in USER_TABLES:
            cursor = self._conn.execute(
                f"DELETE FROM {table} WHERE user_id = ?", (user_id,)
            )
            deleted[table] = cursor.rowcount

        self._conn.commit()

        return deleted


    def reset_all(self) -> dict[str, int]:
        """Vacía por completo la base de datos (todas las tablas)."""

        deleted = {}

        for table in (*USER_TABLES, "offers", "search_runs"):
            cursor = self._conn.execute(f"DELETE FROM {table}")
            deleted[table] = cursor.rowcount

        self._conn.commit()
        self._conn.execute("VACUUM")

        return deleted

    def start_run(self, source: str, query: str) -> int:
        """Registra el inicio de una búsqueda y devuelve su id."""

        cursor = self._conn.execute(
            "INSERT INTO search_runs (source, query, started_at) "
            "VALUES (?, ?, ?)",
            (source, query, _now()),
        )
        self._conn.commit()

        return cursor.lastrowid


    def finish_run(
        self,
        run_id: int,
        found: int,
        new: int,
        error: str | None = None,
    ):
        """Registra el final de una búsqueda."""

        self._conn.execute(
            "UPDATE search_runs "
            "SET finished_at = ?, found = ?, new = ?, error = ? "
            "WHERE id = ?",
            (_now(), found, new, error, run_id),
        )
        self._conn.commit()


    def recent_runs(self, source: str, limit: int) -> list[dict]:
        """Últimas búsquedas de una fuente (más reciente primero)."""

        rows = self._conn.execute(
            "SELECT started_at, error FROM search_runs "
            "WHERE source = ? ORDER BY id DESC LIMIT ?",
            (source, limit),
        ).fetchall()

        return [dict(row) for row in rows]


    def stats(self) -> dict:
        """Devuelve estadísticas globales sencillas."""

        offers_by_source = {
            row["source"]: row["n"]
            for row in self._conn.execute(
                "SELECT source, COUNT(*) AS n FROM offers GROUP BY source"
            )
        }

        runs = self._conn.execute(
            "SELECT COUNT(*) AS runs, "
            "COALESCE(SUM(found), 0) AS found, "
            "COALESCE(SUM(new), 0) AS new, "
            "COALESCE(SUM(error IS NOT NULL), 0) AS errors "
            "FROM search_runs"
        ).fetchone()

        return {
            "offers": self.count_offers(),
            "offers_by_source": offers_by_source,
            "runs": runs["runs"],
            "found": runs["found"],
            "new": runs["new"],
            "errors": runs["errors"],
        }


    # ----------------------------------------------
    # CONVERSIÓN
    # ----------------------------------------------

    @staticmethod
    def _row_to_offer(row: sqlite3.Row) -> JobOffer:
        """Reconstruye un JobOffer desde una fila."""

        return JobOffer(
            source=row["source"],
            source_id=row["source_id"],
            title=row["title"],
            company=row["company"],
            url=row["url"],
            location=row["location"],
            description=row["description"],
            job_type=JobType(row["job_type"]),
            work_mode=WorkMode(row["work_mode"]),
            salary_min=row["salary_min"],
            salary_max=row["salary_max"],
            currency=row["currency"],
            salary_period=row["salary_period"],
            published_at=_text_to_dt(row["published_at"]),
            discovered_at=_text_to_dt(row["discovered_at"]),
            technologies=json.loads(row["technologies"]),
            score=row["score"],
        )