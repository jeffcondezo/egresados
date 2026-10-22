"""Exportación Excel de usuarios egresados."""

from __future__ import annotations

from typing import Iterable

from openpyxl import Workbook

from .models import Egresado


HEADERS_EGRESADOS = [
    'DNI',
    'Apellido paterno',
    'Apellido materno',
    'Nombres',
    'Sexo',
    'Fecha de nacimiento',
    'Correo',
    'Celular',
    'Código',
    'Id. situación académica',
    'Situación académica',
    'Tiempo de estudio',
    'Año de ingreso',
    'Año de egreso',
    'Facultad',
    'Escuela',
    'Nivel académico',
    'Tipo de posgrado',
    'Programa de posgrado',
    'Departamento de nacimiento',
    'Provincia de nacimiento',
    'Distrito de nacimiento',
    'Dirección',
    'Estado de cuenta',
    'Datos actualizados en',
    'Núm. trayectorias',
]

HEADERS_TRAYECTORIAS = [
    'DNI',
    'Apellido paterno',
    'Nombres',
    'Código trayectoria',
    'Id. alumno SQL',
    'Id. situación',
    'Situación académica',
    'Año de ingreso',
    'Año de egreso',
    'Tiempo de estudio',
    'Facultad',
    'Escuela / programa',
    'Id. nivel académico SQL',
    'Nivel académico',
    'Tipo de posgrado',
    'Programa de posgrado',
]


def _estado_cuenta(egresado: Egresado) -> str:
    if egresado.tiene_password_configurada:
        return 'Activo'
    return 'Pendiente activación'


def _fila_egresado(egresado: Egresado, num_trayectorias: int) -> list:
    return [
        egresado.dni,
        egresado.apellido_paterno,
        egresado.apellido_materno,
        egresado.nombres,
        egresado.get_sexo_display() if egresado.sexo else '',
        egresado.fecha_nacimiento.isoformat() if egresado.fecha_nacimiento else '',
        egresado.correo,
        egresado.celular,
        egresado.codigo,
        egresado.id_sit_alum,
        egresado.situacion_academica,
        egresado.tiempo_estudio,
        egresado.anio_ingreso or '',
        egresado.anio_egreso or '',
        egresado.facultad,
        egresado.escuela,
        egresado.get_nivel_academico_display(),
        egresado.tipo_posgrado,
        egresado.programa_posgrado,
        egresado.departamento_nacimiento,
        egresado.provincia_nacimiento,
        egresado.distrito_nacimiento,
        egresado.direccion,
        _estado_cuenta(egresado),
        egresado.datos_actualizados_en.isoformat(sep=' ', timespec='minutes')
        if egresado.datos_actualizados_en
        else '',
        num_trayectorias,
    ]


def _fila_trayectoria(egresado: Egresado, trayectoria) -> list:
    return [
        egresado.dni,
        egresado.apellido_paterno,
        egresado.nombres,
        trayectoria.codigo,
        trayectoria.id_alumno,
        trayectoria.id_sit_alum,
        trayectoria.situacion_academica,
        trayectoria.anio_ingreso or '',
        trayectoria.anio_egreso or '',
        trayectoria.tiempo_estudio,
        trayectoria.facultad,
        trayectoria.escuela,
        trayectoria.id_niv_acad,
        trayectoria.get_nivel_academico_display(),
        trayectoria.tipo_posgrado,
        trayectoria.programa_posgrado,
    ]


def workbook_usuarios_egresados(egresados: Iterable[Egresado]) -> Workbook:
    wb = Workbook()
    ws_egresados = wb.active
    ws_egresados.title = 'Egresados'
    ws_egresados.append(HEADERS_EGRESADOS)

    ws_tray = wb.create_sheet('Trayectorias')
    ws_tray.append(HEADERS_TRAYECTORIAS)

    for egresado in egresados:
        trayectorias = list(egresado.trayectorias.all())
        ws_egresados.append(_fila_egresado(egresado, len(trayectorias)))
        for trayectoria in trayectorias:
            ws_tray.append(_fila_trayectoria(egresado, trayectoria))

    return wb
