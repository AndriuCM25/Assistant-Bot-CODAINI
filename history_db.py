"""Persistencia del historial de conversaciones en SQLite o PostgreSQL."""

import json
import sqlite3
from datetime import datetime, timezone

import db

_INITIALIZED_PATHS = set()
_PG_HISTORY_DSNS = set()


def _ahora():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _asegurar_tablas_sqlite(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS conversaciones (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agente TEXT NOT NULL,
            foundry_conversation_id TEXT NOT NULL,
            titulo TEXT NOT NULL DEFAULT 'Nueva conversación',
            creada_en TEXT NOT NULL,
            actualizada_en TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS mensajes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversacion_id INTEGER NOT NULL,
            tipo TEXT NOT NULL CHECK(tipo IN ('user', 'bot')),
            contenido TEXT NOT NULL,
            herramientas TEXT NOT NULL DEFAULT '[]',
            creado_en TEXT NOT NULL,
            FOREIGN KEY (conversacion_id)
                REFERENCES conversaciones(id)
                ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_conversaciones_agente
            ON conversaciones(agente, actualizada_en);

        CREATE INDEX IF NOT EXISTS idx_mensajes_conversacion
            ON mensajes(conversacion_id, id);
    """)


def _asegurar_tablas_pg(conn, dsn):
    if dsn in _PG_HISTORY_DSNS:
        return
    conn.execute("""
        CREATE TABLE IF NOT EXISTS conversaciones (
            id SERIAL PRIMARY KEY,
            agente TEXT NOT NULL,
            foundry_conversation_id TEXT NOT NULL,
            titulo TEXT NOT NULL DEFAULT 'Nueva conversación',
            creada_en TEXT NOT NULL,
            actualizada_en TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS mensajes (
            id SERIAL PRIMARY KEY,
            conversacion_id INTEGER NOT NULL REFERENCES conversaciones(id) ON DELETE CASCADE,
            tipo TEXT NOT NULL CHECK(tipo IN ('user', 'bot')),
            contenido TEXT NOT NULL,
            herramientas TEXT NOT NULL DEFAULT '[]',
            creado_en TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_conversaciones_agente
            ON conversaciones(agente, actualizada_en)
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_mensajes_conversacion
            ON mensajes(conversacion_id, id)
    """)
    _PG_HISTORY_DSNS.add(dsn)


def _conectar():
    if db.usar_postgres():
        dsn = db.pg_dsn()
        conn = db._pg_conectar()
        _asegurar_tablas_pg(conn, dsn)
        return conn

    db.asegurar_db()
    ruta = str(db.DB_PATH)
    if not db.DB_PATH.exists():
        db.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        _INITIALIZED_PATHS.discard(ruta)

    conn = sqlite3.connect(ruta, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    if ruta not in _INITIALIZED_PATHS:
        _asegurar_tablas_sqlite(conn)
        _INITIALIZED_PATHS.add(ruta)

    return conn


def _sql(query):
    return query.replace("?", "%s") if db.usar_postgres() else query


def inicializar():
    conn = _conectar()
    try:
        with conn:
            pass
    finally:
        conn.close()


def crear_conversacion(agente, foundry_id, titulo):
    ahora = _ahora()
    titulo = (titulo or "Nueva conversación").strip()[:100]

    conn = _conectar()
    try:
        with conn:
            if db.usar_postgres():
                row = conn.execute(
                    """
                    INSERT INTO conversaciones (
                        agente,
                        foundry_conversation_id,
                        titulo,
                        creada_en,
                        actualizada_en
                    )
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (agente, foundry_id, titulo, ahora, ahora),
                ).fetchone()
                return row["id"]

            cursor = conn.execute(
                """
                INSERT INTO conversaciones (
                    agente,
                    foundry_conversation_id,
                    titulo,
                    creada_en,
                    actualizada_en
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (agente, foundry_id, titulo, ahora, ahora),
            )
            return cursor.lastrowid
    finally:
        conn.close()


def obtener_conversacion(conversacion_id):
    conn = _conectar()
    try:
        with conn:
            row = conn.execute(
                _sql("SELECT * FROM conversaciones WHERE id = ?"),
                (conversacion_id,),
            ).fetchone()
            return dict(row) if row else None
    finally:
        conn.close()


def listar_conversaciones(agente):
    conn = _conectar()
    try:
        with conn:
            rows = conn.execute(
                _sql("""
                    SELECT
                        c.id,
                        c.agente,
                        c.titulo,
                        c.creada_en,
                        c.actualizada_en,
                        COUNT(m.id) AS total_mensajes
                    FROM conversaciones c
                    LEFT JOIN mensajes m
                        ON m.conversacion_id = c.id
                    WHERE c.agente = ?
                    GROUP BY c.id, c.agente, c.titulo, c.creada_en, c.actualizada_en
                    ORDER BY c.actualizada_en DESC
                    LIMIT 100
                """),
                (agente,),
            ).fetchall()
            return [dict(row) for row in rows]
    finally:
        conn.close()


def guardar_mensaje(conversacion_id, tipo, contenido, herramientas=None):
    if tipo not in ("user", "bot"):
        raise ValueError("Tipo de mensaje no válido")

    ahora = _ahora()
    herramientas_json = json.dumps(herramientas or [], ensure_ascii=False)

    conn = _conectar()
    try:
        with conn:
            conn.execute(
                _sql("""
                    INSERT INTO mensajes (
                        conversacion_id,
                        tipo,
                        contenido,
                        herramientas,
                        creado_en
                    )
                    VALUES (?, ?, ?, ?, ?)
                """),
                (conversacion_id, tipo, contenido, herramientas_json, ahora),
            )

            conn.execute(
                _sql("""
                    UPDATE conversaciones
                    SET actualizada_en = ?
                    WHERE id = ?
                """),
                (ahora, conversacion_id),
            )
    finally:
        conn.close()


def recuperar_conversacion(conversacion_id):
    conn = _conectar()
    try:
        with conn:
            conversacion = conn.execute(
                _sql("""
                    SELECT
                        id,
                        agente,
                        titulo,
                        creada_en,
                        actualizada_en
                    FROM conversaciones
                    WHERE id = ?
                """),
                (conversacion_id,),
            ).fetchone()

            if not conversacion:
                return None

            mensajes = conn.execute(
                _sql("""
                    SELECT
                        id,
                        tipo,
                        contenido,
                        herramientas,
                        creado_en
                    FROM mensajes
                    WHERE conversacion_id = ?
                    ORDER BY id ASC
                """),
                (conversacion_id,),
            ).fetchall()

            resultado = dict(conversacion)
            resultado["mensajes"] = []

            for mensaje in mensajes:
                item = dict(mensaje)
                try:
                    item["herramientas"] = json.loads(
                        item["herramientas"] or "[]"
                    )
                except (ValueError, TypeError):
                    item["herramientas"] = []
                resultado["mensajes"].append(item)

            return resultado
    finally:
        conn.close()


def eliminar_conversacion(conversacion_id):
    conn = _conectar()
    try:
        with conn:
            cursor = conn.execute(
                _sql("DELETE FROM conversaciones WHERE id = ?"),
                (conversacion_id,),
            )
            return cursor.rowcount > 0
    finally:
        conn.close()


def listar_panel():
    """Devuelve conversaciones y mensajes recientes para el panel de base de datos."""
    conn = _conectar()
    try:
        with conn:
            conversaciones = [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT
                        c.id,
                        c.agente,
                        c.titulo,
                        COUNT(m.id) AS total_mensajes,
                        c.creada_en,
                        c.actualizada_en
                    FROM conversaciones c
                    LEFT JOIN mensajes m
                        ON m.conversacion_id = c.id
                    GROUP BY c.id, c.agente, c.titulo, c.creada_en, c.actualizada_en
                    ORDER BY c.actualizada_en DESC
                    LIMIT 100
                    """
                ).fetchall()
            ]

            mensajes_rows = conn.execute(
                """
                SELECT
                    m.id,
                    m.conversacion_id,
                    c.agente,
                    m.tipo,
                    m.contenido,
                    m.herramientas,
                    m.creado_en
                FROM mensajes m
                JOIN conversaciones c
                    ON c.id = m.conversacion_id
                ORDER BY m.id DESC
                LIMIT 200
                """
            ).fetchall()

            mensajes = []
            for row in mensajes_rows:
                item = dict(row)
                try:
                    item["herramientas"] = json.loads(item["herramientas"] or "[]")
                except (ValueError, TypeError):
                    item["herramientas"] = []
                mensajes.append(item)

            return {
                "conversaciones": conversaciones,
                "mensajes": mensajes,
            }
    finally:
        conn.close()


# En SQLite local creamos las tablas al importar; en PostgreSQL se crean bajo demanda.
if not db.usar_postgres():
    inicializar()
