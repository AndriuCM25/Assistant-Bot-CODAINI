"""Actualiza un registro de la base de datos (uso del administrador, NO del agente).

Sirve para la prueba «antes / después»: cambias un dato y compruebas que el agente
responde con el valor nuevo sin tocar sus instrucciones ni sus PDF.

Ejemplos:
    python scripts/actualizar_registro.py tarifa LANDING_BASICA --precio-min 900 --precio-max 1300
    python scripts/actualizar_registro.py cupos INTRO_IA 2027-01-25 --cupos 0
    python scripts/actualizar_registro.py ver
"""
import argparse
import os
import sqlite3
from datetime import date
from pathlib import Path

DB_PATH = Path(os.getenv("CODAINI_DB_PATH") or Path(__file__).resolve().parent.parent / "data" / "codaini.db")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("tarifa", help="cambia el precio de un servicio")
    t.add_argument("codigo")
    t.add_argument("--precio-min", type=float, required=True)
    t.add_argument("--precio-max", type=float, required=True)

    c = sub.add_parser("cupos", help="cambia los cupos disponibles de una convocatoria")
    c.add_argument("curso")
    c.add_argument("fecha_inicio", help="AAAA-MM-DD")
    c.add_argument("--cupos", type=int, required=True)

    sub.add_parser("ver", help="muestra tarifas y cupos actuales")
    args = ap.parse_args()

    con = sqlite3.connect(DB_PATH)
    try:
        if args.cmd == "tarifa":
            cur = con.execute(
                "UPDATE servicios SET precio_min = ?, precio_max = ?, actualizado_en = ? WHERE codigo = ?",
                (args.precio_min, args.precio_max, date.today().isoformat(), args.codigo),
            )
            if cur.rowcount == 0:
                raise SystemExit(f"No existe el servicio {args.codigo}")
        elif args.cmd == "cupos":
            cur = con.execute(
                "UPDATE convocatorias SET cupos_disponibles = ?, "
                "estado = CASE WHEN ? = 0 THEN 'llena' ELSE 'abierta' END "
                "WHERE fecha_inicio = ? AND curso_id = (SELECT id FROM cursos WHERE codigo = ?)",
                (args.cupos, args.cupos, args.fecha_inicio, args.curso),
            )
            if cur.rowcount == 0:
                raise SystemExit("No se encontró esa convocatoria")
        con.commit()
        print("Tarifas:")
        for r in con.execute("SELECT codigo, precio_min, precio_max, actualizado_en FROM servicios ORDER BY id"):
            print("  ", r)
        print("Cupos:")
        for r in con.execute(
            "SELECT c.codigo, v.fecha_inicio, v.cupos_disponibles, v.estado "
            "FROM convocatorias v JOIN cursos c ON c.id = v.curso_id ORDER BY c.id, v.fecha_inicio"
        ):
            print("  ", r)
    finally:
        con.close()


if __name__ == "__main__":
    main()
