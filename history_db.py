
import json
import sqlite3
from datetime import datetime, timezone

import db

_INITIALIZED_PATHS = set()


def _ahora():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _asegurar_tablas(conn):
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


def _conectar():
    db.asegurar_db()
    ruta = str(db.DB_PATH)
    if not db.DB_PATH.exists():
        db.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        _INITIALIZED_PATHS.discard(ruta)

    conn = sqlite3.connect(ruta, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    if ruta not in _INITIALIZED_PATHS:
        _asegurar_tablas(conn)
        _INITIALIZED_PATHS.add(ruta)

    return conn


def inicializar():
    with _conectar():
        pass


def crear_conversacion(agente, foundry_id, titulo):
    ahora = _ahora()
    titulo = (titulo or "Nueva conversación").strip()[:100]

    with _conectar() as conn:
        cursor = conn.execute("""
            INSERT INTO conversaciones (
                agente,
                foundry_conversation_id,
                titulo,
                creada_en,
                actualizada_en
            )
            VALUES (?, ?, ?, ?, ?)
        """, (agente, foundry_id, titulo, ahora, ahora))

        return cursor.lastrowid


def obtener_conversacion(conversacion_id):
    with _conectar() as conn:
        return conn.execute("""
            SELECT *
            FROM conversaciones
            WHERE id = ?
        """, (conversacion_id,)).fetchone()


def listar_conversaciones(agente):
    with _conectar() as conn:
        rows = conn.execute("""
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
            GROUP BY c.id
            ORDER BY c.actualizada_en DESC
            LIMIT 100
        """, (agente,)).fetchall()

        return [dict(row) for row in rows]


def guardar_mensaje(conversacion_id, tipo, contenido, herramientas=None):
    if tipo not in ("user", "bot"):
        raise ValueError("Tipo de mensaje no válido")

    ahora = _ahora()
    herramientas_json = json.dumps(
        herramientas or [],
        ensure_ascii=False
    )

    with _conectar() as conn:
        conn.execute("""
            INSERT INTO mensajes (
                conversacion_id,
                tipo,
                contenido,
                herramientas,
                creado_en
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            conversacion_id,
            tipo,
            contenido,
            herramientas_json,
            ahora
        ))

        conn.execute("""
            UPDATE conversaciones
            SET actualizada_en = ?
            WHERE id = ?
        """, (ahora, conversacion_id))


def recuperar_conversacion(conversacion_id):
    with _conectar() as conn:
        conversacion = conn.execute("""
            SELECT
                id,
                agente,
                titulo,
                creada_en,
                actualizada_en
            FROM conversaciones
            WHERE id = ?
        """, (conversacion_id,)).fetchone()

        if not conversacion:
            return None

        mensajes = conn.execute("""
            SELECT
                id,
                tipo,
                contenido,
                herramientas,
                creado_en
            FROM mensajes
            WHERE conversacion_id = ?
            ORDER BY id ASC
        """, (conversacion_id,)).fetchall()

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


def eliminar_conversacion(conversacion_id):
    with _conectar() as conn:
        cursor = conn.execute("""
            DELETE FROM conversaciones
            WHERE id = ?
        """, (conversacion_id,))

        return cursor.rowcount > 0


# Crear las tablas al importar el módulo.
inicializar()
