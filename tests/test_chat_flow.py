"""Prueba el backend con un Foundry simulado: conversaciones por agente, reinicio y function calling."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from openai import NotFoundError

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import app as backend  # noqa: E402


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
            call = SimpleNamespace(type="function_call", name="consultar_tarifas",
                                   arguments=json.dumps({"texto": "landing"}), call_id="call_1")
            return SimpleNamespace(output=[call], output_text="")
        if isinstance(input, list):
            salida = json.loads(input[0]["output"])
            return SimpleNamespace(output=[], output_text=f"Landing desde S/ {int(salida['resultados'][0]['precio_min'])}")
        previos = [m for _, m in self.convs[conversation][:-1] if isinstance(m, str)]
        return SimpleNamespace(output=[], output_text=f"{agente}|recuerda:{len(previos)}")


@pytest.fixture()
def api(monkeypatch):
    fake = FakeOpenAI()
    monkeypatch.setattr(backend, "get_project", lambda: SimpleNamespace(get_openai_client=lambda: fake))
    return backend.app.test_client(), fake


def hablar(c, agente, texto, cid=None):
    r = c.post("/api/chat", json={"agent": agente, "message": texto, "conversation_id": cid})
    return r.status_code, r.get_json()


def test_el_agente_conserva_el_contexto(api):
    c, _ = api
    _, a = hablar(c, "agente1", "¿Cuáles son los requisitos para solicitar vacaciones?")
    _, b = hablar(c, "agente1", "¿Con cuántos días de anticipación?", a["conversation_id"])
    assert a["reply"].endswith("recuerda:0")
    assert b["reply"].endswith("recuerda:1")          # vio la pregunta anterior
    assert b["conversation_id"] == a["conversation_id"]


def test_conversaciones_independientes_por_agente(api):
    c, fake = api
    _, a = hablar(c, "agente1", "hola")
    _, s = hablar(c, "agente2", "hola soporte")
    assert a["conversation_id"] != s["conversation_id"]
    _, a2 = hablar(c, "agente1", "otra", a["conversation_id"])
    assert a2["reply"].endswith("recuerda:1")
    assert s["reply"].endswith("recuerda:0")           # el otro agente no se contaminó


def test_nueva_conversacion_borra_y_olvida(api):
    c, fake = api
    _, a = hablar(c, "agente1", "hola")
    assert c.delete(f"/api/chat/{a['conversation_id']}").status_code == 204
    assert a["conversation_id"] in fake.borradas
    _, b = hablar(c, "agente1", "hola otra vez")      # el front manda null tras reiniciar
    assert b["reply"].endswith("recuerda:0")
    assert b["conversation_id"] != a["conversation_id"]


def test_conversacion_perdida_se_avisa_no_se_oculta(api):
    c, _ = api
    _, r = hablar(c, "agente1", "hola", "conv_noexiste12345")
    assert r["context_reset"] is True and r["conversation_id"] != "conv_noexiste12345"


def test_validaciones(api):
    c, _ = api
    assert hablar(c, "otro", "hola")[0] == 400
    assert hablar(c, "agente1", "   ")[0] == 400
    assert hablar(c, "agente1", "hola", "../../etc")[0] == 400
    assert c.delete("/api/chat/malo").status_code == 400


def test_function_calling_usa_la_base_y_devuelve_el_dato(api, tmp_path, monkeypatch):
    import db
    import subprocess

    ruta = tmp_path / "t.db"
    monkeypatch.setenv("CODAINI_DB_PATH", str(ruta))
    subprocess.run([sys.executable, str(RAIZ / "scripts" / "init_db.py")], check=True, capture_output=True)
    monkeypatch.setattr(db, "DB_PATH", ruta)
    c, fake = api
    fake.pedir_funcion = True
    status, r = hablar(c, "agente1", "¿Cuánto cuesta una landing?")
    assert status == 200
    assert r["reply"] == "Landing desde S/ 800"
    assert r["tools_used"] == ["consultar_tarifas"]
