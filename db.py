"""Acceso de lectura y administración de la base de datos CODAINI."""

import os
import shutil
import sqlite3
import unicodedata
from pathlib import Path

_BUNDLED_DB = Path(__file__).resolve().parent / "data" / "codaini.db"
_VERCEL_TMP_DB = Path(os.getenv("TMPDIR", "/tmp")) / "codaini.db"
_AZURE_PERSISTENT_DB = Path("/home/data/codaini.db")


def _resolver_db_path():
    env_path = os.getenv("CODAINI_DB_PATH")
    if env_path:
        return Path(env_path)
    if os.getenv("VERCEL"):
        return _VERCEL_TMP_DB
    if os.getenv("WEBSITE_SITE_NAME"):
        return _AZURE_PERSISTENT_DB
    return _BUNDLED_DB


DB_PATH = _resolver_db_path()


def asegurar_db():
    """Copia la base empaquetada a la ruta escribible en Vercel o Azure App Service."""
    if (
        DB_PATH in (_VERCEL_TMP_DB, _AZURE_PERSISTENT_DB)
        and not DB_PATH.exists()
        and _BUNDLED_DB.exists()
    ):
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(_BUNDLED_DB, DB_PATH)

CATEGORIAS = ("software", "videojuegos", "soporte", "hosting", "capacitacion")
MAX_FILAS = 25


class BaseNoDisponible(Exception):
    """La base de datos no existe o no se pudo abrir."""


def _normalizar(texto):
    texto = unicodedata.normalize("NFD", str(texto or ""))
    return "".join(
        c for c in texto if unicodedata.category(c) != "Mn"
    ).lower().strip()


def _patrones(texto):
    """Genera patrones LIKE seguros a partir del texto recibido."""
    palabras = _normalizar(texto).split()[:5]
    return [
        "%"
        + palabra.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        + "%"
        for palabra in palabras
    ]


def _filtro_texto(campos, texto, params):
    """Agrega filtros parametrizados para cada palabra."""
    sql = ""

    for patron in _patrones(texto):
        sql += (
            " AND ("
            + " OR ".join(
                f"norm({campo}) LIKE ? ESCAPE '\\'" for campo in campos
            )
            + ")"
        )
        params.extend([patron] * len(campos))

    return sql


def _conectar():
    """Conexión estrictamente de solo lectura para consultas del agente."""
    asegurar_db()

    if not DB_PATH.exists():
        raise BaseNoDisponible("No existe el archivo de base de datos")

    try:
        con = sqlite3.connect(
            f"{DB_PATH.resolve().as_uri()}?mode=ro",
            uri=True,
            timeout=5,
        )
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA query_only = ON")
        con.create_function("norm", 1, _normalizar, deterministic=True)
        return con

    except sqlite3.Error as error:
        raise BaseNoDisponible(str(error)) from error


def buscar_tarifas(texto=None, categoria=None):
    """Busca servicios y planes vigentes."""
    sql = (
        "SELECT codigo, nombre, categoria, precio_min, precio_max, "
        "unidad, plazo, actualizado_en "
        "FROM servicios WHERE vigente = 1"
    )

    params = []

    if categoria:
        if categoria not in CATEGORIAS:
            raise ValueError(
                f"categoria debe ser una de: {', '.join(CATEGORIAS)}"
            )

        sql += " AND categoria = ?"
        params.append(categoria)

    if texto:
        sql += _filtro_texto(("nombre", "codigo"), texto, params)

    sql += " ORDER BY categoria, precio_min LIMIT ?"
    params.append(MAX_FILAS)

    con = _conectar()

    try:
        return [
            dict(fila)
            for fila in con.execute(sql, params)
        ]

    except sqlite3.Error as error:
        raise BaseNoDisponible(str(error)) from error

    finally:
        con.close()


def buscar_cursos(texto=None):
    """Busca cursos vigentes y sus convocatorias."""
    sql = (
        "SELECT c.codigo, c.nombre, c.horas, c.duracion, "
        "c.precio_participante, v.fecha_inicio, v.modalidad, "
        "v.cupos_totales, v.cupos_disponibles, v.estado "
        "FROM cursos c "
        "LEFT JOIN convocatorias v ON v.curso_id = c.id "
        "WHERE c.vigente = 1"
    )

    params = []

    if texto:
        sql += _filtro_texto(("c.nombre", "c.codigo"), texto, params)

    sql += " ORDER BY c.nombre, v.fecha_inicio LIMIT ?"
    params.append(MAX_FILAS * 4)

    con = _conectar()

    try:
        filas = con.execute(sql, params).fetchall()

    except sqlite3.Error as error:
        raise BaseNoDisponible(str(error)) from error

    finally:
        con.close()

    cursos = {}

    for fila in filas:
        curso = cursos.setdefault(
            fila["codigo"],
            {
                "codigo": fila["codigo"],
                "nombre": fila["nombre"],
                "horas": fila["horas"],
                "duracion": fila["duracion"],
                "precio_participante": fila["precio_participante"],
                "convocatorias": [],
            },
        )

        if fila["fecha_inicio"]:
            curso["convocatorias"].append(
                {
                    "fecha_inicio": fila["fecha_inicio"],
                    "modalidad": fila["modalidad"],
                    "cupos_totales": fila["cupos_totales"],
                    "cupos_disponibles": fila["cupos_disponibles"],
                    "estado": fila["estado"],
                }
            )

    return list(cursos.values())


def listar_todo():
    """Devuelve los registros para el panel de base de datos."""
    con = _conectar()

    try:
        servicios = [
            dict(fila)
            for fila in con.execute(
                "SELECT * FROM servicios ORDER BY id"
            )
        ]

        cursos = [
            dict(fila)
            for fila in con.execute(
                "SELECT * FROM cursos ORDER BY id"
            )
        ]

        convocatorias = [
            dict(fila)
            for fila in con.execute(
                """
                SELECT
                    v.id,
                    v.curso_id,
                    c.nombre AS curso,
                    v.fecha_inicio,
                    v.modalidad,
                    v.cupos_totales,
                    v.cupos_disponibles,
                    v.estado
                FROM convocatorias v
                JOIN cursos c ON c.id = v.curso_id
                ORDER BY c.id, v.fecha_inicio
                """
            )
        ]

    except sqlite3.Error as error:
        raise BaseNoDisponible(str(error)) from error

    finally:
        con.close()

    return {
        "servicios": servicios,
        "cursos": cursos,
        "convocatorias": convocatorias,
    }


# ============================================================
# ADMINISTRACIÓN CRUD
# Estas funciones se usan desde las rutas protegidas de app.py.
# Las consultas de Foundry continúan utilizando _conectar().
# ============================================================

def _conectar_admin():
    """Conexión de escritura para operaciones administrativas."""
    asegurar_db()

    if not DB_PATH.exists():
        raise BaseNoDisponible("No existe el archivo de base de datos")

    try:
        con = sqlite3.connect(DB_PATH, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        con.execute("PRAGMA busy_timeout = 10000")
        return con

    except sqlite3.Error as error:
        raise BaseNoDisponible(str(error)) from error


def _ejecutar_admin(sql, params=(), devolver_id=False):
    """Ejecuta una operación CRUD y controla errores de SQLite."""
    con = _conectar_admin()

    try:
        cursor = con.execute(sql, params)
        con.commit()

        return cursor.lastrowid if devolver_id else cursor.rowcount

    except sqlite3.IntegrityError as error:
        con.rollback()
        raise ValueError(
            "No se pudo guardar. Verifica que el código sea único "
            "y que los registros relacionados existan."
        ) from error

    except sqlite3.Error as error:
        con.rollback()
        raise BaseNoDisponible(str(error)) from error

    finally:
        con.close()


# ---------------- SERVICIOS ----------------

def crear_servicio(datos):
    return _ejecutar_admin(
        """
        INSERT INTO servicios (
            codigo, nombre, categoria, precio_min, precio_max,
            unidad, plazo, vigente, actualizado_en
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
        """,
        (
            datos["codigo"],
            datos["nombre"],
            datos["categoria"],
            datos["precio_min"],
            datos["precio_max"],
            datos["unidad"],
            datos["plazo"],
            datos.get("vigente", 1),
        ),
        True,
    )


def actualizar_servicio(registro_id, datos):
    return _ejecutar_admin(
        """
        UPDATE servicios
        SET codigo = ?,
            nombre = ?,
            categoria = ?,
            precio_min = ?,
            precio_max = ?,
            unidad = ?,
            plazo = ?,
            vigente = ?,
            actualizado_en = datetime('now')
        WHERE id = ?
        """,
        (
            datos["codigo"],
            datos["nombre"],
            datos["categoria"],
            datos["precio_min"],
            datos["precio_max"],
            datos["unidad"],
            datos["plazo"],
            datos.get("vigente", 1),
            registro_id,
        ),
    )


def eliminar_servicio(registro_id):
    return _ejecutar_admin(
        "DELETE FROM servicios WHERE id = ?",
        (registro_id,),
    )


# ---------------- CURSOS ----------------

def crear_curso(datos):
    return _ejecutar_admin(
        """
        INSERT INTO cursos (
            codigo, nombre, horas, duracion,
            precio_participante, vigente
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            datos["codigo"],
            datos["nombre"],
            datos["horas"],
            datos["duracion"],
            datos["precio_participante"],
            datos.get("vigente", 1),
        ),
        True,
    )


def actualizar_curso(registro_id, datos):
    return _ejecutar_admin(
        """
        UPDATE cursos
        SET codigo = ?,
            nombre = ?,
            horas = ?,
            duracion = ?,
            precio_participante = ?,
            vigente = ?
        WHERE id = ?
        """,
        (
            datos["codigo"],
            datos["nombre"],
            datos["horas"],
            datos["duracion"],
            datos["precio_participante"],
            datos.get("vigente", 1),
            registro_id,
        ),
    )


def eliminar_curso(registro_id):
    return _ejecutar_admin(
        "DELETE FROM cursos WHERE id = ?",
        (registro_id,),
    )


# ---------------- CONVOCATORIAS ----------------

def crear_convocatoria(datos):
    return _ejecutar_admin(
        """
        INSERT INTO convocatorias (
            curso_id, fecha_inicio, modalidad,
            cupos_totales, cupos_disponibles, estado
        )
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            datos["curso_id"],
            datos["fecha_inicio"],
            datos["modalidad"],
            datos["cupos_totales"],
            datos["cupos_disponibles"],
            datos["estado"],
        ),
        True,
    )


def actualizar_convocatoria(registro_id, datos):
    return _ejecutar_admin(
        """
        UPDATE convocatorias
        SET curso_id = ?,
            fecha_inicio = ?,
            modalidad = ?,
            cupos_totales = ?,
            cupos_disponibles = ?,
            estado = ?
        WHERE id = ?
        """,
        (
            datos["curso_id"],
            datos["fecha_inicio"],
            datos["modalidad"],
            datos["cupos_totales"],
            datos["cupos_disponibles"],
            datos["estado"],
            registro_id,
        ),
    )


def eliminar_convocatoria(registro_id):
    return _ejecutar_admin(
        "DELETE FROM convocatorias WHERE id = ?",
        (registro_id,),
    )