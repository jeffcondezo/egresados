"""Conexión a SQL Server (solo lectura) vía pyodbc."""

from __future__ import annotations

import os
from typing import Any, List, Optional, Sequence, Tuple

import pyodbc

Row = Tuple[Any, ...]

# ---------------------------------------------------------------------------
# CONEXIÓN SQL SERVER
#
# Local: dejar activo el bloque LOCAL (autenticación Windows).
# Producción: comentar el bloque LOCAL y descomentar el bloque PRODUCCIÓN.
#
# Alternativa en servidor (recomendada): definir variables de entorno y no
# editar este archivo:
#   SQLSERVER_HOST, SQLSERVER_DATABASE, SQLSERVER_USER, SQLSERVER_PASSWORD
# Las variables de entorno tienen prioridad sobre los valores de abajo.
# ---------------------------------------------------------------------------

# --- LOCAL (Windows Auth) ---
SQLSERVER_HOST = 'localhost'
SQLSERVER_DATABASE = 'egresados'
SQLSERVER_USER = ''
SQLSERVER_PASSWORD = ''

# --- PRODUCCIÓN (SQL Auth) — comentar bloque LOCAL y descomentar esto ---
# SQLSERVER_HOST = 'tu-servidor-sql'
# SQLSERVER_DATABASE = 'egresados'
# SQLSERVER_USER = 'tu_usuario'
# SQLSERVER_PASSWORD = 'tu_contraseña'


# ---------------------------------------------------------------------------
# TABLAS Y VISTAS SQL SERVER
#
# Todos los objetos (tablas/vistas) que consulta el sistema están aquí.
# Si en producción cambian los nombres o el esquema, ajustar SOLO en esta
# sección; las consultas de la app los toman desde estas constantes.
#
# Nota: en local, ALUMNOS_UNHEVAL y CURSO_ALUMNO son vistas creadas por
# importar_basededatos2_vistas_sqlserver.py sobre tablas src_*.
# ---------------------------------------------------------------------------

# --- LOCAL ---
SQLSERVER_SCHEMA = 'dbo'
TBL_PERSONA = 'Persona'
TBL_ALUMNOS_UNHEVAL = 'alumnos_unheval'   # vista en local
TBL_SITUA_ALUM = 'Situa_Alum'
TBL_ESCUELA = 'Escuela'
TBL_FACULTAD = 'Facultad'
TBL_CURSO_ALUMNO = 'curso_alumno'         # vista en local

# --- PRODUCCIÓN — comentar bloque LOCAL y descomentar/ajustar esto ---
# SQLSERVER_SCHEMA = 'dbo'
# TBL_PERSONA = 'Persona'
# TBL_ALUMNOS_UNHEVAL = 'alumnos_unheval'
# TBL_SITUA_ALUM = 'Situa_Alum'
# TBL_ESCUELA = 'Escuela'
# TBL_FACULTAD = 'Facultad'
# TBL_CURSO_ALUMNO = 'curso_alumno'


def sql_object(name: str, schema: Optional[str] = None) -> str:
    """Devuelve el nombre calificado por esquema, p.ej. 'dbo.Persona'."""
    return f"{schema or SQLSERVER_SCHEMA}.{name}"


def sqlserver_settings() -> dict:
    return {
        'host': os.environ.get('SQLSERVER_HOST', SQLSERVER_HOST),
        'database': os.environ.get('SQLSERVER_DATABASE', SQLSERVER_DATABASE),
        'driver': os.environ.get('SQLSERVER_DRIVER', 'ODBC Driver 17 for SQL Server'),
        'timeout': int(os.environ.get('SQLSERVER_TIMEOUT', '10')),
    }


def _sql_auth_credentials() -> tuple[str, str]:
    user = os.environ.get('SQLSERVER_USER', SQLSERVER_USER).strip()
    password = os.environ.get('SQLSERVER_PASSWORD', SQLSERVER_PASSWORD)
    return user, password


def build_connection_string(database: Optional[str] = None) -> str:
    cfg = sqlserver_settings()
    db = database or cfg['database']
    user, password = _sql_auth_credentials()

    parts = [
        f"DRIVER={{{cfg['driver']}}};",
        f"SERVER={cfg['host']};",
        f"DATABASE={db};",
    ]
    if user:
        # Producción: usuario y contraseña de SQL Server.
        parts.append(f"UID={user};PWD={password};")
    else:
        # Local: autenticación integrada de Windows.
        parts.append("Trusted_Connection=yes;")
    parts.append("TrustServerCertificate=yes;")
    return ''.join(parts)


def get_sqlserver_connection():
    cfg = sqlserver_settings()
    return pyodbc.connect(build_connection_string(), timeout=cfg['timeout'])


def fetch_all(query: str, params: Sequence[Any] = ()) -> List[Row]:
    conn = get_sqlserver_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(query, params)
        return list(cursor.fetchall())
    finally:
        conn.close()


def fetch_one(query: str, params: Sequence[Any] = ()) -> Optional[Row]:
    rows = fetch_all(query, params)
    return rows[0] if rows else None
