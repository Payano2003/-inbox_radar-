import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

from config.settings import DB_PATH

# Estados definitivos: no se vuelven a analizar ni se sobrescriben.
ESTADOS_FINALES = ("Confirmado", "Disponible")
FORMATO_FECHA = "%Y-%m-%d %H:%M:%S"


class DatabaseManager:
    """Gestor SQLite del historial de análisis de correos."""

    def __init__(self, db_path=DB_PATH):
        self.db_path = str(db_path)
        self._init_db()

    def _conectar(self):
        # closing(): "with sqlite3.connect()" solo hace commit, no cierra
        return closing(sqlite3.connect(self.db_path))

    def _init_db(self):
        with self._conectar() as conn, conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS historial (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL,
                    plataforma TEXT NOT NULL,
                    estado TEXT NOT NULL,
                    detalle TEXT,
                    fecha_analisis TEXT NOT NULL,
                    UNIQUE(email, plataforma)
                )
            """)

    def email_ya_analizado(self, email, plataforma, revalidar_dias=None):
        """
        True si el email ya tiene un estado final para esa plataforma.
        Con revalidar_dias, el estado final caduca pasado ese número de días.
        """
        with self._conectar() as conn:
            row = conn.execute(
                "SELECT estado, fecha_analisis FROM historial WHERE email = ? AND plataforma = ?",
                (email, plataforma)
            ).fetchone()
        if not row or row[0] not in ESTADOS_FINALES:
            return False
        if revalidar_dias is None:
            return True
        try:
            fecha = datetime.strptime(row[1], FORMATO_FECHA)
        except (TypeError, ValueError):
            return False
        return datetime.now() - fecha < timedelta(days=revalidar_dias)

    def guardar_resultado(self, email, plataforma, estado, detalle="", revalidable=False):
        """
        Guarda o actualiza un resultado. Devuelve True si se escribió algo.

        Un estado final existente no se sobrescribe, salvo que la plataforma sea
        revalidable y el nuevo estado también sea final (un error temporal
        nunca borra un resultado bueno).
        """
        fecha = datetime.now().strftime(FORMATO_FECHA)
        finales = ",".join("?" * len(ESTADOS_FINALES))
        with self._conectar() as conn, conn:
            cur = conn.execute(f"""
                INSERT INTO historial (email, plataforma, estado, detalle, fecha_analisis)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(email, plataforma) DO UPDATE SET
                    estado = excluded.estado,
                    detalle = excluded.detalle,
                    fecha_analisis = excluded.fecha_analisis
                WHERE historial.estado NOT IN ({finales})
                   OR (? AND excluded.estado IN ({finales}))
            """, (email, plataforma, estado, detalle, fecha,
                  *ESTADOS_FINALES, int(revalidable), *ESTADOS_FINALES))
            return cur.rowcount > 0

    def obtener_resultados(self, emails, plataformas):
        """
        Último resultado guardado de cada (email, plataforma) para los correos y
        plataformas indicados, en el orden de entrada. Incluye los analizados en
        ejecuciones anteriores.
        """
        emails, plataformas = list(emails), list(plataformas)
        if not emails or not plataformas:
            return []
        with self._conectar() as conn:
            conn.execute("CREATE TEMP TABLE c_emails (orden INTEGER, email TEXT)")
            conn.execute("CREATE TEMP TABLE c_plats (orden INTEGER, plataforma TEXT)")
            conn.executemany("INSERT INTO c_emails VALUES (?, ?)", enumerate(emails))
            conn.executemany("INSERT INTO c_plats VALUES (?, ?)", enumerate(plataformas))
            return conn.execute("""
                SELECT h.email, h.plataforma, h.estado, h.detalle, h.fecha_analisis
                FROM historial h
                JOIN c_emails e ON e.email = h.email
                JOIN c_plats p ON p.plataforma = h.plataforma
                ORDER BY e.orden, p.orden
            """).fetchall()

    def obtener_historial(self):
        with self._conectar() as conn:
            return conn.execute("""
                SELECT email, plataforma, estado, detalle, fecha_analisis
                FROM historial
                ORDER BY fecha_analisis DESC
            """).fetchall()
