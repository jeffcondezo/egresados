"""Lógica de encuestas a empleadores (enlace público, sin login)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from django.db import IntegrityError, transaction
from django.urls import reverse

from .encuesta_edicion import (
    registrar_evento_auditoria,
    serializar_respuestas_legibles,
)
from .encuesta_reportes import partes_fecha_hora_respuesta
from .encuesta_respuestas import _guardar_pregunta, _validar_pregunta
from .encuesta_visibilidad import (
    evaluar_preguntas_ocultas,
    reglas_para_encuesta,
)
from .models import (
    Encuesta,
    EventoAuditoriaEncuesta,
    Pregunta,
    RespuestaEncuesta,
)
from .utils import normalize_dni


def url_publica_encuesta_empleador(encuesta: Encuesta) -> str:
    if not encuesta.enlace_publico_token:
        return ''
    return reverse(
        'maestro:empleador_encuesta_responder',
        kwargs={'token': encuesta.enlace_publico_token},
    )


def normalizar_valor_validador(pregunta: Pregunta, raw: str) -> str:
    texto = (raw or '').strip()
    solo_digitos = normalize_dni(texto)
    if pregunta.tipo == Pregunta.TIPO_ENTERO:
        return solo_digitos or texto
    # Texto corto: si parece identificador numérico (DNI), normalizar dígitos.
    if solo_digitos and len(solo_digitos) >= 6:
        return solo_digitos
    return ' '.join(texto.split()).upper()


def _extraer_valor_validador_raw(post_data: Any, pregunta: Pregunta) -> str:
    return (post_data.get(f'pregunta_{pregunta.pk}') or '').strip()


def _preguntas_para_empleador(
    encuesta: Encuesta,
    post_data: Any,
) -> List[Pregunta]:
    reglas = reglas_para_encuesta(encuesta)
    ocultas_ids = evaluar_preguntas_ocultas(reglas, post_data)
    preguntas = list(
        encuesta.preguntas.prefetch_related('opciones', 'filas_matriz').order_by(
            'orden', 'pk'
        )
    )
    return [p for p in preguntas if p.pk not in ocultas_ids]


def validar_y_guardar_respuesta_empleador(
    encuesta: Encuesta,
    post_data: Any,
) -> Tuple[Optional[RespuestaEncuesta], Dict[str, str]]:
    if not encuesta.es_para_empleador:
        return None, {'form': 'Esta encuesta no es para empleadores.'}
    if encuesta.estado != Encuesta.ESTADO_PUBLICADA:
        return None, {'form': 'La encuesta no está publicada.'}

    pregunta_val = encuesta.pregunta_validadora()
    if not pregunta_val:
        return None, {'form': 'La encuesta no tiene pregunta validadora configurada.'}

    errores: Dict[str, str] = {}
    preguntas = _preguntas_para_empleador(encuesta, post_data)

    for pregunta in preguntas:
        mensaje = _validar_pregunta(post_data, pregunta, None)
        if mensaje:
            errores[f'pregunta_{pregunta.pk}'] = mensaje

    raw_val = _extraer_valor_validador_raw(post_data, pregunta_val)
    if not raw_val:
        errores[f'pregunta_{pregunta_val.pk}'] = 'Este campo es obligatorio.'
        return None, errores

    valor_norm = normalizar_valor_validador(pregunta_val, raw_val)
    if not valor_norm:
        errores[f'pregunta_{pregunta_val.pk}'] = 'Ingrese un valor válido.'
        return None, errores

    if RespuestaEncuesta.objects.filter(
        encuesta=encuesta,
        valor_validador=valor_norm,
    ).exists():
        errores[f'pregunta_{pregunta_val.pk}'] = (
            'Ya registramos una respuesta con este dato. No puede enviar la encuesta dos veces.'
        )
        return None, errores

    if errores:
        return None, errores

    try:
        with transaction.atomic():
            respuesta_encuesta = RespuestaEncuesta.objects.create(
                encuesta=encuesta,
                egresado=None,
                valor_validador=valor_norm,
            )
            for pregunta in preguntas:
                _guardar_pregunta(respuesta_encuesta, post_data, pregunta, None)
            registrar_evento_auditoria(
                tipo=EventoAuditoriaEncuesta.TIPO_ENVIO_INICIAL,
                respuesta_encuesta=respuesta_encuesta,
                snapshot_despues=serializar_respuestas_legibles(respuesta_encuesta),
                cambios=[],
            )
    except IntegrityError:
        return None, {
            f'pregunta_{pregunta_val.pk}': (
                'Ya registramos una respuesta con este dato. No puede enviar la encuesta dos veces.'
            )
        }

    return respuesta_encuesta, {}


def filas_respuestas_empleador(encuesta: Encuesta) -> List[dict]:
    """Filas para listado/Excel de respuestas de empleadores."""
    respuestas = list(
        RespuestaEncuesta.objects.filter(encuesta=encuesta).order_by('pk')
    )
    preguntas = list(encuesta.preguntas.all().order_by('orden', 'pk'))
    return _filas_empleador_directo(respuestas, preguntas)


def _filas_empleador_directo(
    respuestas: List[RespuestaEncuesta],
    preguntas: List[Pregunta],
) -> List[dict]:
    from .models import RespuestaMatriz, RespuestaPregunta, RespuestaPreguntaOpcion

    rp_unica = (
        RespuestaPregunta.objects.filter(respuesta_encuesta__in=respuestas)
        .select_related('opcion')
        .values(
            'respuesta_encuesta_id',
            'pregunta_id',
            'opcion__texto',
            'valor_texto',
            'valor_entero',
            'valor_decimal',
        )
    )
    unica_map: Dict[tuple, str] = {}
    for row in rp_unica:
        key = (int(row['respuesta_encuesta_id']), int(row['pregunta_id']))
        if row['opcion__texto']:
            unica_map[key] = row['opcion__texto']
        elif row['valor_texto']:
            unica_map[key] = row['valor_texto']
        elif row['valor_entero'] is not None:
            unica_map[key] = str(row['valor_entero'])
        elif row['valor_decimal'] is not None:
            unica_map[key] = str(row['valor_decimal'])
        else:
            unica_map[key] = ''

    rp_multiple = RespuestaPreguntaOpcion.objects.filter(
        respuesta_pregunta__respuesta_encuesta__in=respuestas
    ).values(
        'respuesta_pregunta__respuesta_encuesta_id',
        'respuesta_pregunta__pregunta_id',
        'opcion__texto',
    )
    multiple_map: Dict[tuple, List[str]] = {}
    for row in rp_multiple:
        key = (
            int(row['respuesta_pregunta__respuesta_encuesta_id']),
            int(row['respuesta_pregunta__pregunta_id']),
        )
        multiple_map.setdefault(key, []).append(row['opcion__texto'])

    rm_qs = (
        RespuestaMatriz.objects.filter(respuesta_encuesta__in=respuestas)
        .select_related('fila', 'opcion')
        .values(
            'respuesta_encuesta_id',
            'fila__pregunta_id',
            'fila__texto',
            'opcion__texto',
        )
    )
    matriz_map: Dict[tuple, List[str]] = {}
    for row in rm_qs:
        key = (int(row['respuesta_encuesta_id']), int(row['fila__pregunta_id']))
        matriz_map.setdefault(key, []).append(
            f"{row['fila__texto']}={row['opcion__texto']}"
        )

    filas: List[dict] = []
    for re in respuestas:
        fecha_resp, hora_resp = partes_fecha_hora_respuesta(re.completada_en)
        base = {
            'respuesta_id': re.pk,
            'completada_en': re.completada_en,
            'fecha_respuesta': fecha_resp,
            'hora_respuesta': hora_resp,
            'validador': re.valor_validador or '',
        }
        for p in preguntas:
            key = (re.pk, p.pk)
            if p.tipo == Pregunta.TIPO_SELECCION_MULTIPLE:
                base[f'p_{p.pk}'] = '; '.join(sorted(multiple_map.get(key, [])))
            elif p.tipo == Pregunta.TIPO_MATRIZ_SELECCION:
                base[f'p_{p.pk}'] = '; '.join(sorted(matriz_map.get(key, [])))
            else:
                base[f'p_{p.pk}'] = unica_map.get(key, '')
        filas.append(base)
    return filas
