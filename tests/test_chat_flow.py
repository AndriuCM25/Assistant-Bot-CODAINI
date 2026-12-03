"""Prueba el backend con un Foundry simulado: historial SQLite por agente, recuperación y function calling."""
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from openai import NotFoundError

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import app as backend  # noqa: E402
import db  # noqa: E402


class FakeOpenAI:
    """Imita conversations + responses. Cada conversación guarda lo que se le envió."""

    def __init__(self):
        self.convs = {}
        self.n = 0
        self.pedir_funcion = False
        self.borradas = []
        self.conversations = SimpleNamespace(create=self._create, delete=self._delete)
        self.responses = SimpleNamespace(create=self._respond)

    def _create(self, metadata=None):
        self.n += 1
        cid = f"conv_test{self.n:04d}abcd"
        self.convs[cid] = []
        return SimpleNamespace(id=cid)

    def _delete(self, cid):
        self.borradas.append(cid)
        self.convs.pop(cid, None)

    def _respond(self, input, conversation, extra_body):
        if conversation not in self.convs:
            err = NotFoundError.__new__(NotFoundError)  # evita depender del constructor de cada versión de openai
            err.status_code = 404
            raise err
        agente = extra_body["agent_reference"]["name"]
        self.convs[conversation].append((agente, input))
        if isinstance(input, str) and self.pedir_funcion:
            self.pedir_funcion = False
            call = SimpleNamespace(
                type="function_call",
                name="consultar_tarifas",
                arguments=json.dumps({"texto": "landing"}),
                call_id="call_1",
            )
            return SimpleNamespace(output=[call], output_text="")
        if isinstance(input, list):
            salida = json.loads(input[0]["output"])
            return SimpleNamespace(
                output=[],
                output_text=f"Landing desde S/ {int(salida['resultados'][0]['precio_min'])}",
            )
        previos = [m for _, m in self.convs[conversation][:-1] if isinstance(m, str)]
        return SimpleNamespace(output=[], output_text=f"{agente}|recuerda:{len(previos)}")


@pytest.fixture()
def api(tmp_path, monkeypatch):
    ruta = tmp_path / "chat.db"
    monkeypatch.setenv("CODAINI_DB_PATH", str(ruta))
    subprocess.run([sys.executable, str(RAIZ / "scripts" / "init_db.py")], check=True, capture_output=True)
    monkeypatch.setattr(db, "DB_PATH", ruta)

    fake = FakeOpenAI()
    monkeypatch.setattr(backend, "get_project", lambda: SimpleNamespace(get_openai_client=lambda: fake))
    return backend.app.test_client(), fake


def hablar(c, agente, texto, history_id=None):
    payload = {"agent": agente, "message": texto}
    if history_id is not None:
        payload["history_id"] = history_id
    r = c.post("/api/chat", json=payload)
    return r.status_code, r.get_json()


def test_el_agente_conserva_el_contexto(api):
    c, _ = api
    s1, a = hablar(c, "agente1", "¿Cuáles son los requisitos para solicitar vacaciones?")
    s2, b = hablar(c, "agente1", "¿Con cuántos días de anticipación?", a["history_id"])
    assert s1 == 200 and s2 == 200
    assert a["reply"].endswith("recuerda:0")
    assert b["reply"].endswith("recuerda:1")  # vio la pregunta anterior
    assert b["history_id"] == a["history_id"]
    assert b["conversation_id"] == a["conversation_id"]

    hist = c.get(f"/api/conversations/{a['history_id']}").get_json()
    assert len(hist["mensajes"]) == 4

    panel = c.get("/api/db").get_json()
    assert len(panel["tablas"]["conversaciones"]) == 1
    assert panel["tablas"]["conversaciones"][0]["total_mensajes"] == 4
    assert len(panel["tablas"]["mensajes"]) == 4


def test_conversaciones_independientes_por_agente(api):
    c, _ = api
    _, a = hablar(c, "agente1", "hola")
    _, s = hablar(c, "agente2", "hola soporte")
    assert a["history_id"] != s["history_id"]
    assert a["conversation_id"] != s["conversation_id"]

    _, a2 = hablar(c, "agente1", "otra", a["history_id"])
    assert a2["reply"].endswith("recuerda:1")
    assert s["reply"].endswith("recuerda:0")  # el otro agente no se contaminó

    # Una conversación de agente1 no puede usarse con agente2
    status, _ = hablar(c, "agente2", "cruzado", a["history_id"])
    assert status == 403


def test_nueva_conversacion_y_eliminar_historial(api):
    c, _ = api
    _, a = hablar(c, "agente1", "hola")
    del_resp = c.delete(f"/api/conversations/{a['history_id']}")
    assert del_resp.status_code == 200
    assert del_resp.get_json()["ok"] is True
    assert c.get(f"/api/conversations/{a['history_id']}").status_code == 404

    _, b = hablar(c, "agente1", "hola otra vez")  # sin history_id inicia de cero
    assert b["reply"].endswith("recuerda:0")
    assert b["conversation_id"] != a["conversation_id"]


def test_conversacion_perdida_se_avisa_no_se_oculta(api):
    c, fake = api
    _, a = hablar(c, "agente1", "hola")
    fake.convs.pop(a["conversation_id"])  # simula expiración remota en Foundry

    status, r = hablar(c, "agente1", "sigamos", a["history_id"])
    assert status == 200
    assert r["context_reset"] is True
    assert r["conversation_id"] != a["conversation_id"]
    assert r["history_id"] != a["history_id"]


def test_validaciones(api):
    c, _ = api
    assert hablar(c, "otro", "hola")[0] == 400
    assert hablar(c, "agente1", "   ")[0] == 400
    assert hablar(c, "agente1", "hola", "../../etc")[0] == 400
    assert hablar(c, "agente1", "hola", -1)[0] == 400
    assert hablar(c, "agente1", "hola", 999999)[0] == 404
    assert c.delete("/api/conversations/999999").status_code == 404


def test_function_calling_usa_la_base_y_devuelve_el_dato(api):
    c, fake = api
    fake.pedir_funcion = True
    status, r = hablar(c, "agente1", "¿Cuánto cuesta una landing?")
    assert status == 200
    assert r["reply"] == "Landing desde S/ 800"
    assert r["tools_used"] == ["consultar_tarifas"]

    db_resp = c.get("/api/db")
    assert db_resp.status_code == 200
    consultas = db_resp.get_json()["consultas"]
    assert len(consultas) >= 1
    assert consultas[0]["funcion"] == "consultar_tarifas"
    assert consultas[0]["argumentos"] == {"texto": "landing"}


def test_admin_verify_y_crud_protegido(api, monkeypatch):
    c, _ = api
    monkeypatch.setenv("DB_ADMIN_TOKEN", "secreto-test")

    assert c.get("/api/admin/verify").status_code == 401
    assert c.get("/api/admin/verify", headers={"X-Admin-Token": "malo"}).status_code == 401
    assert c.get("/api/admin/verify", headers={"X-Admin-Token": "secreto-test"}).status_code == 200

    nuevo = {
        "codigo": "TEST_SRV",
        "nombre": "Servicio de prueba",
        "categoria": "software",
        "precio_min": 100,
        "precio_max": 200,
        "unidad": "proyecto",
        "plazo": "1 semana",
    }
    assert c.post("/api/admin/servicios", json=nuevo).status_code == 401
    created = c.post("/api/admin/servicios", json=nuevo, headers={"X-Admin-Token": "secreto-test"})
    assert created.status_code == 201
