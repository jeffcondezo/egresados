#!/usr/bin/env python3
"""
Importa basededatos2.xlsx a SQL Server creando tablas auxiliares y vistas.
- dbo.alumnos_unheval  -> tabla src_alumnos_unheval + vista alumnos_unheval
- dbo.curso_alumno     -> tabla src_curso_alumno + vista curso_alumno
Omite Hoja1 (duplica alumnos_unheval).
Actividad independiente del proyecto Django.
"""

from __future__ import annotations

import re
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Tuple

import openpyxl
import pyodbc

# --- Configuración ---
BASE_DIR = Path(__file__).resolve().parent
EXCEL_PATH = BASE_DIR / "basededatos2.xlsx"

SQL_SERVER = r"localhost"
SQL_DATABASE = "egresados"
ODBC_DRIVER = "ODBC Driver 17 for SQL Server"

# hoja Excel -> (tabla_fuente, vista)
VIEW_SHEETS: Dict[str, Tuple[str, str]] = {
    "dbo.alumnos_unheval": ("src_alumnos_unheval", "alumnos_unheval"),
    "dbo.curso_alumno": ("src_curso_alumno", "curso_alumno"),
}
SKIP_SHEETS = {"Hoja1"}
BATCH_SIZE = 500
# ---------------------


def build_connection_string(database: str) -> str:
    return (
        f"DRIVER={{{ODBC_DRIVER}}};"
        f"SERVER={SQL_SERVER};"
        f"DATABASE={database};"
        f"Trusted_Connection=yes;"
        f"TrustServerCertificate=yes;"
    )


def sanitize_identifier(name: str) -> str:
    text = (name or "").strip()
    text = re.sub(r"[^\w]", "_", text, flags=re.UNICODE)
    text = re.sub(r"_+", "_", text).strip("_")
    if not text:
        text = "col"
    if text[0].isdigit():
        text = f"col_{text}"
    return text[:128]


def sanitize_column_names(headers: Sequence[Any]) -> List[str]:
    used: set[str] = set()
    result: List[str] = []
    for idx, raw in enumerate(headers, start=1):
        if raw is None or str(raw).strip() == "":
            base = f"Col_{idx}"
        else:
            base = sanitize_identifier(str(raw))
        name = base
        suffix = 1
        while name.lower() in used:
            suffix += 1
            name = f"{base}_{suffix}"
        used.add(name.lower())
        result.append(name)
    return result


def look_like_bad_header(headers: Sequence[Any]) -> bool:
    if not headers:
        return True
    bad = 0
    for value in headers:
        if value is None:
            bad += 1
        elif isinstance(value, (int, float)) and value in (0, 1):
            bad += 1
        elif str(value).strip().upper() == "NULL":
            bad += 1
    return bad >= max(2, len(headers) // 2)


def infer_sql_type(values: Iterable[Any]) -> str:
    has_text = False
    has_int = False
    has_float = False
    has_bool = False
    has_date = False
    max_len = 0

    for value in values:
        if value is None or str(value).strip().upper() == "NULL":
            continue
        if isinstance(value, bool):
            has_bool = True
        elif isinstance(value, int):
            has_int = True
        elif isinstance(value, float):
            has_float = True
        elif isinstance(value, (datetime, date)):
            has_date = True
        elif isinstance(value, Decimal):
            has_float = True
        else:
            has_text = True
            max_len = max(max_len, len(str(value)))

    kinds = sum([has_text, has_int or has_float, has_date, has_bool])
    if kinds > 1:
        size = min(max(max_len, 100), 4000)
        return f"NVARCHAR({size})"

    if has_text:
        size = min(max(max_len, 50), 4000)
        return f"NVARCHAR({size})"
    if has_date:
        return "DATETIME2"
    if has_float:
        return "FLOAT"
    if has_int:
        return "BIGINT"
    if has_bool:
        return "BIT"
    return "NVARCHAR(255)"


def normalize_cell(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if text.upper() == "NULL" or text == "":
            return None
        return text
    return value


def coerce_for_insert(value: Any, sql_type: str) -> Any:
    value = normalize_cell(value)
    if value is None:
        return None
    base = sql_type.upper().split("(")[0].strip()
    if base.startswith("NVARCHAR"):
        if isinstance(value, (datetime, date)):
            return value.isoformat(sep=" ", timespec="seconds")
        return str(value)
    if base == "DATETIME2":
        if isinstance(value, datetime):
            return value
        if isinstance(value, date):
            return datetime(value.year, value.month, value.day)
        if isinstance(value, str):
            return value
    if base in {"BIGINT", "FLOAT", "BIT"}:
        if isinstance(value, (datetime, date)):
            return None
    return value


def qident(*parts: str) -> str:
    return ".".join(f"[{p}]" for p in parts)


def drop_view_if_exists(cursor: pyodbc.Cursor, schema: str, view_name: str) -> None:
    cursor.execute(
        f"IF OBJECT_ID(N'{schema}.{view_name}', N'V') IS NOT NULL "
        f"DROP VIEW {qident(schema, view_name)}"
    )


def drop_table_if_exists(cursor: pyodbc.Cursor, schema: str, table: str) -> None:
    cursor.execute(
        f"IF OBJECT_ID(N'{schema}.{table}', N'U') IS NOT NULL "
        f"DROP TABLE {qident(schema, table)}"
    )


def create_table(
    cursor: pyodbc.Cursor,
    schema: str,
    table: str,
    columns: Sequence[str],
    sql_types: Sequence[str],
) -> None:
    drop_table_if_exists(cursor, schema, table)
    cols_sql = ", ".join(
        f"[{col}] {sql_type} NULL" for col, sql_type in zip(columns, sql_types)
    )
    cursor.execute(f"CREATE TABLE {qident(schema, table)} ({cols_sql})")


def create_view(
    cursor: pyodbc.Cursor,
    schema: str,
    view_name: str,
    source_table: str,
) -> None:
    drop_view_if_exists(cursor, schema, view_name)
    # También eliminar tabla con el mismo nombre si existiera (conflicto)
    drop_table_if_exists(cursor, schema, view_name)
    cursor.execute(
        f"CREATE VIEW {qident(schema, view_name)} AS "
        f"SELECT * FROM {qident(schema, source_table)}"
    )


def insert_rows(
    cursor: pyodbc.Cursor,
    schema: str,
    table: str,
    columns: Sequence[str],
    sql_types: Sequence[str],
    rows: Sequence[Sequence[Any]],
) -> int:
    if not rows:
        return 0

    placeholders = ", ".join("?" for _ in columns)
    col_list = ", ".join(f"[{c}]" for c in columns)
    sql = f"INSERT INTO {qident(schema, table)} ({col_list}) VALUES ({placeholders})"

    total = 0
    batch: List[Sequence[Any]] = []
    for row in rows:
        batch.append(tuple(coerce_for_insert(v, sql_types[i]) for i, v in enumerate(row)))
        if len(batch) >= BATCH_SIZE:
            cursor.executemany(sql, batch)
            total += len(batch)
            batch.clear()
    if batch:
        cursor.executemany(sql, batch)
        total += len(batch)
    return total


def read_sheet_data(worksheet) -> Tuple[List[str], List[List[Any]]]:
    rows_iter = worksheet.iter_rows(values_only=True)
    first_row = next(rows_iter, None)
    if not first_row:
        return [], []

    if look_like_bad_header(first_row):
        columns = [f"Col_{i}" for i in range(1, len(first_row) + 1)]
        data_rows = [list(first_row)]
        for row in rows_iter:
            if row and any(cell is not None for cell in row):
                data_rows.append(list(row))
    else:
        columns = sanitize_column_names(first_row)
        data_rows = []
        for row in rows_iter:
            if row and any(cell is not None for cell in row):
                data_rows.append(list(row))

    width = len(columns)
    normalized: List[List[Any]] = []
    for row in data_rows:
        values = list(row[:width])
        if len(values) < width:
            values.extend([None] * (width - len(values)))
        normalized.append(values)
    return columns, normalized


def import_view_sheet(
    cursor: pyodbc.Cursor,
    sheet_name: str,
    worksheet,
    source_table: str,
    view_name: str,
    schema: str = "dbo",
) -> None:
    columns, rows = read_sheet_data(worksheet)
    if not columns or not rows:
        print(f"  - {sheet_name}: sin datos, omitida.")
        return

    sql_types = [infer_sql_type(col_values) for col_values in zip(*rows)]

    # Quitar vista/tabla destino antes de recrear fuente
    drop_view_if_exists(cursor, schema, view_name)
    drop_table_if_exists(cursor, schema, view_name)

    create_table(cursor, schema, source_table, columns, sql_types)
    inserted = insert_rows(cursor, schema, source_table, columns, sql_types, rows)
    create_view(cursor, schema, view_name, source_table)

    print(
        f"  - {sheet_name} -> {schema}.{source_table} ({inserted} filas) "
        f"+ vista {schema}.{view_name}"
    )


def main() -> int:
    if not EXCEL_PATH.exists():
        print(f"No se encontró el archivo: {EXCEL_PATH}")
        return 1

    print(f"Conectando a SQL Server ({SQL_SERVER}) / base: {SQL_DATABASE}")
    print(f"Leyendo Excel: {EXCEL_PATH}")

    workbook = openpyxl.load_workbook(EXCEL_PATH, read_only=True, data_only=True)
    conn = pyodbc.connect(build_connection_string(SQL_DATABASE), autocommit=False)
    try:
        cursor = conn.cursor()
        print("Importando hojas como tablas fuente + vistas:")
        for sheet_name in workbook.sheetnames:
            if sheet_name in SKIP_SHEETS:
                print(f"  - {sheet_name}: omitida (duplicado).")
                continue
            if sheet_name not in VIEW_SHEETS:
                print(f"  - {sheet_name}: no está en la lista de vistas, omitida.")
                continue
            source_table, view_name = VIEW_SHEETS[sheet_name]
            import_view_sheet(
                cursor,
                sheet_name,
                workbook[sheet_name],
                source_table,
                view_name,
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        workbook.close()
        conn.close()

    print("Importación de vistas completada.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
