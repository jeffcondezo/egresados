"""Vistas del módulo Encuestas a empleadores (gestor + enlace público)."""

from __future__ import annotations

import io
from typing import Optional
from uuid import UUID

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Prefetch
from django.forms import ValidationError as FormValidationError
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from openpyxl import Workbook

from .encuesta_empleador import (
    filas_respuestas_empleador,
    url_publica_encuesta_empleador,
    validar_y_guardar_respuesta_empleador,
)
from .views import gestor_completo_required, gestor_login_required
from .encuesta_reportes import (
    excel_headers_preguntas,
    resultados_por_pregunta,
    resumen_encuesta,
)
from .encuesta_visibilidad import (
    preguntas_condicionales_ids,
    reglas_a_json,
    reglas_para_encuesta,
)
from .encuesta_opciones_plantillas import OPCIONES_PLANTILLAS, sugerencias_autocompletado
from .forms import (
    EncuestaEmpleadorForm,
    FilaMatrizPreguntaFormSet,
    OpcionPreguntaFormSet,
    PreguntaEmpleadorForm,
    ReglaVisibilidadForm,
    validar_filas_matriz_formset,
    validar_opciones_formset,
)
from .models import (
    Encuesta,
    FilaMatrizPregunta,
    OpcionPregunta,
    Pregunta,
    ReglaVisibilidadPregunta,
    RespuestaEncuesta,
)


def _encuestas_empleador_para_gestor(gestor):
    qs = (
        Encuesta.objects.filter(destino=Encuesta.DESTINO_EMPLEADOR)
        .annotate(num_preguntas=Count('preguntas'))
        .order_by('-actualizado_en')
    )
    if not getattr(gestor, 'acceso_restringido_escuela', False):
        return qs
    return [e for e in qs if gestor.puede_gestionar_encuesta(e)]


def _get_encuesta_empleador(pk: int, gestor=None) -> Encuesta:
    encuesta = get_object_or_404(
        Encuesta,
        pk=pk,
        destino=Encuesta.DESTINO_EMPLEADOR,
    )
    if gestor is not None and not gestor.puede_gestionar_encuesta(encuesta):
        raise Http404()
    return encuesta


def _get_pregunta_empleador(encuesta_pk: int, pregunta_pk: int, gestor=None) -> Pregunta:
    encuesta = _get_encuesta_empleador(encuesta_pk, gestor)
    return get_object_or_404(encuesta.preguntas, pk=pregunta_pk)


def _redirect_si_no_editable_empleador(
    request: HttpRequest,
    encuesta: Encuesta,
) -> Optional[HttpResponse]:
    if encuesta.es_editable:
        return None
    messages.warning(request, 'Esta encuesta está publicada y no puede modificarse.')
    return redirect('maestro:gestor_encuesta_empleador_detalle', pk=encuesta.pk)


def _asignar_orden_opciones(pregunta_guardada: Pregunta) -> None:
    orden = 1
    for opcion in pregunta_guardada.opciones.order_by('pk'):
        if (opcion.texto or '').strip():
            opcion.orden = orden
            opcion.save(update_fields=['orden'])
            orden += 1


def _asignar_orden_filas_matriz(pregunta_guardada: Pregunta) -> None:
    orden = 1
    for fila in pregunta_guardada.filas_matriz.order_by('pk'):
        if (fila.texto or '').strip():
            fila.orden = orden
            fila.save(update_fields=['orden'])
            orden += 1


def _contexto_pregunta_empleador(
    encuesta: Encuesta,
    form,
    formset,
    filas_formset,
    *,
    pregunta: Optional[Pregunta] = None,
    opciones_error=None,
    filas_error=None,
) -> dict:
    return {
        'dashboard_section': 'encuestas_empleadores',
        'encuesta': encuesta,
        'form': form,
        'formset': formset,
        'filas_formset': filas_formset,
        'pregunta': pregunta,
        'es_edicion': pregunta is not None,
        'opciones_error': opciones_error,
        'filas_error': filas_error,
        'es_modulo_empleador': True,
        'opciones_plantillas': OPCIONES_PLANTILLAS,
        'opciones_sugerencias': sugerencias_autocompletado(),
    }


def _guardar_pregunta_empleador(
    request: HttpRequest,
    encuesta: Encuesta,
    pregunta: Optional[Pregunta],
) -> HttpResponse:
    instance = pregunta or Pregunta(encuesta=encuesta)
    form = PreguntaEmpleadorForm(request.POST, instance=instance)
    opciones_error = None
    filas_error = None
    formset = None
    filas_formset = None

    if form.is_valid():
        try:
            with transaction.atomic():
                pregunta_guardada = form.save(commit=False)
                if not pregunta_guardada.pk:
                    ultimo = (
                        encuesta.preguntas.order_by('-orden')
                        .values_list('orden', flat=True)
                        .first()
                    )
                    pregunta_guardada.orden = (ultimo or 0) + 1
                pregunta_guardada.encuesta = encuesta
                pregunta_guardada.alcance = Encuesta.ALCANCE_TODOS
                pregunta_guardada.escuela = ''
                pregunta_guardada.full_clean()
                pregunta_guardada.save()

                tipo = form.cleaned_data['tipo']

                if pregunta_guardada.requiere_opciones():
                    formset = OpcionPreguntaFormSet(request.POST, instance=pregunta_guardada)
                    if not formset.is_valid():
                        raise FormValidationError('Revise las columnas de la escala ingresadas.')
                    validar_opciones_formset(formset, tipo)
                    formset.save()
                    _asignar_orden_opciones(pregunta_guardada)
                else:
                    formset = OpcionPreguntaFormSet(instance=pregunta_guardada)

                if pregunta_guardada.requiere_filas_matriz():
                    filas_formset = FilaMatrizPreguntaFormSet(
                        request.POST, instance=pregunta_guardada
                    )
                    if not filas_formset.is_valid():
                        raise FormValidationError('Revise las filas de la matriz ingresadas.')
                    validar_filas_matriz_formset(filas_formset, tipo)
                    filas_formset.save()
                    _asignar_orden_filas_matriz(pregunta_guardada)
                else:
                    filas_formset = FilaMatrizPreguntaFormSet(instance=pregunta_guardada)

                if pregunta_guardada.es_validador:
                    encuesta.preguntas.filter(es_validador=True).exclude(
                        pk=pregunta_guardada.pk
                    ).update(es_validador=False)
        except FormValidationError as exc:
            mensaje = exc.messages[0]
            if 'fila' in mensaje.lower() or 'ítem' in mensaje.lower():
                filas_error = mensaje
            else:
                opciones_error = mensaje
            instancia_formset = pregunta if pregunta else None
            formset = OpcionPreguntaFormSet(request.POST, instance=instancia_formset)
            filas_formset = FilaMatrizPreguntaFormSet(request.POST, instance=instancia_formset)
        except Exception as exc:
            from django.core.exceptions import ValidationError as DjangoValidationError

            if not isinstance(exc, DjangoValidationError):
                raise
            if hasattr(exc, 'message_dict'):
                for field, msgs in exc.message_dict.items():
                    if field in form.fields:
                        form.add_error(field, msgs[0])
                    else:
                        form.add_error(None, msgs[0])
            else:
                form.add_error(None, exc.messages[0] if exc.messages else str(exc))
            formset = OpcionPreguntaFormSet(
                request.POST, instance=pregunta if pregunta else None
            )
            filas_formset = FilaMatrizPreguntaFormSet(
                request.POST, instance=pregunta if pregunta else None
            )
        else:
            if pregunta:
                messages.success(request, 'Pregunta actualizada correctamente.')
            else:
                messages.success(request, 'Pregunta agregada correctamente.')
            return redirect('maestro:gestor_encuesta_empleador_editar', pk=encuesta.pk)
    else:
        instancia = instance if instance.pk else None
        formset = OpcionPreguntaFormSet(request.POST, instance=instancia)
        filas_formset = FilaMatrizPreguntaFormSet(request.POST, instance=instancia)
        formset.is_valid()
        filas_formset.is_valid()

    if formset is None:
        formset = OpcionPreguntaFormSet(instance=instance if instance.pk else None)
    if filas_formset is None:
        filas_formset = FilaMatrizPreguntaFormSet(instance=instance if instance.pk else None)

    return render(
        request,
        'maestro/gestor_pregunta_empleador_form.html',
        _contexto_pregunta_empleador(
            encuesta,
            form,
            formset,
            filas_formset,
            pregunta=pregunta,
            opciones_error=opciones_error,
            filas_error=filas_error,
        ),
    )


@gestor_login_required
def gestor_encuestas_empleador_lista(request: HttpRequest) -> HttpResponse:
    encuestas = _encuestas_empleador_para_gestor(request.user)
    return render(
        request,
        'maestro/gestor_encuestas_empleador_lista.html',
        {
            'dashboard_section': 'encuestas_empleadores',
            'encuestas': encuestas,
        },
    )


@gestor_completo_required
def gestor_encuesta_empleador_crear(request: HttpRequest) -> HttpResponse:
    if request.method == 'POST':
        form = EncuestaEmpleadorForm(request.POST)
        if form.is_valid():
            encuesta = form.save(commit=False)
            encuesta.creado_por = request.user
            encuesta.destino = Encuesta.DESTINO_EMPLEADOR
            encuesta.save()
            messages.success(request, 'Encuesta creada. Agregue las preguntas.')
            return redirect('maestro:gestor_encuesta_empleador_editar', pk=encuesta.pk)
    else:
        form = EncuestaEmpleadorForm()

    return render(
        request,
        'maestro/gestor_encuesta_empleador_form.html',
        {
            'dashboard_section': 'encuestas_empleadores',
            'form': form,
            'es_edicion': False,
        },
    )


@gestor_login_required
def gestor_encuesta_empleador_detalle(request: HttpRequest, pk: int) -> HttpResponse:
    encuesta = _get_encuesta_empleador(pk, request.user)
    preguntas = encuesta.preguntas.prefetch_related(
        Prefetch('opciones', queryset=OpcionPregunta.objects.order_by('orden', 'pk')),
        Prefetch(
            'filas_matriz',
            queryset=FilaMatrizPregunta.objects.order_by('orden', 'pk'),
        ),
    )
    enlace = ''
    if encuesta.estado == Encuesta.ESTADO_PUBLICADA and encuesta.enlace_publico_token:
        enlace = request.build_absolute_uri(url_publica_encuesta_empleador(encuesta))
    return render(
        request,
        'maestro/gestor_encuesta_empleador_detalle.html',
        {
            'dashboard_section': 'encuestas_empleadores',
            'encuesta': encuesta,
            'preguntas': preguntas,
            'enlace_publico': enlace,
            'reglas_json': reglas_a_json(reglas_para_encuesta(encuesta)),
            'preguntas_condicionales_ids': list(
                preguntas_condicionales_ids(reglas_para_encuesta(encuesta))
            ),
        },
    )


@gestor_login_required
def gestor_encuesta_empleador_editar(request: HttpRequest, pk: int) -> HttpResponse:
    encuesta = _get_encuesta_empleador(pk, request.user)
    bloqueo = _redirect_si_no_editable_empleador(request, encuesta)
    if bloqueo:
        return bloqueo

    if request.method == 'POST':
        form = EncuestaEmpleadorForm(request.POST, instance=encuesta)
        if form.is_valid():
            form.save()
            messages.success(request, 'Datos de la encuesta actualizados.')
            return redirect('maestro:gestor_encuesta_empleador_editar', pk=encuesta.pk)
    else:
        form = EncuestaEmpleadorForm(instance=encuesta)

    preguntas = list(encuesta.preguntas.order_by('orden', 'pk'))
    return render(
        request,
        'maestro/gestor_encuesta_empleador_editar.html',
        {
            'dashboard_section': 'encuestas_empleadores',
            'encuesta': encuesta,
            'form': form,
            'preguntas': preguntas,
            'puede_publicarse': encuesta.puede_publicarse(),
        },
    )


@gestor_completo_required
def gestor_encuesta_empleador_publicar(request: HttpRequest, pk: int) -> HttpResponse:
    encuesta = _get_encuesta_empleador(pk, request.user)
    if not encuesta.es_editable:
        messages.info(request, 'La encuesta ya está publicada.')
        return redirect('maestro:gestor_encuesta_empleador_detalle', pk=encuesta.pk)
    if not encuesta.puede_publicarse():
        messages.error(
            request,
            'No se puede publicar: agregue preguntas válidas y marque una como validador '
            '(texto corto o entero, p. ej. DNI).',
        )
        return redirect('maestro:gestor_encuesta_empleador_editar', pk=encuesta.pk)

    if request.method == 'POST':
        encuesta.estado = Encuesta.ESTADO_PUBLICADA
        encuesta.alcance = Encuesta.ALCANCE_TODOS
        encuesta.escuela = ''
        encuesta.permite_edicion_egresado = False
        encuesta.es_obligatoria = False
        encuesta.save(
            update_fields=[
                'estado',
                'alcance',
                'escuela',
                'permite_edicion_egresado',
                'es_obligatoria',
                'actualizado_en',
            ]
        )
        encuesta.asegurar_enlace_publico()
        messages.success(request, 'Encuesta publicada. Comparta el enlace con los empleadores.')
        return redirect('maestro:gestor_encuesta_empleador_detalle', pk=encuesta.pk)

    preguntas = list(encuesta.preguntas.order_by('orden', 'pk'))
    return render(
        request,
        'maestro/gestor_encuesta_empleador_publicar.html',
        {
            'dashboard_section': 'encuestas_empleadores',
            'encuesta': encuesta,
            'preguntas': preguntas,
            'pregunta_validadora': encuesta.pregunta_validadora(),
        },
    )


@gestor_completo_required
@require_POST
def gestor_encuesta_empleador_despublicar(request: HttpRequest, pk: int) -> HttpResponse:
    encuesta = _get_encuesta_empleador(pk, request.user)
    if encuesta.estado != Encuesta.ESTADO_PUBLICADA:
        return redirect('maestro:gestor_encuesta_empleador_detalle', pk=encuesta.pk)
    encuesta.estado = Encuesta.ESTADO_BORRADOR
    encuesta.save(update_fields=['estado', 'actualizado_en'])
    messages.success(
        request,
        'Encuesta despublicada. Volvió a borrador; el enlace público dejará de aceptar respuestas.',
    )
    return redirect('maestro:gestor_encuesta_empleador_detalle', pk=encuesta.pk)


@gestor_login_required
def gestor_pregunta_empleador_crear(request: HttpRequest, pk: int) -> HttpResponse:
    encuesta = _get_encuesta_empleador(pk, request.user)
    bloqueo = _redirect_si_no_editable_empleador(request, encuesta)
    if bloqueo:
        return bloqueo
    if request.method == 'POST':
        return _guardar_pregunta_empleador(request, encuesta, None)
    form = PreguntaEmpleadorForm()
    return render(
        request,
        'maestro/gestor_pregunta_empleador_form.html',
        _contexto_pregunta_empleador(
            encuesta,
            form,
            OpcionPreguntaFormSet(),
            FilaMatrizPreguntaFormSet(),
        ),
    )


@gestor_login_required
def gestor_pregunta_empleador_editar(
    request: HttpRequest,
    pk: int,
    pregunta_pk: int,
) -> HttpResponse:
    encuesta = _get_encuesta_empleador(pk, request.user)
    bloqueo = _redirect_si_no_editable_empleador(request, encuesta)
    if bloqueo:
        return bloqueo
    pregunta = _get_pregunta_empleador(pk, pregunta_pk, request.user)
    if request.method == 'POST':
        return _guardar_pregunta_empleador(request, encuesta, pregunta)
    form = PreguntaEmpleadorForm(instance=pregunta)
    return render(
        request,
        'maestro/gestor_pregunta_empleador_form.html',
        _contexto_pregunta_empleador(
            encuesta,
            form,
            OpcionPreguntaFormSet(instance=pregunta),
            FilaMatrizPreguntaFormSet(instance=pregunta),
            pregunta=pregunta,
        ),
    )


@gestor_login_required
@require_POST
def gestor_pregunta_empleador_eliminar(
    request: HttpRequest,
    pk: int,
    pregunta_pk: int,
) -> HttpResponse:
    encuesta = _get_encuesta_empleador(pk, request.user)
    bloqueo = _redirect_si_no_editable_empleador(request, encuesta)
    if bloqueo:
        return bloqueo
    pregunta = _get_pregunta_empleador(pk, pregunta_pk, request.user)
    pregunta.delete()
    messages.success(request, 'Pregunta eliminada.')
    return redirect('maestro:gestor_encuesta_empleador_editar', pk=encuesta.pk)


def _reglas_respetan_orden(encuesta: Encuesta, orden_por_id: dict[int, int]) -> bool:
    reglas = encuesta.reglas_visibilidad.prefetch_related('preguntas_visibles')
    for regla in reglas:
        orden_disp = orden_por_id.get(regla.pregunta_disparadora_id)
        if orden_disp is None:
            continue
        for visible in regla.preguntas_visibles.all():
            orden_vis = orden_por_id.get(visible.pk)
            if orden_vis is None:
                continue
            if orden_vis <= orden_disp:
                return False
    return True


@gestor_login_required
@require_POST
def gestor_pregunta_empleador_mover(
    request: HttpRequest,
    pk: int,
    pregunta_pk: int,
) -> HttpResponse:
    encuesta = _get_encuesta_empleador(pk, request.user)
    bloqueo = _redirect_si_no_editable_empleador(request, encuesta)
    if bloqueo:
        return bloqueo
    pregunta = _get_pregunta_empleador(pk, pregunta_pk, request.user)
    direccion = (request.POST.get('direccion') or '').strip().lower()
    if direccion not in {'arriba', 'abajo'}:
        messages.error(request, 'Dirección de movimiento no válida.')
        return redirect('maestro:gestor_encuesta_empleador_editar', pk=encuesta.pk)

    preguntas = list(encuesta.preguntas.order_by('orden', 'pk'))
    try:
        idx = next(i for i, p in enumerate(preguntas) if p.pk == pregunta.pk)
    except StopIteration:
        raise Http404()

    if direccion == 'arriba':
        if idx == 0:
            messages.info(request, 'La pregunta ya está en la primera posición.')
            return redirect('maestro:gestor_encuesta_empleador_editar', pk=encuesta.pk)
        vecina = preguntas[idx - 1]
    else:
        if idx >= len(preguntas) - 1:
            messages.info(request, 'La pregunta ya está en la última posición.')
            return redirect('maestro:gestor_encuesta_empleador_editar', pk=encuesta.pk)
        vecina = preguntas[idx + 1]

    orden_por_id = {p.pk: p.orden for p in preguntas}
    orden_por_id[pregunta.pk], orden_por_id[vecina.pk] = (
        orden_por_id[vecina.pk],
        orden_por_id[pregunta.pk],
    )
    if not _reglas_respetan_orden(encuesta, orden_por_id):
        messages.error(
            request,
            'No se puede mover: una pregunta condicional quedaría antes o '
            'en la misma posición que su pregunta disparadora.',
        )
        return redirect('maestro:gestor_encuesta_empleador_editar', pk=encuesta.pk)

    with transaction.atomic():
        orden_a = pregunta.orden
        orden_b = vecina.orden
        pregunta.orden = 0
        pregunta.save(update_fields=['orden'])
        vecina.orden = orden_a
        vecina.save(update_fields=['orden'])
        pregunta.orden = orden_b
        pregunta.save(update_fields=['orden'])

    messages.success(request, 'Orden de la pregunta actualizado.')
    return redirect('maestro:gestor_encuesta_empleador_editar', pk=encuesta.pk)


@gestor_login_required
def gestor_encuesta_empleador_reglas(request: HttpRequest, pk: int) -> HttpResponse:
    encuesta = _get_encuesta_empleador(pk, request.user)
    bloqueo = _redirect_si_no_editable_empleador(request, encuesta)
    if bloqueo:
        return bloqueo

    reglas = reglas_para_encuesta(encuesta)
    if request.method == 'POST':
        form = ReglaVisibilidadForm(encuesta, request.POST)
        if form.is_valid():
            regla = ReglaVisibilidadPregunta(
                encuesta=encuesta,
                pregunta_disparadora=form.cleaned_data['pregunta_disparadora'],
                opcion=form.cleaned_data['opcion'],
            )
            regla.full_clean()
            regla.save()
            regla.preguntas_visibles.set(form.cleaned_data['preguntas_visibles'])
            messages.success(request, 'Regla agregada.')
            return redirect('maestro:gestor_encuesta_empleador_reglas', pk=encuesta.pk)
    else:
        form = ReglaVisibilidadForm(encuesta)

    preguntas = list(
        encuesta.preguntas.prefetch_related('opciones').order_by('orden', 'pk')
    )
    disparadoras = [p for p in preguntas if p.tipo == Pregunta.TIPO_SELECCION_UNICA]
    opciones_por_pregunta = {
        str(p.pk): [{'id': o.pk, 'texto': o.texto} for o in p.opciones.all()]
        for p in disparadoras
    }
    preguntas_posteriores = {
        str(p.pk): [
            {'id': q.pk, 'orden': q.orden, 'titulo': q.titulo}
            for q in preguntas
            if q.orden > p.orden
        ]
        for p in disparadoras
    }
    return render(
        request,
        'maestro/gestor_encuesta_empleador_reglas.html',
        {
            'dashboard_section': 'encuestas_empleadores',
            'encuesta': encuesta,
            'form': form,
            'reglas': reglas,
            'opciones_por_pregunta': opciones_por_pregunta,
            'preguntas_posteriores': preguntas_posteriores,
        },
    )


@gestor_login_required
@require_POST
def gestor_encuesta_empleador_regla_eliminar(
    request: HttpRequest,
    pk: int,
    regla_pk: int,
) -> HttpResponse:
    encuesta = _get_encuesta_empleador(pk, request.user)
    bloqueo = _redirect_si_no_editable_empleador(request, encuesta)
    if bloqueo:
        return bloqueo
    regla = get_object_or_404(encuesta.reglas_visibilidad, pk=regla_pk)
    regla.delete()
    messages.success(request, 'Regla eliminada.')
    return redirect('maestro:gestor_encuesta_empleador_reglas', pk=encuesta.pk)


@gestor_login_required
def gestor_encuesta_empleador_reporte(request: HttpRequest, pk: int) -> HttpResponse:
    encuesta = _get_encuesta_empleador(pk, request.user)
    respuestas = RespuestaEncuesta.objects.filter(encuesta=encuesta)
    resumen = resumen_encuesta(encuesta, respuestas)
    items = resultados_por_pregunta(encuesta, respuestas)
    return render(
        request,
        'maestro/gestor_encuesta_empleador_reporte.html',
        {
            'dashboard_section': 'encuestas_empleadores',
            'encuesta': encuesta,
            'resumen': resumen,
            'items': items,
            'reporte_tipo': 'preguntas',
        },
    )


@gestor_login_required
def gestor_encuesta_empleador_reporte_data(request: HttpRequest, pk: int) -> JsonResponse:
    encuesta = _get_encuesta_empleador(pk, request.user)
    respuestas = RespuestaEncuesta.objects.filter(encuesta=encuesta)
    items = resultados_por_pregunta(encuesta, respuestas)
    payload = []
    for item in items:
        entry = {
            'pregunta_id': item['pregunta'].pk,
            'titulo': item['pregunta'].titulo,
            'tipo': item['tipo'],
            'total_respuestas': item['total_respuestas'],
        }
        if 'opciones' in item:
            entry['opciones'] = item['opciones']
        if 'matriz_filas' in item:
            entry['matriz_filas'] = [
                {
                    'fila_id': f['fila_id'],
                    'texto': f['texto'],
                    'opciones': f.get('opciones', []),
                }
                for f in item['matriz_filas']
            ]
        payload.append(entry)
    return JsonResponse({'items': payload})


@gestor_login_required
def gestor_encuesta_empleador_reporte_respuestas(
    request: HttpRequest,
    pk: int,
) -> HttpResponse:
    encuesta = _get_encuesta_empleador(pk, request.user)
    filas = filas_respuestas_empleador(encuesta)
    headers = excel_headers_preguntas(encuesta)
    filas_vista = []
    for fila in filas:
        filas_vista.append(
            {
                'validador': fila.get('validador', ''),
                'fecha_respuesta': fila.get('fecha_respuesta', ''),
                'hora_respuesta': fila.get('hora_respuesta', ''),
                'valores': [fila.get(h['key'], '') for h in headers],
            }
        )
    paginator = Paginator(filas_vista, 50)
    page = paginator.get_page(request.GET.get('page') or 1)
    return render(
        request,
        'maestro/gestor_encuesta_empleador_reporte_respuestas.html',
        {
            'dashboard_section': 'encuestas_empleadores',
            'encuesta': encuesta,
            'page': page,
            'total': len(filas_vista),
            'headers_preguntas': headers,
            'reporte_tipo': 'respuestas',
        },
    )


@gestor_login_required
def gestor_encuesta_empleador_reporte_excel(request: HttpRequest, pk: int) -> HttpResponse:
    encuesta = _get_encuesta_empleador(pk, request.user)
    filas = filas_respuestas_empleador(encuesta)
    headers_p = excel_headers_preguntas(encuesta)
    wb = Workbook()
    ws = wb.active
    ws.title = 'Respuestas'
    header_row = ['Validador', 'Fecha', 'Hora'] + [h['label'] for h in headers_p]
    ws.append(header_row)
    for fila in filas:
        ws.append(
            [fila.get('validador', ''), fila.get('fecha_respuesta', ''), fila.get('hora_respuesta', '')]
            + [fila.get(h['key'], '') for h in headers_p]
        )
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    response = HttpResponse(
        buffer.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    safe_title = ''.join(c if c.isalnum() or c in '-_' else '_' for c in encuesta.titulo)[:40]
    response['Content-Disposition'] = (
        f'attachment; filename="empleadores_{safe_title}_{encuesta.pk}.xlsx"'
    )
    return response


def empleador_encuesta_responder(request: HttpRequest, token: UUID) -> HttpResponse:
    encuesta = get_object_or_404(
        Encuesta,
        enlace_publico_token=token,
        destino=Encuesta.DESTINO_EMPLEADOR,
    )
    if encuesta.estado != Encuesta.ESTADO_PUBLICADA:
        return render(
            request,
            'maestro/empleador_encuesta_no_disponible.html',
            {'encuesta': encuesta},
            status=404,
        )

    reglas = reglas_para_encuesta(encuesta)
    condicionales = preguntas_condicionales_ids(reglas)
    errores: dict = {}
    post_data = request.POST if request.method == 'POST' else {}

    if request.method == 'POST':
        respuesta, errores = validar_y_guardar_respuesta_empleador(encuesta, request.POST)
        if respuesta and not errores:
            return render(
                request,
                'maestro/empleador_encuesta_gracias.html',
                {'encuesta': encuesta},
            )

    preguntas = list(
        encuesta.preguntas.prefetch_related(
            Prefetch('opciones', queryset=OpcionPregunta.objects.order_by('orden', 'pk')),
            Prefetch(
                'filas_matriz',
                queryset=FilaMatrizPregunta.objects.order_by('orden', 'pk'),
            ),
        ).order_by('orden', 'pk')
    )
    post_for_items = request.POST if errores else None
    preguntas_items = []
    for pregunta in preguntas:
        key = f'pregunta_{pregunta.pk}'
        item = {
            'pregunta': pregunta,
            'error': errores.get(key, ''),
            'saved': None,
            'post_valor': '',
            'post_check_ids': [],
        }
        if pregunta.tipo == Pregunta.TIPO_MATRIZ_SELECCION:
            seleccion_por_fila = {}
            if post_for_items:
                for fila in pregunta.filas_matriz.all():
                    raw = (post_for_items.get(f'matriz_{fila.pk}') or '').strip()
                    if raw:
                        try:
                            seleccion_por_fila[fila.pk] = int(raw)
                        except (TypeError, ValueError):
                            pass
            item['matriz_filas'] = [
                {'fila': fila, 'opcion_id': seleccion_por_fila.get(fila.pk)}
                for fila in pregunta.filas_matriz.all()
            ]
        if post_for_items:
            item['post_valor'] = post_for_items.get(key, '')
            if pregunta.tipo == Pregunta.TIPO_SELECCION_MULTIPLE:
                item['post_check_ids'] = [
                    opcion.pk
                    for opcion in pregunta.opciones.all()
                    if post_for_items.get(f'{key}_{opcion.pk}')
                ]
        preguntas_items.append(item)

    return render(
        request,
        'maestro/empleador_encuesta_responder.html',
        {
            'encuesta': encuesta,
            'preguntas_items': preguntas_items,
            'errores': errores,
            'reglas_json': reglas_a_json(reglas),
            'preguntas_condicionales_ids': list(condicionales),
            'solo_lectura': False,
            'modo_edicion': False,
            'modo_reenvio': False,
        },
    )
