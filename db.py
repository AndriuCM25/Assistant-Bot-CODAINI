"""Acceso de lectura y administración de la base de datos CODAINI (SQLite y PostgreSQL)."""

import json
import os
import shutil
import sqlite3
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

_BUNDLED_DB = Path(__file__).resolve().parent / "data" / "codaini.db"
_VERCEL_TMP_DB = Path(os.getenv("TMPDIR", "/tmp")) / "codaini.db"
_AZURE_PERSISTENT_DB = Path("/home/data/codaini.db")

_PG_INITIALIZED_DSNS = set()
_SQLITE_CONSULTAS_READY = set()


def pg_dsn():
    """Devuelve la URL de PostgreSQL si está configurada (Neon / Vercel Postgres)."""
    dsn = (
        os.getenv("DATABASE_URL")
        or os.getenv("POSTGRES_URL")
        or os.getenv("STORAGE_DATABASE_URL")
        or os.getenv("STORAGE_POSTGRES_URL")
        or ""
    ).strip()
    if dsn.startswith("postgres://"):
        dsn = "postgresql://" + dsn[len("postgres://"):]
    return dsn


def usar_postgres():
    return bool(pg_dsn())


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
    if usar_postgres():
        return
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
        + palabra.replace("!", "!!").replace("%", "!%").replace("_", "!_")
        + "%"
        for palabra in palabras
    ]


def _norm_expr(campo):
    if usar_postgres():
        return f"TRANSLATE(LOWER({campo}), 'áéíóúüñàèìòù', 'aeiouunaeiou')"
    return f"norm({campo})"


def _filtro_texto(campos, texto, params):
    """Agrega filtros parametrizados para cada palabra."""
    sql = ""

    for patron in _patrones(texto):
        sql += (
            " AND ("
            + " OR ".join(
                f"{_norm_expr(campo)} LIKE ? ESCAPE '!'" for campo in campos
            )
            + ")"
        )
        params.extend([patron] * len(campos))

    return sql


def _pg_sql(sql):
    return sql.replace("?", "%s")


def _pg_asegurar_esquema(dsn):
    if dsn in _PG_INITIALIZED_DSNS:
        return

    import psycopg
    from psycopg.rows import dict_row

    try:
        with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10) as con:
            con.execute("""
                CREATE TABLE IF NOT EXISTS servicios (
                    id SERIAL PRIMARY KEY,
                    codigo TEXT NOT NULL UNIQUE,
                    nombre TEXT NOT NULL,
                    categoria TEXT NOT NULL CHECK (categoria IN ('software','videojuegos','soporte','hosting','capacitacion')),
                    precio_min DOUBLE PRECISION NOT NULL CHECK (precio_min >= 0),
                    precio_max DOUBLE PRECISION NOT NULL CHECK (precio_max >= precio_min),
                    unidad TEXT NOT NULL,
                    plazo TEXT NOT NULL,
                    vigente INTEGER NOT NULL DEFAULT 1 CHECK (vigente IN (0,1)),
                    actualizado_en TEXT NOT NULL
                )
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS cursos (
                    id SERIAL PRIMARY KEY,
                    codigo TEXT NOT NULL UNIQUE,
                    nombre TEXT NOT NULL,
                    horas INTEGER NOT NULL CHECK (horas > 0),
                    duracion TEXT NOT NULL,
                    precio_participante DOUBLE PRECISION NOT NULL CHECK (precio_participante >= 0),
                    vigente INTEGER NOT NULL DEFAULT 1 CHECK (vigente IN (0,1))
                )
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS convocatorias (
                    id SERIAL PRIMARY KEY,
                    curso_id INTEGER NOT NULL REFERENCES cursos(id),
                    fecha_inicio TEXT NOT NULL,
                    modalidad TEXT NOT NULL CHECK (modalidad IN ('presencial','virtual')),
                    cupos_totales INTEGER NOT NULL CHECK (cupos_totales > 0),
                    cupos_disponibles INTEGER NOT NULL CHECK (cupos_disponibles >= 0 AND cupos_disponibles <= cupos_totales),
                    estado TEXT NOT NULL CHECK (estado IN ('abierta','llena','cerrada'))
                )
            """)
            con.execute("""
                CREATE INDEX IF NOT EXISTS idx_convocatorias_curso
                    ON convocatorias(curso_id)
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS consultas_agente (
                    id SERIAL PRIMARY KEY,
                    hora TEXT NOT NULL,
                    funcion TEXT NOT NULL,
                    argumentos TEXT NOT NULL DEFAULT '{}',
                    filas INTEGER NOT NULL DEFAULT 0,
                    estado TEXT NOT NULL
                )
            """)

            n_srv = con.execute("SELECT COUNT(*) AS n FROM servicios").fetchone()["n"]
            n_cur = con.execute("SELECT COUNT(*) AS n FROM cursos").fetchone()["n"]

            if n_srv == 0 and n_cur == 0 and _BUNDLED_DB.exists():
                _pg_sembrar_desde_sqlite(con)

        _PG_INITIALIZED_DSNS.add(dsn)

    except Exception as error:
        raise BaseNoDisponible(str(error)) from error


def _pg_sembrar_desde_sqlite(pg_con):
    src = sqlite3.connect(f"{_BUNDLED_DB.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
    src.row_factory = sqlite3.Row
    try:
        for row in src.execute("SELECT * FROM servicios ORDER BY id"):
            pg_con.execute(
                """
                INSERT INTO servicios (
                    id, codigo, nombre, categoria, precio_min, precio_max,
                    unidad, plazo, vigente, actualizado_en
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (codigo) DO NOTHING
                """,
                (
                    row["id"], row["codigo"], row["nombre"], row["categoria"],
                    row["precio_min"], row["precio_max"], row["unidad"],
                    row["plazo"], row["vigente"], row["actualizado_en"],
                ),
            )

        for row in src.execute("SELECT * FROM cursos ORDER BY id"):
            pg_con.execute(
                """
                INSERT INTO cursos (
                    id, codigo, nombre, horas, duracion, precio_participante, vigente
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (codigo) DO NOTHING
                """,
                (
                    row["id"], row["codigo"], row["nombre"], row["horas"],
                    row["duracion"], row["precio_participante"], row["vigente"],
                ),
            )

        for row in src.execute("SELECT * FROM convocatorias ORDER BY id"):
            pg_con.execute(
                """
                INSERT INTO convocatorias (
                    id, curso_id, fecha_inicio, modalidad,
                    cupos_totales, cupos_disponibles, estado
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (
                    row["id"], row["curso_id"], row["fecha_inicio"], row["modalidad"],
                    row["cupos_totales"], row["cupos_disponibles"], row["estado"],
                ),
            )

        for tabla in ("servicios", "cursos", "convocatorias"):
            pg_con.execute(
                f"SELECT setval(pg_get_serial_sequence('{tabla}', 'id'), "
                f"COALESCE((SELECT MAX(id) FROM {tabla}), 1), true)"
            )
    finally:
        src.close()


def _pg_conectar(readonly=False):
    dsn = pg_dsn()
    if not dsn:
        raise BaseNoDisponible("No hay cadena de conexión PostgreSQL")

    _pg_asegurar_esquema(dsn)

    import psycopg
    from psycopg.rows import dict_row

    try:
        con = psycopg.connect(dsn, row_factory=dict_row, connect_timeout=10)
        if readonly:
            con.read_only = True
        return con
    except Exception as error:
        raise BaseNoDisponible(str(error)) from error


def _conectar():
    """Conexión estrictamente de solo lectura para consultas del agente en SQLite."""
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


def _consultar_filas(sql, params=()):
    if usar_postgres():
        con = _pg_conectar(readonly=True)
        try:
            with con:
                return [dict(fila) for fila in con.execute(_pg_sql(sql), params)]
        except Exception as error:
            raise BaseNoDisponible(str(error)) from error
        finally:
            con.close()

    con = _conectar()
    try:
        return [dict(fila) for fila in con.execute(sql, params)]
    except sqlite3.Error as error:
        raise BaseNoDisponible(str(error)) from error
    finally:
        con.close()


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

    return _consultar_filas(sql, params)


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

    filas = _consultar_filas(sql, params)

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
    servicios = _consultar_filas("SELECT * FROM servicios ORDER BY id")
    cursos = _consultar_filas("SELECT * FROM cursos ORDER BY id")
    convocatorias = _consultar_filas(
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

    return {
        "servicios": servicios,
        "cursos": cursos,
        "convocatorias": convocatorias,
    }


# ============================================================
# BITÁCORA PERSISTENTE DE CONSULTAS DEL AGENTE
# ============================================================

def _asegurar_tabla_consultas_sqlite(con):
    ruta = str(DB_PATH)
    if ruta not in _SQLITE_CONSULTAS_READY:
        con.execute("""
            CREATE TABLE IF NOT EXISTS consultas_agente (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                hora TEXT NOT NULL,
                funcion TEXT NOT NULL,
                argumentos TEXT NOT NULL DEFAULT '{}',
                filas INTEGER NOT NULL DEFAULT 0,
                estado TEXT NOT NULL
            )
        """)
        _SQLITE_CONSULTAS_READY.add(ruta)


def registrar_consulta(hora, funcion, argumentos, filas, estado):
    """Guarda en BD la invocación a herramienta del agente (si la BD está disponible)."""
    args_json = json.dumps(argumentos or {}, ensure_ascii=False)

    if usar_postgres():
        con = _pg_conectar()
        try:
            with con:
                con.execute(
                    """
                    INSERT INTO consultas_agente (hora, funcion, argumentos, filas, estado)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (hora, funcion, args_json, filas, estado),
                )
        finally:
            con.close()
        return

    asegurar_db()
    if not DB_PATH.exists():
        return

    con = sqlite3.connect(DB_PATH, timeout=5)
    try:
        _asegurar_tabla_consultas_sqlite(con)
        con.execute(
            """
            INSERT INTO consultas_agente (hora, funcion, argumentos, filas, estado)
            VALUES (?, ?, ?, ?, ?)
            """,
            (hora, funcion, args_json, filas, estado),
        )
        con.commit()
    finally:
        con.close()


def listar_consultas(limite=50):
    """Devuelve las últimas consultas del agente persistidas en BD, o None si no hay tabla/BD."""
    if usar_postgres():
        filas = _consultar_filas(
            "SELECT hora, funcion, argumentos, filas, estado "
            "FROM consultas_agente ORDER BY id DESC LIMIT ?",
            (limite,),
        )
    else:
        asegurar_db()
        if not DB_PATH.exists():
            return None

        con = _conectar()
        try:
            existe = con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='consultas_agente'"
            ).fetchone()
            if not existe:
                return None
            filas = [
                dict(fila)
                for fila in con.execute(
                    "SELECT hora, funcion, argumentos, filas, estado "
                    "FROM consultas_agente ORDER BY id DESC LIMIT ?",
                    (limite,),
                )
            ]
        finally:
            con.close()

    resultado = []
    for fila in filas:
        item = dict(fila)
        try:
            item["argumentos"] = json.loads(item.get("argumentos") or "{}")
        except (ValueError, TypeError):
            item["argumentos"] = {}
        resultado.append(item)
    return resultado


# ============================================================
# ADMINISTRACIÓN CRUD
# Estas funciones se usan desde las rutas protegidas de app.py.
# Las consultas de Foundry continúan utilizando lectura restringida.
# ============================================================

def _conectar_admin():
    """Conexión de escritura para operaciones administrativas en SQLite."""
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
    """Ejecuta una operación CRUD y controla errores de SQLite o PostgreSQL."""
    if usar_postgres():
        import psycopg

        con = _pg_conectar()
        try:
            with con:
                query = _pg_sql(sql)
                if devolver_id:
                    query = query.rstrip().rstrip(";") + " RETURNING id"
                    fila = con.execute(query, params).fetchone()
                    return fila["id"] if fila else None
                cursor = con.execute(query, params)
                return cursor.rowcount
        except psycopg.IntegrityError as error:
            raise ValueError(
                "No se pudo guardar. Verifica que el código sea único "
                "y que los registros relacionados existan."
            ) from error
        except psycopg.Error as error:
            raise BaseNoDisponible(str(error)) from error
        finally:
            con.close()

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


def _ahora_sql():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


# ---------------- SERVICIOS ----------------

def crear_servicio(datos):
    return _ejecutar_admin(
        """
        INSERT INTO servicios (
            codigo, nombre, categoria, precio_min, precio_max,
            unidad, plazo, vigente, actualizado_en
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            _ahora_sql(),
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
            actualizado_en = ?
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
            _ahora_sql(),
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
