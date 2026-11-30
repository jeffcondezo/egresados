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
#SQLSERVER_HOST = '10.19.14.72'
#SQLSERVER_DATABASE = 'DB_UNHEVAL'
#SQLSERVER_USER = 'egresados2'
#SQLSERVER_PASSWORD = 'Egre*saDos2026'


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
TBL_GRADO = 'grado'                      # grados/títulos (importar_grado_sqlserver.py)

# --- PRODUCCIÓN — comentar bloque LOCAL y descomentar/ajustar esto ---
# SQLSERVER_SCHEMA = 'dbo'
# TBL_PERSONA = 'Persona'
# TBL_ALUMNOS_UNHEVAL = 'alumnos_unheval'
# TBL_SITUA_ALUM = 'Situa_Alum'
# TBL_ESCUELA = 'Escuela'
# TBL_FACULTAD = 'Facultad'
# TBL_CURSO_ALUMNO = 'curso_alumno'
# TBL_GRADO = 'grado'

# ---------------------------------------------------------------------------
# Leyenda Id_Grado (tabla grado)
# En SQL puede venir como 1, '1', '01', etc. Usar normalizar_id_grado().
# ---------------------------------------------------------------------------
ID_GRADO_SIN_ESTUDIOS = '00'
ID_GRADO_BACHILLER = '01'
ID_GRADO_TITULO = '02'
ID_GRADO_MAESTRIA = '03'
ID_GRADO_DOCTORADO = '04'
ID_GRADO_POST_DOCTORADO = '05'
ID_GRADO_SEGUNDA_ESPECIALIDAD = '06'

DESC_GRADO_POR_ID: dict[str, str] = {
    ID_GRADO_SIN_ESTUDIOS: 'SIN ESTUDIOS',
    ID_GRADO_BACHILLER: 'BACHILLER',
    ID_GRADO_TITULO: 'TITULO',
    ID_GRADO_MAESTRIA: 'MAESTRIA',
    ID_GRADO_DOCTORADO: 'DOCTORADO',
    ID_GRADO_POST_DOCTORADO: 'POST DOCTORADO',
    ID_GRADO_SEGUNDA_ESPECIALIDAD: 'SEGUNDA ESPECIALIDAD',
}


def normalizar_id_grado(value: Any) -> str:
    """Normaliza Id_Grado a 2 dígitos ('1'/'01'/1 -> '01')."""
    if value is None:
        return ''
    texto = str(value).strip()
    if not texto or texto.upper() == 'NULL':
        return ''
    try:
        return f'{int(float(texto)):02d}'
    except (TypeError, ValueError):
        return texto.zfill(2) if texto.isdigit() else texto


def desc_grado(value: Any) -> str:
    """Devuelve la descripción de Id_Grado o cadena vacía si no hay match."""
    return DESC_GRADO_POR_ID.get(normalizar_id_grado(value), '')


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
