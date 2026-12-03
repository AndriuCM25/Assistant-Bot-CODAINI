
import sqlite3
from pathlib import Path
from datetime import date

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "codaini.db"

SERVICIOS = [
    ("SEO_EMPRESARIAL", "Optimización SEO empresarial", "software", 1200, 2500, "proyecto", "3 a 5 semanas"),
    ("DASHBOARD_BI", "Dashboard empresarial interactivo", "software", 2500, 5000, "proyecto", "4 a 8 semanas"),
    ("APP_WEB", "Aplicación web empresarial", "software", 4000, 8000, "proyecto", "2 a 3 meses"),
    ("VIDEOJUEGO_3D", "Desarrollo de videojuego 3D", "videojuegos", 12000, 25000, "proyecto", "4 a 6 meses"),
    ("MANTENIMIENTO", "Mantenimiento de aplicaciones", "soporte", 500, 1200, "mes", "Servicio mensual"),
    ("CLOUD_AZURE", "Configuración de infraestructura cloud", "hosting", 1000, 3000, "proyecto", "2 a 4 semanas"),
    ("PYTHON_DATA", "Análisis de datos con Python", "capacitacion", 800, 1500, "curso", "A coordinar"),
]

CURSOS = [
    ("PYTHON_BASICO", "Python desde cero", 30, "1 mes", 350),
    ("SQL_AVANZADO", "SQL y bases de datos avanzadas", 40, "2 meses", 450),
    ("REACT_WEB", "Desarrollo web con React", 40, "2 meses", 500),
    ("AZURE_CLOUD", "Introducción a Microsoft Azure", 24, "1 mes", 400),
    ("IA_APLICADA", "Inteligencia artificial aplicada", 36, "2 meses", 550),
]

def main():
    con = sqlite3.connect(DB_PATH)

    try:
        con.execute("PRAGMA foreign_keys = ON")

        for servicio in SERVICIOS:
            con.execute("""
                INSERT OR IGNORE INTO servicios
                (codigo, nombre, categoria, precio_min, precio_max,
                 unidad, plazo, vigente, actualizado_en)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
            """, (*servicio, date.today().isoformat()))

        for curso in CURSOS:
            con.execute("""
                INSERT OR IGNORE INTO cursos
                (codigo, nombre, horas, duracion,
                 precio_participante, vigente)
                VALUES (?, ?, ?, ?, ?, 1)
            """, curso)

        con.commit()

        for tabla in ["servicios", "cursos", "convocatorias"]:
            cantidad = con.execute(
                f"SELECT COUNT(*) FROM {tabla}"
            ).fetchone()[0]
            print(f"{tabla}: {cantidad} registros")

        print("Ampliación de datos completada.")

    finally:
        con.close()


if __name__ == "__main__":
    main()
