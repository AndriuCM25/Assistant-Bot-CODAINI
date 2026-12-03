"""Registra las funciones de consulta (tools.TOOL_DEFINITIONS) en el agente comercial de Foundry.

Crea una NUEVA VERSIÓN del agente copiando su definición actual (modelo, instrucciones y
herramientas, incluida la búsqueda en los PDF) y agregando solo las funciones. No se
modifican las instrucciones ni la base de conocimiento.

Uso (desde la raíz del repo, con el mismo .env que la app y `az login` hecho):
    python scripts/registrar_herramienta_foundry.py            # muestra qué haría
    python scripts/registrar_herramienta_foundry.py --aplicar  # crea la nueva versión
"""
import argparse
import copy
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from azure.ai.projects import AIProjectClient
from azure.ai.projects.models import FunctionTool
from azure.identity import DefaultAzureCredential
from dotenv import load_dotenv

import tools

load_dotenv()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--agente", default=os.getenv("AGENT_1_NAME", "agente-comercial-codaini"))
    ap.add_argument("--aplicar", action="store_true", help="crea la nueva versión (sin esto solo simula)")
    args = ap.parse_args()

    project = AIProjectClient(endpoint=os.environ["FOUNDRY_PROJECT_ENDPOINT"], credential=DefaultAzureCredential())
    actual = project.agents.get(agent_name=args.agente).versions.latest
    definicion = copy.deepcopy(actual.definition)

    existentes = list(definicion.get("tools") or [])
    ya = {t.get("name") for t in existentes if t.get("type") == "function"}
    nuevas = [
        FunctionTool(name=d["name"], description=d["description"], parameters=d["parameters"], strict=False)
        for d in tools.TOOL_DEFINITIONS
        if d["name"] not in ya
    ]
    print(f"Agente: {args.agente} (versión actual {actual.version})")
    print(f"Herramientas actuales: {[t.get('type') for t in existentes]}")
    print(f"Funciones a agregar:   {[t.name for t in nuevas] or 'ninguna (ya estaban registradas)'}")
    if not nuevas:
        return
    if not args.aplicar:
        print("\nSimulación: vuelve a ejecutar con --aplicar para crear la nueva versión.")
        return

    definicion["tools"] = existentes + nuevas
    nueva = project.agents.create_version(
        agent_name=args.agente,
        definition=definicion,
        description="Agrega funciones de consulta a la base de datos (tarifas y cursos)",
    )
    print(f"\nNueva versión creada: {nueva.version}. Las instrucciones y los PDF no se modificaron.")


if __name__ == "__main__":
    main()
