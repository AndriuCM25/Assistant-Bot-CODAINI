"""Herramientas (function calling) que el agente comercial puede invocar.

Las definiciones de TOOL_DEFINITIONS son las que se registran en Microsoft Foundry
(ver scripts/registrar_herramienta_foundry.py). El modelo decide cuándo llamarlas;
el backend las ejecuta y devuelve el resultado. Solo existen funciones de LECTURA.
"""
import json
from collections import deque
from datetime import datetime, timezone

import db

AVISO = (
    "Responde únicamente con los datos de este resultado. Si algo no aparece aquí, "
    "dile al usuario que no tienes ese dato y que el área de Ventas puede confirmarlo; "
    "no inventes precios, fechas ni cupos."
)

TOOL_DEFINITIONS = [
    {
        "name": "consultar_tarifas",
        "description": (
            "Consulta en la base de datos de CODAINI las tarifas ACTUALES de servicios y planes "
            "(software, videojuegos, soporte, hosting y capacitación in-house). Úsala siempre que el "
            "usuario pregunte por precios o plazos, porque estos valores cambian y pueden diferir de los PDF."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "texto": {
                    "type": "string",
                    "description": "Palabra clave del servicio, p. ej. 'landing', 'soporte avanzado', 'hosting'.",
                },
                "categoria": {
                    "type": "string",
                    "enum": list(db.CATEGORIAS),
                    "description": "Filtra por categoría de servicio.",
                },
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    {
        "name": "consultar_cursos",
        "description": (
            "Consulta en la base de datos los cursos abiertos de CODAINI con su precio por participante "
            "y sus próximas convocatorias (fecha de inicio, modalidad y cupos disponibles). Úsala cuando "
            "pregunten por cursos, fechas de inicio, cupos o disponibilidad."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "texto": {
                    "type": "string",
                    "description": "Palabra clave del curso, p. ej. 'ia', 'php', 'ui/ux'. Vacío = todos.",
                }
            },
            "required": [],
            "additionalProperties": False,
        },
    },
]


# Bitácora en memoria de las últimas consultas que hizo el agente (se muestra en el panel «Base de datos»).
# Guarda solo función, palabras de búsqueda y cantidad de filas; no guarda la conversación.
_BITACORA = deque(maxlen=50)


def bitacora():
    try:
        persistidas = db.listar_consultas(50)
        if persistidas is not None:
            return persistidas
    except Exception:
        pass
    return list(_BITACORA)[::-1]


def _anotar(name, args, filas, estado):
    hora = datetime.now(timezone.utc).isoformat(timespec="seconds")
    limpios = {k: str(v)[:80] for k, v in (args or {}).items()}
    _BITACORA.append(
        {
            "hora": hora,
            "funcion": name,
            "argumentos": limpios,
            "filas": filas,
            "estado": estado,
        }
    )
    try:
        db.registrar_consulta(hora, name, limpios, filas, estado)
    except Exception:
        pass


def _texto(args, clave):
    valor = args.get(clave)
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise ValueError(f"{clave} debe ser texto")
    valor = valor.strip()[:80]
    return valor or None


def _consultar_tarifas(args):
    filas = db.buscar_tarifas(_texto(args, "texto"), _texto(args, "categoria"))
    return {"moneda": "PEN", "resultados": filas}


def _consultar_cursos(args):
    return {"moneda": "PEN", "resultados": db.buscar_cursos(_texto(args, "texto"))}


# Solo lo que está en esta tabla puede ejecutarse: el modelo no elige código arbitrario.
_REGISTRO = {"consultar_tarifas": _consultar_tarifas, "consultar_cursos": _consultar_cursos}


def run_tool(name, raw_arguments):
    """Ejecuta una herramienta y siempre devuelve un dict serializable (nunca lanza)."""
    fn = _REGISTRO.get(name)
    if fn is None:
        return {"error": f"Herramienta desconocida: {name}", "instruccion": AVISO}
    args = {}
    try:
        args = json.loads(raw_arguments) if raw_arguments else {}
        if not isinstance(args, dict):
            raise ValueError("Los argumentos deben ser un objeto JSON")
        data = fn(args)
        if not data["resultados"]:
            data["mensaje"] = "No se encontraron registros para esa consulta."
        data["instruccion"] = AVISO
        _anotar(name, args, len(data["resultados"]), "ok" if data["resultados"] else "sin resultados")
        return data
    except db.BaseNoDisponible:
        _anotar(name, args if isinstance(args, dict) else {}, 0, "base no disponible")
        return {
            "disponible": False,
            "mensaje": "La base de datos no está disponible en este momento.",
            "instruccion": AVISO,
        }
    except (ValueError, TypeError) as e:
        _anotar(name, args if isinstance(args, dict) else {}, 0, "parámetros no válidos")
        return {"error": f"Parámetros no válidos: {e}", "instruccion": AVISO}


def has_tool(name):
    return name in _REGISTRO
