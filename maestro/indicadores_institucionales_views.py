"""Vistas del módulo Indicadores institucionales."""

from __future__ import annotations

import json
from datetime import date
from typing import Any, Dict, List, Optional

from django.contrib import messages
from django.db import transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from openpyxl import Workbook

from .forms import (
    IndicadorFuenteFormSet,
    IndicadorInstitucionalForm,
    TableroIndicadoresForm,
    TableroItemFormSet,
)
from .indicadores_cobertura import catalogo_facultades_programas
from .indicadores_institucionales import (
    ResultadoIndicador,
    calcular_indicador,
    explicacion_indicador,
)
from .models import (
    ConfiguracionLoginEgresado,
    Encuesta,
    IndicadorInstitucional,
    OpcionPregunta,
    TableroIndicadores,
)
from .reportes_filtros import ReporteFiltros, normalizar_params
from .views import (
    _excel_response,
    gestor_completo_required,
    gestor_login_required,
)


def _puede_editar(user) -> bool:
    return not getattr(user, 'acceso_restringido_escuela', False)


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
    return {
        'anios': anios,
        'catalogo': flat,
    }


def _contexto_base(**extra):
    ctx = {
        'dashboard_section': 'indicadores_institucionales',
        'meta_reportes': _meta_filtros(),
        'incluir_filtro_pregunta': False,
    }
    ctx.update(extra)
    return ctx


@gestor_login_required
def indicadores_lista(request: HttpRequest) -> HttpResponse:
    indicadores = IndicadorInstitucional.objects.all().order_by('codigo', 'nombre')
    tableros = TableroIndicadores.objects.filter(activo=True).order_by('nombre')
    return render(
        request,
        'maestro/gestor_indicadores_institucionales_lista.html',
        _contexto_base(
            indicadores=indicadores,
            tableros=tableros,
            puede_editar=_puede_editar(request.user),
        ),
    )


def _guardar_indicador(request: HttpRequest, indicador: Optional[IndicadorInstitucional]):
    if indicador is None:
        form = IndicadorInstitucionalForm(request.POST)
        formset = IndicadorFuenteFormSet(request.POST)
    else:
        form = IndicadorInstitucionalForm(request.POST, instance=indicador)
        formset = IndicadorFuenteFormSet(request.POST, instance=indicador)

    # Ampliar queryset de opciones positivas con IDs enviados
    if form.is_bound:
        opt_ids = request.POST.getlist('opciones_positivas')
        ids: List[int] = []
        for raw in opt_ids:
            try:
                ids.append(int(raw))
            except (TypeError, ValueError):
                pass
        if ids:
            form.fields['opciones_positivas'].queryset = OpcionPregunta.objects.filter(
                pk__in=ids
            ) | form.fields['opciones_positivas'].queryset

    if form.is_valid() and formset.is_valid():
        with transaction.atomic():
            obj = form.save(commit=False)
            if not obj.pk:
                obj.creado_por = request.user
            obj.save()
            form.save_m2m()
            formset.instance = obj
            formset.save()
            if obj.es_encuesta and not obj.fuentes.exists():
                messages.warning(
                    request,
                    'Guarde al menos una fuente de encuesta para poder calcular el indicador.',
                )
            else:
                messages.success(request, 'Indicador guardado.')
            return redirect('maestro:gestor_indicador_institucional_detalle', pk=obj.pk)
    return form, formset


@gestor_completo_required
def indicador_crear(request: HttpRequest) -> HttpResponse:
    if request.method == 'POST':
        result = _guardar_indicador(request, None)
        if not isinstance(result, tuple):
            return result
        form, formset = result
    else:
        form = IndicadorInstitucionalForm()
        formset = IndicadorFuenteFormSet()
    return render(
        request,
        'maestro/gestor_indicador_institucional_form.html',
        _contexto_base(
            form=form,
            formset=formset,
            indicador=None,
            titulo_pagina='Nuevo indicador',
            catalogo_encuestas_json=json.dumps(_catalogo_encuestas()),
        ),
    )


@gestor_completo_required
def indicador_editar(request: HttpRequest, pk: int) -> HttpResponse:
    indicador = get_object_or_404(IndicadorInstitucional, pk=pk)
    if request.method == 'POST':
        result = _guardar_indicador(request, indicador)
        if not isinstance(result, tuple):
            return result
        form, formset = result
    else:
        form = IndicadorInstitucionalForm(instance=indicador)
        formset = IndicadorFuenteFormSet(instance=indicador)
    return render(
        request,
        'maestro/gestor_indicador_institucional_form.html',
        _contexto_base(
            form=form,
            formset=formset,
            indicador=indicador,
            titulo_pagina=f'Editar: {indicador}',
            catalogo_encuestas_json=json.dumps(_catalogo_encuestas()),
        ),
    )


def _catalogo_encuestas() -> List[dict]:
    data = []
    qs = (
        Encuesta.objects.filter(destino=Encuesta.DESTINO_EGRESADO)
        .order_by('-actualizado_en')
        .prefetch_related('preguntas__opciones', 'preguntas__filas_matriz')
    )
    for enc in qs:
        preguntas = []
        for p in enc.preguntas.all().order_by('orden', 'pk'):
            preguntas.append(
                {
                    'id': p.pk,
                    'titulo': p.titulo,
                    'tipo': p.tipo,
                    'opciones': [
                        {'id': o.pk, 'texto': o.texto}
                        for o in p.opciones.all().order_by('orden', 'pk')
                    ],
                    'filas': [
                        {'id': f.pk, 'texto': f.texto}
                        for f in p.filas_matriz.all().order_by('orden', 'pk')
                    ],
                }
            )
        data.append({'id': enc.pk, 'titulo': enc.titulo, 'preguntas': preguntas})
    return data


@gestor_login_required
def indicador_detalle(request: HttpRequest, pk: int) -> HttpResponse:
    indicador = get_object_or_404(IndicadorInstitucional, pk=pk)
    filtros = normalizar_params(request.GET)
    resultado = calcular_indicador(indicador, filtros)
    explicacion = explicacion_indicador(indicador, resultado)
    fuentes = list(
        indicador.fuentes.select_related('encuesta', 'pregunta').prefetch_related(
            'filas_matriz'
        )
    )
    return render(
        request,
        'maestro/gestor_indicador_institucional_detalle.html',
        _contexto_base(
            indicador=indicador,
            resultado=resultado,
            explicacion=explicacion,
            fuentes=fuentes,
            filtros=filtros,
            puede_editar=_puede_editar(request.user),
            limpiar_url=reverse(
                'maestro:gestor_indicador_institucional_detalle', args=[indicador.pk]
            ),
            chart_dona_json=json.dumps(explicacion.get('chart_dona') or {}),
            chart_barras_json=json.dumps(explicacion.get('chart_barras') or {}),
        ),
    )


@gestor_login_required
def indicador_excel(request: HttpRequest, pk: int) -> HttpResponse:
    indicador = get_object_or_404(IndicadorInstitucional, pk=pk)
    filtros = normalizar_params(request.GET)
    resultado = calcular_indicador(indicador, filtros)
    wb = Workbook()
    ws = wb.active
    ws.title = 'Indicador'
    ws.append(['Código', 'Nombre', 'Tipo', 'Valor', 'Unidad', 'Numerador', 'Denominador', 'Error'])
    ws.append(
        [
            resultado.codigo,
            resultado.nombre,
            resultado.tipo,
            resultado.valor if resultado.valor is not None else '',
            resultado.unidad,
            resultado.numerador,
            resultado.denominador,
            resultado.error,
        ]
    )
    if resultado.desglose:
        ws2 = wb.create_sheet('Desglose')
        ws2.append(
            [
                'Encuesta',
                'Pregunta',
                'Numerador',
                'Denominador',
                'Valor %',
            ]
        )
        for d in resultado.desglose:
            ws2.append(
                [
                    d.encuesta_titulo,
                    d.pregunta_titulo,
                    d.numerador,
                    d.denominador,
                    d.valor if d.valor is not None else '',
                ]
            )
    if resultado.detalle_opciones:
        ws3 = wb.create_sheet('Opciones')
        ws3.append(['Opción', 'Conteo'])
        for texto, count in sorted(resultado.detalle_opciones.items(), key=lambda x: -x[1]):
            ws3.append([texto, count])
    return _excel_response(wb, f'indicador_{indicador.pk}.xlsx')


@gestor_completo_required
def indicador_eliminar(request: HttpRequest, pk: int) -> HttpResponse:
    indicador = get_object_or_404(IndicadorInstitucional, pk=pk)
    if request.method == 'POST':
        indicador.delete()
        messages.success(request, 'Indicador eliminado.')
        return redirect('maestro:gestor_indicadores_institucionales')
    return render(
        request,
        'maestro/gestor_indicador_institucional_eliminar.html',
        _contexto_base(indicador=indicador),
    )


@gestor_login_required
def api_preguntas_encuesta(request: HttpRequest, encuesta_id: int) -> JsonResponse:
    encuesta = get_object_or_404(Encuesta, pk=encuesta_id)
    data = []
    for p in encuesta.preguntas.all().order_by('orden', 'pk'):
        data.append(
            {
                'id': p.pk,
                'titulo': p.titulo,
                'tipo': p.tipo,
                'opciones': [
                    {'id': o.pk, 'texto': o.texto}
                    for o in p.opciones.all().order_by('orden', 'pk')
                ],
                'filas': [
                    {'id': f.pk, 'texto': f.texto}
                    for f in p.filas_matriz.all().order_by('orden', 'pk')
                ],
            }
        )
    return JsonResponse({'preguntas': data})


@gestor_completo_required
def tablero_crear(request: HttpRequest) -> HttpResponse:
    if request.method == 'POST':
        form = TableroIndicadoresForm(request.POST)
        formset = TableroItemFormSet(request.POST)
        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                tablero = form.save(commit=False)
                tablero.creado_por = request.user
                tablero.save()
                formset.instance = tablero
                formset.save()
            messages.success(request, 'Tablero creado.')
            return redirect('maestro:gestor_tablero_indicadores_detalle', pk=tablero.pk)
    else:
        form = TableroIndicadoresForm()
        formset = TableroItemFormSet()
    return render(
        request,
        'maestro/gestor_tablero_indicadores_form.html',
        _contexto_base(form=form, formset=formset, tablero=None, titulo_pagina='Nuevo tablero'),
    )


@gestor_completo_required
def tablero_editar(request: HttpRequest, pk: int) -> HttpResponse:
    tablero = get_object_or_404(TableroIndicadores, pk=pk)
    if request.method == 'POST':
        form = TableroIndicadoresForm(request.POST, instance=tablero)
        formset = TableroItemFormSet(request.POST, instance=tablero)
        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                form.save()
                formset.save()
            messages.success(request, 'Tablero actualizado.')
            return redirect('maestro:gestor_tablero_indicadores_detalle', pk=tablero.pk)
    else:
        form = TableroIndicadoresForm(instance=tablero)
        formset = TableroItemFormSet(instance=tablero)
    return render(
        request,
        'maestro/gestor_tablero_indicadores_form.html',
        _contexto_base(
            form=form,
            formset=formset,
            tablero=tablero,
            titulo_pagina=f'Editar tablero: {tablero.nombre}',
        ),
    )


@gestor_login_required
def tablero_detalle(request: HttpRequest, pk: int) -> HttpResponse:
    tablero = get_object_or_404(TableroIndicadores, pk=pk)
    filtros = normalizar_params(request.GET)
    resultados: List[ResultadoIndicador] = []
    for item in tablero.items.select_related('indicador').order_by('orden', 'pk'):
        resultados.append(calcular_indicador(item.indicador, filtros))
    return render(
        request,
        'maestro/gestor_tablero_indicadores_detalle.html',
        _contexto_base(
            tablero=tablero,
            resultados=resultados,
            filtros=filtros,
            puede_editar=_puede_editar(request.user),
            limpiar_url=reverse('maestro:gestor_tablero_indicadores_detalle', args=[tablero.pk]),
            catalogo_json=json.dumps(_meta_filtros()['catalogo']),
        ),
    )


@gestor_login_required
def tablero_excel(request: HttpRequest, pk: int) -> HttpResponse:
    tablero = get_object_or_404(TableroIndicadores, pk=pk)
    filtros = normalizar_params(request.GET)
    wb = Workbook()
    ws = wb.active
    ws.title = 'Tablero'
    ws.append(['Código', 'Nombre', 'Tipo', 'Valor', 'Unidad', 'Numerador', 'Denominador', 'Error'])
    for item in tablero.items.select_related('indicador').order_by('orden', 'pk'):
        r = calcular_indicador(item.indicador, filtros)
        ws.append(
            [
                r.codigo,
                r.nombre,
                r.tipo,
                r.valor if r.valor is not None else '',
                r.unidad,
                r.numerador,
                r.denominador,
                r.error,
            ]
        )
    return _excel_response(wb, f'tablero_{tablero.pk}.xlsx')
