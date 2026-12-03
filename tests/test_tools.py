import json
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))


@pytest.fixture()
def base(tmp_path, monkeypatch):
    ruta = tmp_path / "t.db"
    monkeypatch.setenv("CODAINI_DB_PATH", str(ruta))
    subprocess.run([sys.executable, str(RAIZ / "scripts" / "init_db.py")], check=True, capture_output=True)
    import db

    monkeypatch.setattr(db, "DB_PATH", ruta)
    return ruta


def test_hay_al_menos_20_registros(base):
    con = sqlite3.connect(base)
    total = sum(con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("servicios", "cursos", "convocatorias"))
    assert total >= 20


def test_tarifa_por_texto_sin_tildes(base):
    import tools

    r = tools.run_tool("consultar_tarifas", json.dumps({"texto": "Landing"}))
    assert [x["codigo"] for x in r["resultados"]] == ["LANDING_BASICA"]


def test_busqueda_por_palabras_sueltas(base):
    import tools

    r = tools.run_tool("consultar_cursos", json.dumps({"texto": "introduccion ia"}))
    assert r["resultados"][0]["codigo"] == "INTRO_IA"
    assert len(r["resultados"][0]["convocatorias"]) == 2


def test_inyeccion_sql_no_funciona(base):
    import tools

    r = tools.run_tool("consultar_tarifas", json.dumps({"texto": "x' OR '1'='1"}))
    assert r["resultados"] == []
    assert "mensaje" in r  # el agente recibe "sin registros", no datos inventados


def test_comodines_se_escapan(base):
    import tools

    assert tools.run_tool("consultar_tarifas", json.dumps({"texto": "%"}))["resultados"] == []


def test_sin_resultados_no_inventa(base):
    import tools

    r = tools.run_tool("consultar_tarifas", json.dumps({"texto": "blockchain"}))
    assert r["resultados"] == [] and "no inventes" in r["instruccion"]


def test_base_no_disponible(tmp_path, monkeypatch):
    import db
    import tools

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "no_existe.db")
    r = tools.run_tool("consultar_tarifas", "{}")
    assert r["disponible"] is False and "no inventes" in r["instruccion"]


def test_funcion_desconocida_y_argumentos_malos(base):
    import tools

    assert "error" in tools.run_tool("drop_table", "{}")
    assert "error" in tools.run_tool("consultar_tarifas", "no es json")
    assert "error" in tools.run_tool("consultar_tarifas", json.dumps({"categoria": "otra"}))


def test_conexion_es_solo_lectura(base):
    import db

    con = db._conectar()
    with pytest.raises(sqlite3.OperationalError):
        con.execute("UPDATE servicios SET precio_min = 1")
    con.close()


def test_actualizar_y_consultar_refleja_el_cambio(base):
    import tools

    antes = tools.run_tool("consultar_tarifas", json.dumps({"texto": "landing"}))["resultados"][0]
    subprocess.run(
        [sys.executable, str(RAIZ / "scripts" / "actualizar_registro.py"), "tarifa", "LANDING_BASICA",
         "--precio-min", "900", "--precio-max", "1300"],
        check=True, capture_output=True, env={**__import__("os").environ, "CODAINI_DB_PATH": str(base)},
    )
    despues = tools.run_tool("consultar_tarifas", json.dumps({"texto": "landing"}))["resultados"][0]
    assert (antes["precio_min"], despues["precio_min"]) == (800, 900)
