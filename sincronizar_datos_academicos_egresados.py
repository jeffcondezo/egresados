#!/usr/bin/env python3
"""
Script temporal: actualiza datos académicos de egresados ya registrados en MySQL
consultando SQL Server (Persona + alumnos_unheval + Situa_Alum).

Uso:
    python sincronizar_datos_academicos_egresados.py
    python sincronizar_datos_academicos_egresados.py --dry-run
    python sincronizar_datos_academicos_egresados.py --dni 90000001
    python sincronizar_datos_academicos_egresados.py --solo-vacios

Eliminar este archivo cuando ya no se necesite.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import django

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'egresados.settings')
django.setup()

from maestro.egresado_sqlserver import (  # noqa: E402
    SQLServerLookupError,
    actualizar_datos_academicos_egresado,
    buscar_alumno_para_sincronizacion,
)
from maestro.models import Egresado  # noqa: E402


def _egresado_necesita_sync(egresado: Egresado) -> bool:
    return not (
        egresado.codigo
        and egresado.id_sit_alum
        and egresado.situacion_academica
        and egresado.tiempo_estudio
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description='Sincroniza datos académicos de egresados locales desde SQL Server.',
    )
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Solo muestra qué se actualizaría, sin guardar en MySQL.',
    )
    parser.add_argument(
        '--dni',
        metavar='DNI',
        help='Procesar un solo egresado por DNI.',
    )
    parser.add_argument(
        '--solo-vacios',
        action='store_true',
        help='Solo egresados sin código, situación o tiempo de estudio.',
    )
    parser.add_argument(
        '--actualizar-identidad',
        action='store_true',
        help='También actualiza apellidos y nombres si vienen de SQL Server.',
    )
    args = parser.parse_args()

    egresados = Egresado.objects.all().order_by('pk')
    if args.dni:
        egresados = egresados.filter(dni=args.dni.strip())
    if args.solo_vacios:
        egresados = [eg for eg in egresados if _egresado_necesita_sync(eg)]
    else:
        egresados = list(egresados)

    total = len(egresados)
    if not total:
        print('No hay egresados que procesar.')
        return 0

    print(f'Procesando {total} egresado(s)...')
    if args.dry_run:
        print('(modo dry-run: no se guardarán cambios)')

    actualizados = 0
    sin_match = 0
    sin_cambios = 0
    errores = 0

    for egresado in egresados:
        try:
            datos = buscar_alumno_para_sincronizacion(
                dni=egresado.dni,
                codigo=egresado.codigo,
            )
        except SQLServerLookupError as exc:
            errores += 1
            print(f'  ERROR {egresado.dni}: {exc}')
            continue

        if not datos:
            sin_match += 1
            print(f'  SIN MATCH {egresado.dni} ({egresado.nombre_completo})')
            continue

        if args.dry_run:
            codigo = datos.get('Codigo_Alumno', '')
            situacion = datos.get('Desc_Sit_Alum', datos.get('Id_Sit_Alum', ''))
            duracion = datos.get('Duracion', '')
            print(
                f'  ACTUALIZARÍA {egresado.dni}: '
                f'código={codigo}, situación={situacion}, duración={duracion}'
            )
            actualizados += 1
            continue

        campos = actualizar_datos_academicos_egresado(
            egresado,
            datos,
            actualizar_identidad=args.actualizar_identidad,
        )
        if campos:
            actualizados += 1
            print(f'  OK {egresado.dni}: {", ".join(campos)}')
        else:
            sin_cambios += 1

    print()
    print('Resumen:')
    print(f'  Total procesados: {total}')
    print(f'  Actualizados:     {actualizados}')
    print(f'  Sin cambios:      {sin_cambios}')
    print(f'  Sin match en SQL: {sin_match}')
    print(f'  Errores:          {errores}')

    return 1 if errores else 0


if __name__ == '__main__':
    raise SystemExit(main())
