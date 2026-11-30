#!/usr/bin/env python3
"""
Importa grado.xlsx a la tabla dbo.grado en SQL Server (Windows Auth local).

Actividad independiente del proyecto Django (mismo estilo que
importar_basededatos_sqlserver.py). En producción la tabla se llamará igual:
dbo.grado.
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
EXCEL_PATH = BASE_DIR / 'grado.xlsx'

SQL_SERVER = r'localhost'
SQL_DATABASE = 'egresados'
ODBC_DRIVER = 'ODBC Driver 17 for SQL Server'

SCHEMA = 'dbo'
TABLE = 'grado'
DROP_EXISTING_TABLE = True
BATCH_SIZE = 500
# ---------------------


def build_connection_string(database: str) -> str:
    return (
        f'DRIVER={{{ODBC_DRIVER}}};'
        f'SERVER={SQL_SERVER};'
        f'DATABASE={database};'
        f'Trusted_Connection=yes;'
        f'TrustServerCertificate=yes;'
    )


def sanitize_identifier(name: str) -> str:
    text = (name or '').strip()
    text = re.sub(r'[^\w]', '_', text, flags=re.UNICODE)
    text = re.sub(r'_+', '_', text).strip('_')
    if not text:
        text = 'col'
    if text[0].isdigit():
        text = f'col_{text}'
    return text[:128]


def sanitize_column_names(headers: Sequence[Any]) -> List[str]:
    used: set[str] = set()
    result: List[str] = []
    for idx, raw in enumerate(headers, start=1):
        if raw is None or str(raw).strip() == '':
            base = f'Col_{idx}'
        else:
            base = sanitize_identifier(str(raw))
        name = base
        suffix = 1
        while name.lower() in used:
            suffix += 1
            name = f'{base}_{suffix}'
        used.add(name.lower())
        result.append(name)
    return result


def normalize_cell(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if text.upper() == 'NULL' or text == '':
            return None
        return text
    return value


def infer_sql_type(values: Iterable[Any]) -> str:
    has_text = False
    has_int = False
    has_float = False
    has_bool = False
    has_date = False
    max_len = 0

    for value in values:
        value = normalize_cell(value)
        if value is None:
            continue
        if isinstance(value, bool):
            has_bool = True
        elif isinstance(value, int):
            has_int = True
        elif isinstance(value, float):
            # Excel suele traer enteros como float (p.ej. 1.0).
            if value.is_integer():
                has_int = True
            else:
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
        return f'NVARCHAR({size})'
    if has_text:
        size = min(max(max_len, 50), 4000)
        return f'NVARCHAR({size})'
    if has_date:
        return 'DATETIME2'
    if has_float:
        return 'FLOAT'
    if has_int:
        return 'BIGINT'
    if has_bool:
        return 'BIT'
    return 'NVARCHAR(255)'


def coerce_for_insert(value: Any, sql_type: str) -> Any:
    value = normalize_cell(value)
    if value is None:
        return None
    base = sql_type.upper().split('(')[0].strip()
    if base.startswith('NVARCHAR'):
        if isinstance(value, (datetime, date)):
            return value.isoformat(sep=' ', timespec='seconds')
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return str(value)
    if base == 'DATETIME2':
        if isinstance(value, datetime):
            return value
        if isinstance(value, date):
            return datetime(value.year, value.month, value.day)
        return value
    if base == 'BIGINT':
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, int):
            return value
        try:
            return int(str(value).strip())
        except (TypeError, ValueError):
            return None
    if base == 'FLOAT':
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
    if base == 'BIT':
        return 1 if bool(value) else 0
    return value


def qident(*parts: str) -> str:
    return '.'.join(f'[{p}]' for p in parts)


def create_table(
    cursor: pyodbc.Cursor,
    columns: Sequence[str],
    sql_types: Sequence[str],
) -> None:
    cursor.execute(
        "IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = ?) "
        f"EXEC('CREATE SCHEMA [{SCHEMA}]')",
        SCHEMA,
    )
    if DROP_EXISTING_TABLE:
        cursor.execute(
            f"IF OBJECT_ID(N'{SCHEMA}.{TABLE}', N'U') IS NOT NULL "
            f'DROP TABLE {qident(SCHEMA, TABLE)}'
        )
    cols_sql = ', '.join(
        f'[{col}] {sql_type} NULL' for col, sql_type in zip(columns, sql_types)
    )
    cursor.execute(f'CREATE TABLE {qident(SCHEMA, TABLE)} ({cols_sql})')


def insert_rows(
    cursor: pyodbc.Cursor,
    columns: Sequence[str],
    sql_types: Sequence[str],
    rows: Sequence[Sequence[Any]],
) -> int:
    if not rows:
        return 0
    placeholders = ', '.join('?' for _ in columns)
    col_list = ', '.join(f'[{c}]' for c in columns)
    sql = f'INSERT INTO {qident(SCHEMA, TABLE)} ({col_list}) VALUES ({placeholders})'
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


def load_excel_rows() -> Tuple[List[str], List[List[Any]]]:
    workbook = openpyxl.load_workbook(EXCEL_PATH, read_only=True, data_only=True)
    try:
        sheet = workbook[workbook.sheetnames[0]]
        rows_iter = sheet.iter_rows(values_only=True)
        header = next(rows_iter, None)
        if not header:
            raise SystemExit('grado.xlsx: hoja vacía.')
        columns = sanitize_column_names(header)
        width = len(columns)
        data_rows: List[List[Any]] = []
        for row in rows_iter:
            if not row or not any(cell is not None for cell in row):
                continue
            values = list(row[:width])
            if len(values) < width:
                values.extend([None] * (width - len(values)))
            data_rows.append(values)
        return columns, data_rows
    finally:
        workbook.close()


def main() -> int:
    if not EXCEL_PATH.exists():
        print(f'No se encontró el archivo: {EXCEL_PATH}')
        return 1

    print(f'Conectando a SQL Server ({SQL_SERVER}) / base: {SQL_DATABASE}')
    print(f'Leyendo Excel: {EXCEL_PATH}')
    columns, data_rows = load_excel_rows()
    if not data_rows:
        print('Sin filas de datos.')
        return 1

    sql_types = [infer_sql_type(col_values) for col_values in zip(*data_rows)]
    print(f'Columnas: {len(columns)} | Filas: {len(data_rows)}')

    conn = pyodbc.connect(build_connection_string(SQL_DATABASE), autocommit=False)
    try:
        cursor = conn.cursor()
        create_table(cursor, columns, sql_types)
        inserted = insert_rows(cursor, columns, sql_types, data_rows)
        conn.commit()
        print(f'OK -> {SCHEMA}.{TABLE}: {inserted} filas insertadas.')
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return 0


if __name__ == '__main__':
    sys.exit(main())
