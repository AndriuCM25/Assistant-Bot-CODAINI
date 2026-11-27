import os

import requests
from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential
from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_cors import CORS

load_dotenv()

app = Flask(__name__, static_folder="public", static_url_path="")
CORS(app)

DEBUG_ERRORS = os.getenv("DEBUG_ERRORS") == "1"

AGENTS = {
    "agente1": os.getenv("AGENT_1_NAME", "agente-comercial-codaini"),
    "agente2": os.getenv("AGENT_2_NAME", "agente-soporte-codaini"),
}

_project = None


def get_project():
    """Crea el cliente de Foundry una sola vez (la página abre aunque falte config)."""
    global _project
    if _project is None:
        _project = AIProjectClient(
            endpoint=os.environ["FOUNDRY_PROJECT_ENDPOINT"],
            credential=DefaultAzureCredential(),
        )
    return _project


@app.get("/")
def inicio():
    return app.send_static_file("index.html")


@app.post("/api/chat")
def chat():
    data = request.get_json(silent=True) or {}
    agent_key = data.get("agent")
    message = data.get("message")
    previous_id = data.get("previous_response_id")

    if agent_key not in AGENTS:
        return jsonify({"error": "Agente no válido"}), 400
    if not isinstance(message, str) or not message.strip():
        return jsonify({"error": "Mensaje no válido"}), 400

    def ask(prev):
        kwargs = {
            "input": message.strip()[:1000],
            "extra_body": {
                "agent_reference": {"name": AGENTS[agent_key], "type": "agent_reference"}
            },
        }
        if prev:
            kwargs["previous_response_id"] = prev
        return get_project().get_openai_client().responses.create(**kwargs)

    try:
        try:
            response = ask(previous_id)
        except Exception:
            if not previous_id:
                raise
            # Si el historial no es válido, reintenta como conversación nueva
            app.logger.warning("previous_response_id falló; reintentando sin historial")
            response = ask(None)
        return jsonify(
            {"reply": response.output_text or "Sin respuesta", "response_id": response.id}
        )
    except Exception as e:
        app.logger.exception("Error al consultar Foundry")
        detail = f"{type(e).__name__}: {e}" if DEBUG_ERRORS else "No se pudo consultar el agente"
        return jsonify({"error": detail}), 502


@app.get("/api/avatar/config")
def avatar_config():
    """Entrega al navegador un token corto + servidores ICE. La SPEECH_KEY nunca sale del servidor."""
    key = os.getenv("SPEECH_KEY")
    region = os.getenv("SPEECH_REGION")
    if not key or not region:
        return jsonify({"error": "Avatar no configurado"}), 503

    headers = {"Ocp-Apim-Subscription-Key": key}
    try:
        tok = requests.post(
            f"https://{region}.api.cognitive.microsoft.com/sts/v1.0/issueToken",
            headers=headers,
            timeout=10,
        )
        tok.raise_for_status()
        ice = requests.get(
            f"https://{region}.tts.speech.microsoft.com/cognitiveservices/avatar/relay/token/v1",
            headers=headers,
            timeout=10,
        )
        ice.raise_for_status()
        ice = ice.json()
        return jsonify(
            {
                "region": region,
                "token": tok.text,
                "ice": {
                    "urls": ice["Urls"],
                    "username": ice["Username"],
                    "credential": ice["Password"],
                },
                "character": os.getenv("AVATAR_CHARACTER", "lisa"),
                "style": os.getenv("AVATAR_STYLE", "casual-sitting"),
                "voice": os.getenv("AVATAR_VOICE", "es-PE-CamilaNeural"),
            }
        )
    except Exception as e:
        app.logger.exception("Error al obtener config del avatar")
        detail = f"{type(e).__name__}: {e}" if DEBUG_ERRORS else "No se pudo iniciar el avatar"
        return jsonify({"error": detail}), 502


if __name__ == "__main__":
    app.run(debug=True)
