"""Crea (o recrea) la base de datos SQLite de CODAINI con datos de prueba ficticios.

Uso:
    python scripts/init_db.py

Tablas:
    servicios       tarifas referenciales de servicios y planes
    cursos          catálogo de capacitaciones abiertas
    convocatorias   próximas fechas de inicio y cupos de cada curso
"""
import os
import sqlite3
from pathlib import Path

DB_PATH = Path(os.getenv("CODAINI_DB_PATH") or Path(__file__).resolve().parent.parent / "data" / "codaini.db")

SCHEMA = """
CREATE TABLE servicios (
    id             INTEGER PRIMARY KEY,
    codigo         TEXT NOT NULL UNIQUE,
    nombre         TEXT NOT NULL,
    categoria      TEXT NOT NULL CHECK (categoria IN ('software','videojuegos','soporte','hosting','capacitacion')),
    precio_min     REAL NOT NULL CHECK (precio_min >= 0),
    precio_max     REAL NOT NULL CHECK (precio_max >= precio_min),
    unidad         TEXT NOT NULL,
    plazo          TEXT NOT NULL,
    vigente        INTEGER NOT NULL DEFAULT 1 CHECK (vigente IN (0,1)),
    actualizado_en TEXT NOT NULL
);

CREATE TABLE cursos (
    id                  INTEGER PRIMARY KEY,
    codigo              TEXT NOT NULL UNIQUE,
    nombre              TEXT NOT NULL,
    horas               INTEGER NOT NULL CHECK (horas > 0),
    duracion            TEXT NOT NULL,
    precio_participante REAL NOT NULL CHECK (precio_participante >= 0),
    vigente             INTEGER NOT NULL DEFAULT 1 CHECK (vigente IN (0,1))
);

CREATE TABLE convocatorias (
    id               INTEGER PRIMARY KEY,
    curso_id         INTEGER NOT NULL REFERENCES cursos(id),
    fecha_inicio     TEXT NOT NULL,
    modalidad        TEXT NOT NULL CHECK (modalidad IN ('presencial','virtual')),
    cupos_totales    INTEGER NOT NULL CHECK (cupos_totales > 0),
    cupos_disponibles INTEGER NOT NULL CHECK (cupos_disponibles >= 0 AND cupos_disponibles <= cupos_totales),
    estado           TEXT NOT NULL CHECK (estado IN ('abierta','llena','cerrada'))
);

CREATE INDEX idx_convocatorias_curso ON convocatorias(curso_id);
"""

HOY = "2026-12-01"

# (codigo, nombre, categoria, precio_min, precio_max, unidad, plazo)
SERVICIOS = [
    ("LANDING_BASICA", "Landing page básica", "software", 800, 1200, "proyecto", "1 a 2 semanas"),
    ("WEB_CORPORATIVA", "Web corporativa (hasta 5 secciones)", "software", 1500, 2500, "proyecto", "2 a 4 semanas"),
    ("SISTEMA_WEB", "Sistema web a medida (módulo único)", "software", 3500, 6000, "proyecto", "1 a 2 meses"),
    ("APP_MOVIL", "App móvil básica", "software", 5000, 8000, "proyecto", "2 a 3 meses"),
    ("JUEGO_2D", "Videojuego 2D casual", "videojuegos", 4000, 7000, "proyecto", "1.5 a 2.5 meses"),
    ("PROTOTIPO_JUGABLE", "Prototipo jugable (demo)", "videojuegos", 2500, 2500, "proyecto", "3 a 4 semanas"),
    ("SOPORTE_BASICO", "Soporte básico (10 horas)", "soporte", 800, 800, "mes", "Bolsa de horas"),
    ("SOPORTE_AVANZADO", "Soporte avanzado (20 horas + SLA)", "soporte", 1500, 1500, "mes", "Con SLA"),
    ("HOSTING_DOMINIO", "Hosting y dominio", "hosting", 350, 350, "año", "Paquete anual"),
    ("INHOUSE_15", "Capacitación in-house (hasta 15 personas)", "capacitacion", 2500, 2500, "curso", "A coordinar"),
    ("INHOUSE_30", "Capacitación in-house (hasta 30 personas)", "capacitacion", 4000, 4000, "curso", "A coordinar"),
]

# (codigo, nombre, horas, duracion, precio_participante)
CURSOS = [
    ("OFIMATICA", "Ofimática básica", 20, "1 mes", 250),
    ("PHP_MYSQL", "Programación web PHP/MySQL", 40, "2 meses", 450),
    ("INTRO_IA", "Introducción a la IA", 12, "3 semanas", 350),
    ("VIDEOJUEGOS_2D", "Videojuegos 2D", 30, "1.5 meses", 400),
    ("UIUX", "Diseño UI/UX", 24, "1 mes", 300),
]

# (codigo_curso, fecha_inicio, modalidad, cupos_totales, cupos_disponibles, estado)
CONVOCATORIAS = [
    ("OFIMATICA", "2027-01-11", "presencial", 20, 8, "abierta"),
    ("OFIMATICA", "2027-02-08", "virtual", 25, 25, "abierta"),
    ("PHP_MYSQL", "2027-01-18", "presencial", 15, 0, "llena"),
    ("PHP_MYSQL", "2027-03-01", "virtual", 20, 14, "abierta"),
    ("INTRO_IA", "2027-01-25", "virtual", 30, 12, "abierta"),
    ("INTRO_IA", "2027-02-22", "presencial", 18, 18, "abierta"),
    ("VIDEOJUEGOS_2D", "2027-02-01", "presencial", 12, 5, "abierta"),
    ("VIDEOJUEGOS_2D", "2027-03-15", "virtual", 20, 20, "abierta"),
    ("UIUX", "2027-01-20", "virtual", 25, 3, "abierta"),
    ("UIUX", "2027-03-08", "presencial", 15, 15, "abierta"),
]


def main():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()
    con = sqlite3.connect(DB_PATH)
    try:
        con.executescript(SCHEMA)
        con.executemany(
            "INSERT INTO servicios (codigo, nombre, categoria, precio_min, precio_max, unidad, plazo, actualizado_en) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(*s, HOY) for s in SERVICIOS],
        )
        con.executemany(
            "INSERT INTO cursos (codigo, nombre, horas, duracion, precio_participante) VALUES (?, ?, ?, ?, ?)",
            CURSOS,
        )
        ids = dict(con.execute("SELECT codigo, id FROM cursos"))
        con.executemany(
            "INSERT INTO convocatorias (curso_id, fecha_inicio, modalidad, cupos_totales, cupos_disponibles, estado) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [(ids[c], *rest) for c, *rest in CONVOCATORIAS],
        )
        con.commit()
        total = sum(con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("servicios", "cursos", "convocatorias"))
        print(f"Base creada en {DB_PATH} con {total} registros.")
    finally:
        con.close()


if __name__ == "__main__":
    main()
