
import json
import os
import re
import hmac
from datetime import datetime, timezone

import requests
from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential
from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_cors import CORS
from openai import APIStatusError

import db
import tools
import history_db

load_dotenv()

app = Flask(__name__, static_folder="public", static_url_path="")
CORS(app)

DEBUG_ERRORS = os.getenv("DEBUG_ERRORS") == "1"

AGENTS = {
    "agente1": os.getenv("AGENT_1_NAME", "agente-comercial-codaini"),
    "agente2": os.getenv("AGENT_2_NAME", "agente-soporte-codaini"),
}

_project = None

CONV_ID = re.compile(r"^conv_[A-Za-z0-9_-]{8,128}$")
MAX_TOOL_ROUNDS = 5


# ============================================================
# AZURE AI FOUNDRY
# ============================================================

def get_project():
    global _project

    if _project is None:
        _project = AIProjectClient(
            endpoint=os.environ["FOUNDRY_PROJECT_ENDPOINT"],
            credential=DefaultAzureCredential(),
        )

    return _project


def _agent_ref(agent_key):
    return {
        "agent_reference": {
            "name": AGENTS[agent_key],
            "type": "agent_reference"
        }
    }


def _item_get(item, key):
    return item.get(key) if isinstance(item, dict) else getattr(item, key, None)


def _responder(client, agent_key, conversation_id, message):
    entrada = message
    usadas = []

    for _ in range(MAX_TOOL_ROUNDS):
        response = client.responses.create(
            input=entrada,
            conversation=conversation_id,
            extra_body=_agent_ref(agent_key),
        )

        llamadas = [
            i for i in (response.output or [])
            if _item_get(i, "type") == "function_call"
        ]

        if not llamadas:
            return response, usadas

        entrada = []

        for call in llamadas:
            nombre = _item_get(call, "name")
            usadas.append(nombre)

            resultado = tools.run_tool(
                nombre,
                _item_get(call, "arguments")
            )

            entrada.append({
                "type": "function_call_output",
                "call_id": _item_get(call, "call_id"),
                "output": json.dumps(
                    resultado,
                    ensure_ascii=False
                ),
            })

    raise RuntimeError(
        "El agente excedió el máximo de llamadas a herramientas"
    )


# ============================================================
# PÁGINA PRINCIPAL
# ============================================================

@app.get("/")
def inicio():
    return app.send_static_file("index.html")



# ============================================================
# CHAT + HISTORIAL SQLITE
# ============================================================

@app.post("/api/chat")
def chat():
    data = request.get_json(silent=True) or {}

    agent_key = data.get("agent")
    message = data.get("message")
    history_id = data.get("history_id")

    if agent_key not in AGENTS:
        return jsonify({"error": "Agente no válido"}), 400

    if not isinstance(message, str) or not message.strip():
        return jsonify({"error": "Mensaje no válido"}), 400

    if history_id is not None:
        try:
            history_id = int(history_id)
            if history_id <= 0:
                raise ValueError()
        except (ValueError, TypeError):
            return jsonify({"error": "ID de historial no válido"}), 400

    texto = message.strip()[:1000]
    context_reset = False

    try:
        client = get_project().get_openai_client()

        conversacion_local = None
        conversation_id = None

        # Recuperar conversación existente.
        if history_id is not None:
            conversacion_local = history_db.obtener_conversacion(
                history_id
            )

            if not conversacion_local:
                return jsonify({
                    "error": "La conversación del historial no existe."
                }), 404

            if conversacion_local["agente"] != agent_key:
                return jsonify({
                    "error": "La conversación no pertenece a este agente."
                }), 403

            conversation_id = conversacion_local[
                "foundry_conversation_id"
            ]

        else:
            # Conversación nueva en Azure Foundry.
            conversation_id = client.conversations.create(
                metadata={"agent": agent_key}
            ).id

        try:
            response, usadas = _responder(
                client,
                agent_key,
                conversation_id,
                texto
            )

        except APIStatusError as e:
            if (
                e.status_code not in (400, 404)
                or history_id is None
            ):
                raise

            app.logger.warning(
                "La conversación de Foundry %s dejó de estar disponible.",
                conversation_id
            )

            # Crear una nueva conversación remota.
            conversation_id = client.conversations.create(
                metadata={"agent": agent_key}
            ).id

            context_reset = True

            response, usadas = _responder(
                client,
                agent_key,
                conversation_id,
                texto
            )

            # No sobrescribir el historial anterior:
            # se crea una conversación local nueva.
            conversacion_local = None

        respuesta = response.output_text or "Sin respuesta"
        herramientas = sorted(set(usadas))

        # Crear el registro local cuando ya tenemos una respuesta.
        if conversacion_local is None:
            history_id = history_db.crear_conversacion(
                agente=agent_key,
                foundry_id=conversation_id,
                titulo=texto
            )
        else:
            history_id = conversacion_local["id"]

        # Guardar ambos mensajes.
        history_db.guardar_mensaje(
            history_id,
            "user",
            texto
        )

        history_db.guardar_mensaje(
            history_id,
            "bot",
            respuesta,
            herramientas
        )

        return jsonify({
            "reply": respuesta,
            "conversation_id": conversation_id,
            "history_id": history_id,
            "context_reset": context_reset,
            "tools_used": herramientas
        })

    except Exception as e:
        app.logger.exception("Error al consultar Foundry o guardar historial")

        detail = (
            f"{type(e).__name__}: {e}"
            if DEBUG_ERRORS
            else "No se pudo consultar el agente o guardar la conversación"
        )

        return jsonify({"error": detail}), 502


# ============================================================
# LISTAR CONVERSACIONES
# ============================================================

@app.get("/api/conversations")
def listar_historial():
    agente = request.args.get("agent", "")

    if agente not in AGENTS:
        return jsonify({"error": "Agente no válido"}), 400

    try:
        conversaciones = history_db.listar_conversaciones(agente)

        return jsonify({
            "conversations": conversaciones
        })

    except Exception:
        app.logger.exception("Error listando historial")
        return jsonify({
            "error": "No se pudo cargar el historial"
        }), 500


# ============================================================
# RECUPERAR UNA CONVERSACIÓN
# ============================================================

@app.get("/api/conversations/<int:history_id>")
def recuperar_historial(history_id):
    try:
        conversacion = history_db.recuperar_conversacion(history_id)

        if not conversacion:
            return jsonify({
                "error": "Conversación no encontrada"
            }), 404

        return jsonify(conversacion)

    except Exception:
        app.logger.exception("Error recuperando conversación")
        return jsonify({
            "error": "No se pudo recuperar la conversación"
        }), 500


# ============================================================
# ELIMINAR DEL HISTORIAL LOCAL
# ============================================================

@app.delete("/api/conversations/<int:history_id>")
def eliminar_historial(history_id):
    try:
        eliminado = history_db.eliminar_conversacion(history_id)

        if not eliminado:
            return jsonify({
                "error": "Conversación no encontrada"
            }), 404

        return jsonify({
            "ok": True,
            "message": "Conversación eliminada del historial."
        })

    except Exception:
        app.logger.exception("Error eliminando conversación")
        return jsonify({
            "error": "No se pudo eliminar la conversación"
        }), 500


# ============================================================
# BASE DE DATOS - CONSULTA EN VIVO
# ============================================================

@app.get("/api/db")
def base_de_datos():
    try:
        tablas = db.listar_todo()
        panel_hist = history_db.listar_panel()
        tablas["conversaciones"] = panel_hist["conversaciones"]
        tablas["mensajes"] = panel_hist["mensajes"]

    except db.BaseNoDisponible:
        return jsonify({
            "error": "La base de datos no está disponible"
        }), 503

    resp = jsonify({
        "generado_en": datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        ),
        "tablas": tablas,
        "consultas": tools.bitacora(),
    })

    resp.headers["Cache-Control"] = "no-store"

    return resp


# ============================================================
# SEGURIDAD ADMINISTRATIVA
# ============================================================

def validar_token():
    token_servidor = os.getenv("DB_ADMIN_TOKEN", "").strip()
    token_cliente = request.headers.get("X-Admin-Token", "").strip()

    if not token_servidor or not token_cliente:
        return False

    return hmac.compare_digest(
        token_servidor,
        token_cliente
    )


def requiere_admin():
    if not validar_token():
        return jsonify({
            "error": "Acceso denegado. Verifica tu token administrativo."
        }), 401

    return None


# ============================================================
# VERIFICAR ACCESO ADMINISTRATIVO
# ESTA ERA LA RUTA QUE FALTABA Y PRODUCÍA EL ERROR 404
# ============================================================

@app.get("/api/admin/verify")
def verificar_admin():
    token_servidor = os.getenv("DB_ADMIN_TOKEN", "").strip()
    token_cliente = request.headers.get("X-Admin-Token", "").strip()

    if not token_servidor:
        return jsonify({
            "ok": False,
            "error": "DB_ADMIN_TOKEN no está configurado en el servidor."
        }), 500

    if not token_cliente:
        return jsonify({
            "ok": False,
            "error": "No se proporcionó el token administrativo."
        }), 401

    if not hmac.compare_digest(token_servidor, token_cliente):
        return jsonify({
            "ok": False,
            "error": "El token administrativo es incorrecto."
        }), 401

    return jsonify({
        "ok": True,
        "message": "Acceso administrativo autorizado."
    }), 200


# ============================================================
# VALIDADORES
# ============================================================

def validar_servicio(data):
    if not isinstance(data, dict):
        return None

    campos = [
        "codigo", "nombre", "categoria",
        "precio_min", "precio_max", "unidad", "plazo"
    ]

    if any(
        not isinstance(data.get(c), str) or not data[c].strip()
        for c in ["codigo", "nombre", "categoria", "unidad", "plazo"]
    ):
        return None

    if any(c not in data for c in campos):
        return None

    try:
        minimo = float(data["precio_min"])
        maximo = float(data["precio_max"])
        vigente = int(data.get("vigente", 1))

        if minimo < 0 or maximo < minimo:
            return None

        if vigente not in (0, 1):
            return None

        if data["categoria"] not in db.CATEGORIAS:
            return None

        return {
            "codigo": data["codigo"].strip().upper(),
            "nombre": data["nombre"].strip(),
            "categoria": data["categoria"],
            "precio_min": minimo,
            "precio_max": maximo,
            "unidad": data["unidad"].strip(),
            "plazo": data["plazo"].strip(),
            "vigente": vigente,
        }

    except (ValueError, TypeError):
        return None


def validar_curso(data):
    if not isinstance(data, dict):
        return None

    try:
        codigo = data["codigo"].strip().upper()
        nombre = data["nombre"].strip()
        horas = int(data["horas"])
        duracion = data["duracion"].strip()
        precio = float(data["precio_participante"])
        vigente = int(data.get("vigente", 1))

        if not codigo or not nombre or not duracion:
            return None

        if horas <= 0 or precio < 0 or vigente not in (0, 1):
            return None

        return {
            "codigo": codigo,
            "nombre": nombre,
            "horas": horas,
            "duracion": duracion,
            "precio_participante": precio,
            "vigente": vigente,
        }

    except (KeyError, ValueError, TypeError, AttributeError):
        return None


def validar_convocatoria(data):
    if not isinstance(data, dict):
        return None

    try:
        curso_id = int(data["curso_id"])
        fecha = data["fecha_inicio"].strip()
        modalidad = data["modalidad"]
        totales = int(data["cupos_totales"])
        disponibles = int(data["cupos_disponibles"])
        estado = data["estado"]

        datetime.strptime(fecha, "%Y-%m-%d")

        if modalidad not in ("presencial", "virtual"):
            return None

        if estado not in ("abierta", "llena", "cerrada"):
            return None

        if totales <= 0 or disponibles < 0 or disponibles > totales:
            return None

        if estado == "llena" and disponibles != 0:
            return None

        if estado == "abierta" and disponibles == 0:
            return None

        return {
            "curso_id": curso_id,
            "fecha_inicio": fecha,
            "modalidad": modalidad,
            "cupos_totales": totales,
            "cupos_disponibles": disponibles,
            "estado": estado,
        }

    except (KeyError, ValueError, TypeError, AttributeError):
        return None


# ============================================================
# CRUD SERVICIOS
# ============================================================

@app.post("/api/admin/servicios")
def admin_crear_servicio():
    auth = requiere_admin()
    if auth:
        return auth

    data = validar_servicio(request.get_json(silent=True))

    if not data:
        return jsonify({"error": "Datos del servicio inválidos"}), 400

    try:
        db.crear_servicio(data)

        return jsonify({
            "message": "Servicio registrado correctamente"
        }), 201

    except Exception:
        app.logger.exception("Error creando servicio")

        return jsonify({
            "error": "No se pudo registrar. Comprueba que el código no exista."
        }), 400


@app.put("/api/admin/servicios/<int:registro_id>")
def admin_actualizar_servicio(registro_id):
    auth = requiere_admin()
    if auth:
        return auth

    data = validar_servicio(request.get_json(silent=True))

    if not data:
        return jsonify({"error": "Datos inválidos"}), 400

    try:
        actualizado = db.actualizar_servicio(registro_id, data)

        if not actualizado:
            return jsonify({"error": "Servicio no encontrado"}), 404

        return jsonify({
            "message": "Servicio actualizado correctamente"
        })

    except Exception:
        app.logger.exception("Error actualizando servicio")
        return jsonify({"error": "No se pudo actualizar"}), 400


@app.delete("/api/admin/servicios/<int:registro_id>")
def admin_eliminar_servicio(registro_id):
    auth = requiere_admin()
    if auth:
        return auth

    try:
        eliminado = db.eliminar_servicio(registro_id)

        if not eliminado:
            return jsonify({"error": "Servicio no encontrado"}), 404

        return jsonify({
            "message": "Servicio eliminado correctamente"
        })

    except Exception:
        app.logger.exception("Error eliminando servicio")
        return jsonify({"error": "No se pudo eliminar"}), 400


# ============================================================
# CRUD CURSOS
# ============================================================

@app.post("/api/admin/cursos")
def admin_crear_curso():
    auth = requiere_admin()
    if auth:
        return auth

    data = validar_curso(request.get_json(silent=True))

    if not data:
        return jsonify({"error": "Datos del curso inválidos"}), 400

    try:
        db.crear_curso(data)

        return jsonify({
            "message": "Curso registrado correctamente"
        }), 201

    except Exception:
        app.logger.exception("Error creando curso")
        return jsonify({"error": "No se pudo registrar el curso"}), 400


@app.put("/api/admin/cursos/<int:registro_id>")
def admin_actualizar_curso(registro_id):
    auth = requiere_admin()
    if auth:
        return auth

    data = validar_curso(request.get_json(silent=True))

    if not data:
        return jsonify({"error": "Datos del curso inválidos"}), 400

    try:
        actualizado = db.actualizar_curso(registro_id, data)

        if not actualizado:
            return jsonify({"error": "Curso no encontrado"}), 404

        return jsonify({
            "message": "Curso actualizado correctamente"
        })

    except Exception:
        app.logger.exception("Error actualizando curso")
        return jsonify({"error": "No se pudo actualizar el curso"}), 400


@app.delete("/api/admin/cursos/<int:registro_id>")
def admin_eliminar_curso(registro_id):
    auth = requiere_admin()
    if auth:
        return auth

    try:
        eliminado = db.eliminar_curso(registro_id)

        if not eliminado:
            return jsonify({"error": "Curso no encontrado"}), 404

        return jsonify({
            "message": "Curso eliminado correctamente"
        })

    except Exception:
        app.logger.exception("Error eliminando curso")

        return jsonify({
            "error": "No se puede eliminar porque existen convocatorias asociadas."
        }), 409


# ============================================================
# CRUD CONVOCATORIAS
# ============================================================

@app.post("/api/admin/convocatorias")
def admin_crear_convocatoria():
    auth = requiere_admin()
    if auth:
        return auth

    data = validar_convocatoria(request.get_json(silent=True))

    if not data:
        return jsonify({"error": "Datos de convocatoria inválidos"}), 400

    try:
        db.crear_convocatoria(data)

        return jsonify({
            "message": "Convocatoria registrada correctamente"
        }), 201

    except Exception:
        app.logger.exception("Error creando convocatoria")
        return jsonify({"error": "No se pudo registrar la convocatoria"}), 400


@app.put("/api/admin/convocatorias/<int:registro_id>")
def admin_actualizar_convocatoria(registro_id):
    auth = requiere_admin()
    if auth:
        return auth

    data = validar_convocatoria(request.get_json(silent=True))

    if not data:
        return jsonify({"error": "Datos inválidos"}), 400

    try:
        actualizado = db.actualizar_convocatoria(registro_id, data)

        if not actualizado:
            return jsonify({"error": "Convocatoria no encontrada"}), 404

        return jsonify({
            "message": "Convocatoria actualizada correctamente"
        })

    except Exception:
        app.logger.exception("Error actualizando convocatoria")
        return jsonify({"error": "No se pudo actualizar"}), 400


@app.delete("/api/admin/convocatorias/<int:registro_id>")
def admin_eliminar_convocatoria(registro_id):
    auth = requiere_admin()
    if auth:
        return auth

    try:
        eliminado = db.eliminar_convocatoria(registro_id)

        if not eliminado:
            return jsonify({"error": "Convocatoria no encontrada"}), 404

        return jsonify({
            "message": "Convocatoria eliminada correctamente"
        })

    except Exception:
        app.logger.exception("Error eliminando convocatoria")
        return jsonify({"error": "No se pudo eliminar"}), 400


# ============================================================
# AVATAR AZURE SPEECH
# ============================================================

@app.get("/api/avatar/config")
def avatar_config():
    key = os.getenv("SPEECH_KEY")
    region = os.getenv("SPEECH_REGION")

    if not key or not region:
        return jsonify({"error": "Avatar no configurado"}), 503

    headers = {
        "Ocp-Apim-Subscription-Key": key
    }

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

        return jsonify({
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
        })

    except Exception as e:
        app.logger.exception("Error al obtener config del avatar")

        detail = (
            f"{type(e).__name__}: {e}"
            if DEBUG_ERRORS
            else "No se pudo iniciar el avatar"
        )

        return jsonify({"error": detail}), 502


# ============================================================
# INICIO DEL SERVIDOR
# ============================================================

if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=int(os.getenv("PORT", 5000)),
        debug=os.getenv("FLASK_DEBUG") == "1"
    )
