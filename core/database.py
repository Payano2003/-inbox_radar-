import sqlite3
from datetime import datetime
from pathlib import Path
from config.settings import DB_PATH


class DatabaseManager:
    """Gestor SQLite del historial de análisis de correos."""

    def __init__(self, db_path=DB_PATH):
        self.db_path = str(db_path)
        self._init_db()

    def _get_connection(self):
        return sqlite3.connect(self.db_path)

    def _init_db(self):
        with self._get_connection() as conn:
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
            conn.commit()

    def email_ya_analizado(self, email, plataforma):
        """
        Devuelve True si el email ya tiene estado 'Confirmado' o 'Disponible'
        para la plataforma indicada (evita re-analizar).
        """
        with self._get_connection() as conn:
            cursor = conn.execute(
                "SELECT estado FROM historial WHERE email = ? AND plataforma = ?",
                (email, plataforma)
            )
            row = cursor.fetchone()
            if row and row[0] in ("Confirmado", "Disponible"):
                return True
        return False

    def guardar_resultado(self, email, plataforma, estado, detalle=""):
        """
        Guarda o actualiza un resultado. Retorna False si el email ya estaba
        Confirmado o Disponible para esa plataforma (no se re-analiza).
        """
        if self.email_ya_analizado(email, plataforma):
            return False

        fecha = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._get_connection() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO historial (email, plataforma, estado, detalle, fecha_analisis)
                VALUES (?, ?, ?, ?, ?)
            """, (email, plataforma, estado, detalle, fecha))
            conn.commit()
        return True

    def obtener_historial(self):
        with self._get_connection() as conn:
            cursor = conn.execute("""
                SELECT email, plataforma, estado, detalle, fecha_analisis
                FROM historial
                ORDER BY fecha_analisis DESC
            """)
            return cursor.fetchall()

    def cerrar(self):
        pass  # Las conexiones se gestionan por contexto