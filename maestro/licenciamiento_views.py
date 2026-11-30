"""Vistas del menú Licenciamiento (export Excel padrón egresados)."""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List

from django.contrib import messages
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse

from .egresado_sqlserver import SQLServerLookupError
from .indicadores_cobertura import catalogo_facultades_programas
from .licenciamiento import CAMPOS_SIN_FUENTE, HEADERS, construir_excel_licenciamiento
from .models import ConfiguracionLoginEgresado
from .reportes_filtros import normalizar_params
from .views import _excel_response, gestor_login_required


def _meta_filtros() -> Dict[str, Any]:
    config = ConfiguracionLoginEgresado.get_solo()
    anio_min = int(config.anio_egreso_desde or 2015)
    anio_max = date.today().year + 1
    anios = list(range(anio_max, anio_min - 1, -1))
    flat: Dict[str, List[dict]] = {}
    nested = catalogo_facultades_programas()
    for nivel_dict in nested.values():
        for fac, progs in nivel_dict.items():
            bucket = flat.setdefault(fac, [])
            vistos = {p.get('value') for p in bucket}
            for p in progs:
                if p.get('value') not in vistos:
                    bucket.append(p)
                    vistos.add(p.get('value'))
    return {'anios': anios, 'catalogo': flat}


@gestor_login_required
def licenciamiento_index(request: HttpRequest) -> HttpResponse:
    filtros = normalizar_params(request.GET)
    return render(
        request,
        'maestro/gestor_licenciamiento.html',
        {
            'dashboard_section': 'licenciamiento',
            'filtros': filtros,
            'meta_reportes': _meta_filtros(),
            'incluir_filtro_pregunta': False,
            'limpiar_url': reverse('maestro:gestor_licenciamiento'),
            'headers': HEADERS,
            'campos_sin_fuente': CAMPOS_SIN_FUENTE,
            'excel_url': reverse('maestro:gestor_licenciamiento_excel'),
        },
    )


@gestor_login_required
def licenciamiento_excel(request: HttpRequest) -> HttpResponse:
    filtros = normalizar_params(request.GET)
    try:
        wb = construir_excel_licenciamiento(filtros)
    except SQLServerLookupError as exc:
        messages.error(request, str(exc) or 'No se pudo consultar SQL Server.')
        return render(
            request,
            'maestro/gestor_licenciamiento.html',
            {
                'dashboard_section': 'licenciamiento',
                'filtros': filtros,
                'meta_reportes': _meta_filtros(),
                'incluir_filtro_pregunta': False,
                'limpiar_url': reverse('maestro:gestor_licenciamiento'),
                'headers': HEADERS,
                'campos_sin_fuente': CAMPOS_SIN_FUENTE,
                'excel_url': reverse('maestro:gestor_licenciamiento_excel'),
            },
            status=502,
        )
    return _excel_response(wb, 'reporte_licenciamiento_egresados.xlsx')
