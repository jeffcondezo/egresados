from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

from django.db import transaction
from django.utils import timezone

from .curso_alumno_sqlserver import NINGUNO_CLAVE, opciones_cursos_para_egresado
from .encuesta_edicion import (
    calcular_cambios,
    registrar_evento_auditoria,
    serializar_respuestas_legibles,
)
from .encuesta_reenvio import marcar_obligacion_cumplida
from .encuesta_visibilidad import (
    evaluar_preguntas_ocultas,
    filtrar_preguntas_aplicables,
    reglas_para_encuesta,
)
from .models import (
    Encuesta,
    Egresado,
    EventoAuditoriaEncuesta,
    FilaMatrizPregunta,
    OpcionPregunta,
    Pregunta,
    RespuestaEncuesta,
    RespuestaMatriz,
    RespuestaPregunta,
    RespuestaPreguntaCurso,
    RespuestaPreguntaOpcion,
)


def _preguntas_y_cursos_para_respuesta(
    encuesta: Encuesta,
    egresado: Egresado,
    post_data: Any,
) -> Tuple[List[Pregunta], Dict[int, List[Dict[str, Any]]]]:
    reglas = reglas_para_encuesta(encuesta)
    ocultas_ids = evaluar_preguntas_ocultas(reglas, post_data)
    preguntas = list(
        encuesta.preguntas.prefetch_related('opciones', 'filas_matriz')
    )
    preguntas = filtrar_preguntas_aplicables(preguntas, egresado, ocultas_ids)
    opciones_cursos_por_pregunta = {
        pregunta.pk: opciones_cursos_para_egresado(egresado, encuesta)[0]
        for pregunta in preguntas
        if pregunta.tipo == Pregunta.TIPO_SELECCION_MULTIPLE_CURSOS
    }
    return preguntas, opciones_cursos_por_pregunta


def validar_y_guardar_respuestas(
    encuesta: Encuesta,
    egresado: Egresado,
    post_data: Any,
) -> Tuple[Optional[RespuestaEncuesta], Dict[str, str]]:
    errores: Dict[str, str] = {}
    preguntas, opciones_cursos_por_pregunta = _preguntas_y_cursos_para_respuesta(
        encuesta,
        egresado,
        post_data,
    )

    for pregunta in preguntas:
        mensaje = _validar_pregunta(
            post_data,
            pregunta,
            opciones_cursos_por_pregunta.get(pregunta.pk),
        )
        if mensaje:
            errores[f'pregunta_{pregunta.pk}'] = mensaje

    if errores:
        return None, errores

    with transaction.atomic():
        respuesta_encuesta = RespuestaEncuesta.objects.create(
            encuesta=encuesta,
            egresado=egresado,
        )
        for pregunta in preguntas:
            _guardar_pregunta(
                respuesta_encuesta,
                post_data,
                pregunta,
                opciones_cursos_por_pregunta.get(pregunta.pk),
            )
        registrar_evento_auditoria(
            tipo=EventoAuditoriaEncuesta.TIPO_ENVIO_INICIAL,
            respuesta_encuesta=respuesta_encuesta,
            snapshot_despues=serializar_respuestas_legibles(respuesta_encuesta),
            cambios=[],
        )

    return respuesta_encuesta, {}


def validar_y_actualizar_respuestas(
    encuesta: Encuesta,
    egresado: Egresado,
    post_data: Any,
    respuesta_encuesta: RespuestaEncuesta,
) -> Tuple[Optional[RespuestaEncuesta], Dict[str, str]]:
    errores: Dict[str, str] = {}
    preguntas, opciones_cursos_por_pregunta = _preguntas_y_cursos_para_respuesta(
        encuesta,
        egresado,
        post_data,
    )

    for pregunta in preguntas:
        mensaje = _validar_pregunta(
            post_data,
            pregunta,
            opciones_cursos_por_pregunta.get(pregunta.pk),
        )
        if mensaje:
            errores[f'pregunta_{pregunta.pk}'] = mensaje

    if errores:
        return None, errores

    snapshot_antes = serializar_respuestas_legibles(respuesta_encuesta)
    preguntas_ids = {pregunta.pk for pregunta in preguntas}

    with transaction.atomic():
        _eliminar_respuestas_fuera_de_preguntas(respuesta_encuesta, preguntas_ids)
        for pregunta in preguntas:
            _actualizar_pregunta(
                respuesta_encuesta,
                post_data,
                pregunta,
                opciones_cursos_por_pregunta.get(pregunta.pk),
            )
        respuesta_encuesta.actualizada_en = timezone.now()
        respuesta_encuesta.save(update_fields=['actualizada_en'])
        snapshot_despues = serializar_respuestas_legibles(respuesta_encuesta)
        registrar_evento_auditoria(
            tipo=EventoAuditoriaEncuesta.TIPO_EDICION,
            respuesta_encuesta=respuesta_encuesta,
            snapshot_antes=snapshot_antes,
            snapshot_despues=snapshot_despues,
            cambios=calcular_cambios(snapshot_antes, snapshot_despues),
        )

    return respuesta_encuesta, {}


def validar_y_reenviar_respuestas(
    encuesta: Encuesta,
    egresado: Egresado,
    post_data: Any,
    respuesta_encuesta: RespuestaEncuesta,
) -> Tuple[Optional[RespuestaEncuesta], Dict[str, str]]:
    errores: Dict[str, str] = {}
    preguntas, opciones_cursos_por_pregunta = _preguntas_y_cursos_para_respuesta(
        encuesta,
        egresado,
        post_data,
    )

    for pregunta in preguntas:
        mensaje = _validar_pregunta(
            post_data,
            pregunta,
            opciones_cursos_por_pregunta.get(pregunta.pk),
        )
        if mensaje:
            errores[f'pregunta_{pregunta.pk}'] = mensaje

    if errores:
        return None, errores

    snapshot_antes = serializar_respuestas_legibles(respuesta_encuesta)
    preguntas_ids = {pregunta.pk for pregunta in preguntas}

    with transaction.atomic():
        _eliminar_respuestas_fuera_de_preguntas(respuesta_encuesta, preguntas_ids)
        for pregunta in preguntas:
            _actualizar_pregunta(
                respuesta_encuesta,
                post_data,
                pregunta,
                opciones_cursos_por_pregunta.get(pregunta.pk),
            )
        respuesta_encuesta.actualizada_en = timezone.now()
        respuesta_encuesta.save(update_fields=['actualizada_en'])
        snapshot_despues = serializar_respuestas_legibles(respuesta_encuesta)
        registrar_evento_auditoria(
            tipo=EventoAuditoriaEncuesta.TIPO_REENVIO,
            respuesta_encuesta=respuesta_encuesta,
            snapshot_antes=snapshot_antes,
            snapshot_despues=snapshot_despues,
            cambios=calcular_cambios(snapshot_antes, snapshot_despues),
        )
        marcar_obligacion_cumplida(encuesta, egresado)

    return respuesta_encuesta, {}


def mapa_respuestas_guardadas(
    respuesta_encuesta: RespuestaEncuesta,
) -> Dict[int, dict]:
    """Mapa pregunta_id -> datos para plantilla de solo lectura."""
    resultado: Dict[int, dict] = {}

    for rp in respuesta_encuesta.respuestas_preguntas.select_related(
        'pregunta', 'opcion'
    ).prefetch_related(
        'opciones_seleccionadas__opcion',
        'cursos_seleccionados',
    ):
        pregunta_id = rp.pregunta_id
        if rp.pregunta.tipo == Pregunta.TIPO_SELECCION_MULTIPLE_CURSOS:
            cursos = list(
                rp.cursos_seleccionados.order_by('pk').values_list('clave', 'etiqueta')
            )
            resultado[pregunta_id] = {
                'tipo': 'cursos_multiple',
                'claves': [curso[0] for curso in cursos],
                'textos': [curso[1] for curso in cursos],
            }
        elif rp.opcion_id:
            resultado[pregunta_id] = {'tipo': 'unica', 'opcion_id': rp.opcion_id, 'texto': rp.opcion.texto}
        elif rp.valor_texto:
            resultado[pregunta_id] = {'tipo': 'texto', 'valor': rp.valor_texto}
        elif rp.valor_entero is not None:
            resultado[pregunta_id] = {'tipo': 'entero', 'valor': rp.valor_entero}
        elif rp.valor_decimal is not None:
            resultado[pregunta_id] = {'tipo': 'decimal', 'valor': rp.valor_decimal}
        else:
            opciones = list(rp.opciones_seleccionadas.values_list('opcion_id', 'opcion__texto'))
            resultado[pregunta_id] = {
                'tipo': 'multiple',
                'opcion_ids': [o[0] for o in opciones],
                'textos': [o[1] for o in opciones],
            }

    matriz_por_pregunta: Dict[int, Dict[int, dict]] = {}
    for rm in respuesta_encuesta.respuestas_matriz.select_related('fila', 'opcion', 'fila__pregunta'):
        pid = rm.fila.pregunta_id
        matriz_por_pregunta.setdefault(pid, {})[rm.fila_id] = {
            'opcion_id': rm.opcion_id,
            'texto': rm.opcion.texto,
        }

    for pid, celdas in matriz_por_pregunta.items():
        resultado[pid] = {'tipo': 'matriz', 'celdas': celdas}

    return resultado


def _validar_pregunta(
    post_data: Any,
    pregunta: Pregunta,
    opciones_cursos: Optional[List[Dict[str, Any]]] = None,
) -> Optional[str]:
    if pregunta.tipo == Pregunta.TIPO_SELECCION_UNICA:
        return _validar_seleccion_unica(post_data, pregunta)
    if pregunta.tipo == Pregunta.TIPO_SELECCION_MULTIPLE:
        return _validar_seleccion_multiple(post_data, pregunta)
    if pregunta.tipo == Pregunta.TIPO_SELECCION_MULTIPLE_CURSOS:
        return _validar_seleccion_multiple_cursos(
            post_data,
            pregunta,
            opciones_cursos or [],
        )
    if pregunta.tipo == Pregunta.TIPO_MATRIZ_SELECCION:
        return _validar_matriz(post_data, pregunta)
    if pregunta.tipo in (Pregunta.TIPO_TEXTO_LARGO, Pregunta.TIPO_TEXTO_CORTO):
        return _validar_texto(post_data, pregunta)
    if pregunta.tipo == Pregunta.TIPO_ENTERO:
        return _validar_entero(post_data, pregunta)
    if pregunta.tipo == Pregunta.TIPO_DECIMAL:
        return _validar_decimal(post_data, pregunta)
    return None


def _validar_seleccion_unica(post_data: Any, pregunta: Pregunta) -> Optional[str]:
    key = f'pregunta_{pregunta.pk}'
    valor = (post_data.get(key) or '').strip()
    if pregunta.obligatoria and not valor:
        return 'Seleccione una opción.'
    if valor and not _opcion_pertenece(pregunta, valor):
        return 'Opción no válida.'
    return None


def _validar_seleccion_multiple(post_data: Any, pregunta: Pregunta) -> Optional[str]:
    seleccionadas = _opciones_multiple_seleccionadas(post_data, pregunta)
    if pregunta.obligatoria and not seleccionadas:
        return 'Seleccione al menos una opción.'
    ids_validos = set(pregunta.opciones.values_list('pk', flat=True))
    if any(oid not in ids_validos for oid in seleccionadas):
        return 'Opción no válida.'
    return None


def _validar_seleccion_multiple_cursos(
    post_data: Any,
    pregunta: Pregunta,
    opciones: List[Dict[str, Any]],
) -> Optional[str]:
    claves = _claves_cursos_seleccionadas(post_data, pregunta)
    if pregunta.obligatoria and not claves:
        return 'Seleccione al menos una opción.'
    claves_validas = {opcion['clave'] for opcion in opciones}
    if any(clave not in claves_validas for clave in claves):
        return 'Curso seleccionado no válido.'
    if NINGUNO_CLAVE in claves and len(claves) > 1:
        return '«Ninguno» no puede seleccionarse junto con otros cursos.'
    return None


def _validar_matriz(post_data: Any, pregunta: Pregunta) -> Optional[str]:
    filas = list(pregunta.filas_matriz.all())
    ids_columnas = set(pregunta.opciones.values_list('pk', flat=True))
    for fila in filas:
        key = f'matriz_{fila.pk}'
        valor = (post_data.get(key) or '').strip()
        if pregunta.obligatoria and not valor:
            return f'Complete todas las filas de «{pregunta.titulo}».'
        if valor:
            try:
                opcion_id = int(valor)
            except (TypeError, ValueError):
                return 'Respuesta de matriz no válida.'
            if opcion_id not in ids_columnas:
                return 'Columna seleccionada no válida.'
    return None


def _validar_texto(post_data: Any, pregunta: Pregunta) -> Optional[str]:
    key = f'pregunta_{pregunta.pk}'
    valor = (post_data.get(key) or '').strip()
    if pregunta.obligatoria and not valor:
        return 'Este campo es obligatorio.'
    if pregunta.tipo == Pregunta.TIPO_TEXTO_CORTO and pregunta.texto_maximo:
        if len(valor) > pregunta.texto_maximo:
            return f'Máximo {pregunta.texto_maximo} caracteres.'
    return None


def _validar_entero(post_data: Any, pregunta: Pregunta) -> Optional[str]:
    key = f'pregunta_{pregunta.pk}'
    valor = (post_data.get(key) or '').strip()
    if pregunta.obligatoria and not valor:
        return 'Ingrese un número entero.'
    if not valor:
        return None
    try:
        int(valor)
    except (TypeError, ValueError):
        return 'Ingrese un número entero válido.'
    return None


def _validar_decimal(post_data: Any, pregunta: Pregunta) -> Optional[str]:
    key = f'pregunta_{pregunta.pk}'
    valor = (post_data.get(key) or '').strip()
    if pregunta.obligatoria and not valor:
        return 'Ingrese un número.'
    if not valor:
        return None
    try:
        Decimal(valor)
    except (InvalidOperation, TypeError, ValueError):
        return 'Ingrese un número válido.'
    return None


def _guardar_pregunta(
    respuesta_encuesta: RespuestaEncuesta,
    post_data: Any,
    pregunta: Pregunta,
    opciones_cursos: Optional[List[Dict[str, Any]]] = None,
) -> None:
    if pregunta.tipo == Pregunta.TIPO_MATRIZ_SELECCION:
        _guardar_matriz(respuesta_encuesta, post_data, pregunta)
        return

    rp = RespuestaPregunta.objects.create(
        respuesta_encuesta=respuesta_encuesta,
        pregunta=pregunta,
    )

    if pregunta.tipo == Pregunta.TIPO_SELECCION_UNICA:
        valor = (post_data.get(f'pregunta_{pregunta.pk}') or '').strip()
        if valor:
            rp.opcion_id = int(valor)
            rp.save(update_fields=['opcion_id'])
    elif pregunta.tipo == Pregunta.TIPO_SELECCION_MULTIPLE:
        for opcion_id in _opciones_multiple_seleccionadas(post_data, pregunta):
            RespuestaPreguntaOpcion.objects.create(
                respuesta_pregunta=rp,
                opcion_id=opcion_id,
            )
    elif pregunta.tipo == Pregunta.TIPO_SELECCION_MULTIPLE_CURSOS:
        seleccionadas = set(_claves_cursos_seleccionadas(post_data, pregunta))
        for opcion in opciones_cursos or []:
            if opcion['clave'] in seleccionadas:
                RespuestaPreguntaCurso.objects.create(
                    respuesta_pregunta=rp,
                    clave=opcion['clave'],
                    etiqueta=opcion['etiqueta'],
                    es_ninguno=opcion['es_ninguno'],
                )
    elif pregunta.tipo in (Pregunta.TIPO_TEXTO_LARGO, Pregunta.TIPO_TEXTO_CORTO):
        valor = (post_data.get(f'pregunta_{pregunta.pk}') or '').strip()
        if valor:
            rp.valor_texto = valor
            rp.save(update_fields=['valor_texto'])
    elif pregunta.tipo == Pregunta.TIPO_ENTERO:
        valor = (post_data.get(f'pregunta_{pregunta.pk}') or '').strip()
        if valor:
            rp.valor_entero = int(valor)
            rp.save(update_fields=['valor_entero'])
    elif pregunta.tipo == Pregunta.TIPO_DECIMAL:
        valor = (post_data.get(f'pregunta_{pregunta.pk}') or '').strip()
        if valor:
            rp.valor_decimal = Decimal(valor)
            rp.save(update_fields=['valor_decimal'])


def _guardar_matriz(
    respuesta_encuesta: RespuestaEncuesta,
    post_data: Any,
    pregunta: Pregunta,
) -> None:
    for fila in pregunta.filas_matriz.all():
        valor = (post_data.get(f'matriz_{fila.pk}') or '').strip()
        if valor:
            RespuestaMatriz.objects.create(
                respuesta_encuesta=respuesta_encuesta,
                fila=fila,
                opcion_id=int(valor),
            )


def _eliminar_respuestas_fuera_de_preguntas(
    respuesta_encuesta: RespuestaEncuesta,
    preguntas_ids: set[int],
) -> None:
    respuesta_encuesta.respuestas_preguntas.exclude(
        pregunta_id__in=preguntas_ids,
    ).delete()
    filas_ids = FilaMatrizPregunta.objects.filter(
        pregunta_id__in=preguntas_ids,
    ).values_list('pk', flat=True)
    respuesta_encuesta.respuestas_matriz.exclude(
        fila_id__in=filas_ids,
    ).delete()


def _actualizar_pregunta(
    respuesta_encuesta: RespuestaEncuesta,
    post_data: Any,
    pregunta: Pregunta,
    opciones_cursos: Optional[List[Dict[str, Any]]] = None,
) -> None:
    if pregunta.tipo == Pregunta.TIPO_MATRIZ_SELECCION:
        respuesta_encuesta.respuestas_matriz.filter(
            fila__pregunta=pregunta,
        ).delete()
        _guardar_matriz(respuesta_encuesta, post_data, pregunta)
        return

    rp, _ = RespuestaPregunta.objects.get_or_create(
        respuesta_encuesta=respuesta_encuesta,
        pregunta=pregunta,
    )
    rp.opcion = None
    rp.valor_texto = ''
    rp.valor_entero = None
    rp.valor_decimal = None
    rp.save(update_fields=['opcion', 'valor_texto', 'valor_entero', 'valor_decimal'])
    rp.opciones_seleccionadas.all().delete()
    rp.cursos_seleccionados.all().delete()

    if pregunta.tipo == Pregunta.TIPO_SELECCION_UNICA:
        valor = (post_data.get(f'pregunta_{pregunta.pk}') or '').strip()
        if valor:
            rp.opcion_id = int(valor)
            rp.save(update_fields=['opcion'])
    elif pregunta.tipo == Pregunta.TIPO_SELECCION_MULTIPLE:
        for opcion_id in _opciones_multiple_seleccionadas(post_data, pregunta):
            RespuestaPreguntaOpcion.objects.create(
                respuesta_pregunta=rp,
                opcion_id=opcion_id,
            )
    elif pregunta.tipo == Pregunta.TIPO_SELECCION_MULTIPLE_CURSOS:
        seleccionadas = set(_claves_cursos_seleccionadas(post_data, pregunta))
        for opcion in opciones_cursos or []:
            if opcion['clave'] in seleccionadas:
                RespuestaPreguntaCurso.objects.create(
                    respuesta_pregunta=rp,
                    clave=opcion['clave'],
                    etiqueta=opcion['etiqueta'],
                    es_ninguno=opcion['es_ninguno'],
                )
    elif pregunta.tipo in (Pregunta.TIPO_TEXTO_LARGO, Pregunta.TIPO_TEXTO_CORTO):
        valor = (post_data.get(f'pregunta_{pregunta.pk}') or '').strip()
        if valor:
            rp.valor_texto = valor
            rp.save(update_fields=['valor_texto'])
    elif pregunta.tipo == Pregunta.TIPO_ENTERO:
        valor = (post_data.get(f'pregunta_{pregunta.pk}') or '').strip()
        if valor:
            rp.valor_entero = int(valor)
            rp.save(update_fields=['valor_entero'])
    elif pregunta.tipo == Pregunta.TIPO_DECIMAL:
        valor = (post_data.get(f'pregunta_{pregunta.pk}') or '').strip()
        if valor:
            rp.valor_decimal = Decimal(valor)
            rp.save(update_fields=['valor_decimal'])


def _opciones_multiple_seleccionadas(post_data: Any, pregunta: Pregunta) -> List[int]:
    ids: List[int] = []
    for opcion in pregunta.opciones.all():
        key = f'pregunta_{pregunta.pk}_{opcion.pk}'
        if post_data.get(key):
            ids.append(opcion.pk)
    return ids


def _claves_cursos_seleccionadas(post_data: Any, pregunta: Pregunta) -> List[str]:
    prefijo = f'pregunta_{pregunta.pk}_curso_'
    return [
        key[len(prefijo):]
        for key in post_data.keys()
        if key.startswith(prefijo) and post_data.get(key)
    ]


def _opcion_pertenece(pregunta: Pregunta, valor: str) -> bool:
    try:
        opcion_id = int(valor)
    except (TypeError, ValueError):
        return False
    return pregunta.opciones.filter(pk=opcion_id).exists()
