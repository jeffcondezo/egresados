#!/usr/bin/env python3
"""
Importa cada hoja de basededatos.xlsx a tablas en SQL Server (Windows Auth).
Actividad independiente del proyecto Django.
"""

from __future__ import annotations

import re
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable, List, Sequence, Tuple

import openpyxl
import pyodbc

# --- Configuración ---
BASE_DIR = Path(__file__).resolve().parent
EXCEL_PATH = BASE_DIR / "basededatos.xlsx"

SQL_SERVER = r"localhost"
SQL_DATABASE = "egresados"
ODBC_DRIVER = "ODBC Driver 17 for SQL Server"

DROP_EXISTING_TABLES = True
SKIP_SHEETS: set[str] = set()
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


def parse_sheet_target(sheet_name: str) -> Tuple[str, str]:
    if "." in sheet_name:
        schema, table = sheet_name.split(".", 1)
    else:
        schema, table = "dbo", sheet_name
    return sanitize_identifier(schema), sanitize_identifier(table)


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


def looks_like_bad_header(headers: Sequence[Any]) -> bool:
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


def normalize_cell(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if text.upper() == "NULL" or text == "":
            return None
        return text
    return value


def qident(*parts: str) -> str:
    return ".".join(f"[{p}]" for p in parts)


def create_table(
    cursor: pyodbc.Cursor,
    schema: str,
    table: str,
    columns: Sequence[str],
    sql_types: Sequence[str],
) -> None:
    cursor.execute(
        f"IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = ?) EXEC('CREATE SCHEMA [{schema}]')",
        schema,
    )

    if DROP_EXISTING_TABLES:
        cursor.execute(
            f"IF OBJECT_ID(N'{schema}.{table}', N'U') IS NOT NULL DROP TABLE {qident(schema, table)}"
        )

    cols_sql = ", ".join(f"[{col}] {sql_type} NULL" for col, sql_type in zip(columns, sql_types))
    cursor.execute(f"CREATE TABLE {qident(schema, table)} ({cols_sql})")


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
        batch.append(
            tuple(coerce_for_insert(v, sql_types[i]) for i, v in enumerate(row))
        )
        if len(batch) >= BATCH_SIZE:
            cursor.executemany(sql, batch)
            total += len(batch)
            batch.clear()
    if batch:
        cursor.executemany(sql, batch)
        total += len(batch)
    return total


def import_sheet(
    cursor: pyodbc.Cursor,
    sheet_name: str,
    worksheet,
) -> None:
    schema, table = parse_sheet_target(sheet_name)
    rows_iter = worksheet.iter_rows(values_only=True)
    first_row = next(rows_iter, None)
    if not first_row:
        print(f"  - {sheet_name}: hoja vacía, omitida.")
        return

    if looks_like_bad_header(first_row):
        max_cols = len(first_row)
        columns = [f"Col_{i}" for i in range(1, max_cols + 1)]
        data_rows = [first_row]
        for row in rows_iter:
            if row and any(cell is not None for cell in row):
                data_rows.append(row)
        print(f"  - {sheet_name}: sin encabezado válido, usando Col_1..Col_{max_cols}")
    else:
        columns = sanitize_column_names(first_row)
        data_rows = []
        for row in rows_iter:
            if row and any(cell is not None for cell in row):
                data_rows.append(row)

    if not data_rows:
        print(f"  - {sheet_name}: sin filas de datos.")
        return

    width = len(columns)
    normalized_rows = []
    for row in data_rows:
        values = list(row[:width])
        if len(values) < width:
            values.extend([None] * (width - len(values)))
        normalized_rows.append(values)

    sql_types = [infer_sql_type(col_values) for col_values in zip(*normalized_rows)]

    create_table(cursor, schema, table, columns, sql_types)
    inserted = insert_rows(cursor, schema, table, columns, sql_types, normalized_rows)
    print(f"  - {sheet_name} -> {schema}.{table}: {inserted} filas")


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
        print("Importando hojas:")
        for sheet_name in workbook.sheetnames:
            if sheet_name in SKIP_SHEETS:
                print(f"  - {sheet_name}: omitida por configuración.")
                continue
            import_sheet(cursor, sheet_name, workbook[sheet_name])
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        workbook.close()
        conn.close()

    print("Importación completada.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
