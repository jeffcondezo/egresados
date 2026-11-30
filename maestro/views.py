from functools import wraps
import io
import json
from typing import Optional

from django.contrib import messages
from django.contrib.auth.views import LoginView, LogoutView
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Prefetch, Q
from django.forms import ValidationError as FormValidationError
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_POST

from .bolsa_laboral import puede_ver_bolsa_laboral, publicaciones_visibles
from .constancia_egresado import (
    asegurar_constancia_token,
    contexto_constancia,
    encuestas_obligatorias_pendientes_para_egresado,
    encuestas_pendientes_para_egresado,
    encuestas_visibles_para_egresado,
    etiqueta_trayectoria_constancia,
    puede_descargar_constancia,
)
from .constancia_pdf import generar_constancia_pdf

from .encuesta_edicion import puede_editar_respuesta
from .encuesta_reenvio import (
    CriteriosReenvioEncuesta,
    cancelar_obligacion,
    crear_obligaciones_reenvio,
    egresados_para_reenvio_por_criterios,
    ids_reenvio_pendiente_para_egresado,
    obligaciones_activas_para_encuesta,
    tiene_reenvio_pendiente,
)
from .encuesta_respuestas import (
    mapa_respuestas_guardadas,
    validar_y_actualizar_respuestas,
    validar_y_guardar_respuestas,
    validar_y_reenviar_respuestas,
)
from .encuesta_asistencia import (
    HEADERS_EXCEL_COMPLETADOS,
    HEADERS_EXCEL_PENDIENTES,
    completados_para_encuesta,
    fila_asistencia_excel_row,
    filas_completados,
    filas_completados_pagina,
    filas_pendientes,
    filas_pendientes_pagina,
    pendientes_para_encuesta,
    resumen_asistencia,
)
from .encuesta_visibilidad import (
    preguntas_condicionales_ids,
    reglas_a_json,
    reglas_para_encuesta,
)
from .curso_alumno_sqlserver import opciones_cursos_para_egresado
from .encuesta_reportes import (
    excel_headers_preguntas,
    export_rows_por_respuesta,
    resultados_por_pregunta,
    resumen_encuesta,
)
from .reportes_filtros import (
    aplicar_filtros_respuestas,
    metadata_preguntas,
    normalizar_params,
)
from .forms import (
    ConfiguracionLoginEgresadoForm,
    EgresadoActivacionApellidoForm,
    EgresadoActivacionPasswordForm,
    EgresadoCambiarPasswordForm,
    EgresadoDNForm,
    EgresadoIngresoPasswordForm,
    EgresadoPerfilForm,
    EncuestaForm,
    EncuestaPublicarForm,
    FilaMatrizPreguntaFormSet,
    GestorAuthenticationForm,
    GestorEgresadoCrearForm,
    GestorEgresadoResetPasswordForm,
    EgresadoTrayectoriaFormSet,
    GestorEgresadoEditarForm,
    OpcionPreguntaFormSet,
    PreguntaForm,
    PublicacionBolsaLaboralForm,
    ReglaVisibilidadForm,
    ReenvioEncuestaCriteriosForm,
    UsuarioEscuelaForm,
    validar_filas_matriz_formset,
    validar_opciones_formset,
)
from .encuesta_opciones_plantillas import OPCIONES_PLANTILLAS, sugerencias_autocompletado
from .escuelas_catalogo import obtener_grupos_pregrado, grupos_pregrado_para_ui
from .posgrado_catalogo import programas_posgrado_para_json
from .egresado_export import workbook_usuarios_egresados
from .egresado_sqlserver import (
    SQLServerLookupError,
    buscar_alumnos_para_gestor,
    listar_situaciones_alumno,
    resolver_o_crear_egresado_por_dni,
)
from .escuela_sqlserver import sincronizar_programas_academicos
from .models import (
    ConfiguracionLoginEgresado,
    Egresado,
    EgresadoTrayectoria,
    Encuesta,
    EventoAuditoriaEncuesta,
    FilaMatrizPregunta,
    Gestor,
    ObligacionReenvioEncuesta,
    OpcionPregunta,
    Pregunta,
    ProgramaAcademico,
    PublicacionBolsaLaboral,
    ReglaVisibilidadPregunta,
    RespuestaEncuesta,
    SincronizacionEscuelas,
)
from .utils import normalize_dni

from openpyxl import Workbook


USUARIOS_EGRESADOS_PAGE_SIZE = 20
REPORTE_ASISTENCIA_PAGE_SIZE = 20
REPORTE_TIPO_PREGUNTAS = 'preguntas'
REPORTE_TIPO_COMPLETADOS = 'completados'
REPORTE_TIPO_PENDIENTES = 'pendientes'
REPORTE_TIPOS = {
    REPORTE_TIPO_PREGUNTAS,
    REPORTE_TIPO_COMPLETADOS,
    REPORTE_TIPO_PENDIENTES,
}


def _filtrar_egresados_usuarios(
    *,
    dni: str = '',
    codigo: str = '',
    apellido: str = '',
):
    egresados = Egresado.objects.all().order_by('-pk')

    if dni:
        egresados = egresados.filter(
            Q(dni__icontains=dni) | Q(codigo__icontains=dni)
        )
    if codigo:
        egresados = egresados.filter(
            Q(codigo__icontains=codigo) | Q(dni__icontains=codigo)
        )
    if apellido:
        egresados = egresados.filter(apellido_paterno__icontains=apellido)

    return egresados


def _contexto_pregunta_form(
    encuesta: Encuesta,
    form: PreguntaForm,
    formset: OpcionPreguntaFormSet,
    filas_formset: FilaMatrizPreguntaFormSet,
    *,
    pregunta: Optional[Pregunta] = None,
    opciones_error: Optional[str] = None,
    filas_error: Optional[str] = None,
) -> dict:
    return {
        'dashboard_section': 'encuestas',
        'encuesta': encuesta,
        'form': form,
        'formset': formset,
        'filas_formset': filas_formset,
        'pregunta': pregunta,
        'es_edicion': bool(pregunta),
        'opciones_error': opciones_error,
        'filas_error': filas_error,
        'opciones_plantillas': OPCIONES_PLANTILLAS,
        'opciones_sugerencias': sugerencias_autocompletado(),
    }

SESSION_EGRESADO_DNI = 'egresado_ingreso_dni'
SESSION_EGRESADO_ID = 'egresado_id'


class GestorLoginView(LoginView):
    template_name = 'maestro/gestor_login.html'
    authentication_form = GestorAuthenticationForm
    redirect_authenticated_user = True


class GestorLogoutView(LogoutView):
    next_page = reverse_lazy('maestro:egresado_ingreso_dni')


def gestor_login_required(view_func):
    @wraps(view_func)
    def _wrapped(request: HttpRequest, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('maestro:gestor_login')
        return view_func(request, *args, **kwargs)

    return _wrapped


def gestor_admin_required(view_func):
    @wraps(view_func)
    def _wrapped(request: HttpRequest, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('maestro:gestor_login')
        if not getattr(request.user, 'es_administrador', False):
            raise Http404()
        return view_func(request, *args, **kwargs)

    return _wrapped


def gestor_completo_required(view_func):
    """Bloquea módulos no disponibles para usuarios escuela."""

    @wraps(view_func)
    def _wrapped(request: HttpRequest, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('maestro:gestor_login')
        if getattr(request.user, 'acceso_restringido_escuela', False):
            raise Http404()
        return view_func(request, *args, **kwargs)

    return _wrapped


@gestor_login_required
def gestor_panel(request: HttpRequest) -> HttpResponse:
    return render(
        request,
        'maestro/gestor_panel.html',
        {'dashboard_section': 'inicio'},
    )


@gestor_completo_required
def gestor_indicadores_cobertura(request: HttpRequest) -> HttpResponse:
    import json

    from .indicadores_cobertura import (
        NIVEL_CHOICES,
        anios_disponibles_filtro,
        catalogo_facultades_programas,
        consultar_indicadores,
        filtros_listos_para_cargar,
        parsear_filtros_request,
    )

    filtros = parsear_filtros_request(request.GET)
    cargar = (request.GET.get('cargar') or '').strip() == '1'
    resultado = None
    if cargar and filtros_listos_para_cargar(filtros):
        resultado = consultar_indicadores(filtros)

    catalogo = catalogo_facultades_programas()
    return render(
        request,
        'maestro/gestor_indicadores_cobertura.html',
        {
            'dashboard_section': 'indicadores',
            'filtros': filtros,
            'resultado': resultado,
            'niveles': NIVEL_CHOICES,
            'anios': anios_disponibles_filtro(),
            'catalogo_json': json.dumps(catalogo, ensure_ascii=False),
            'cargar_solicitado': cargar,
        },
    )


@gestor_completo_required
def gestor_indicadores_cobertura_excel(request: HttpRequest) -> HttpResponse:
    from .indicadores_cobertura import (
        consultar_indicadores,
        filtros_listos_para_cargar,
        parsear_filtros_request,
        workbook_indicadores,
    )

    filtros = parsear_filtros_request(request.GET)
    if not filtros_listos_para_cargar(filtros):
        messages.error(request, 'Seleccione nivel y rango de años para exportar.')
        return redirect('maestro:gestor_indicadores_cobertura')
    resultado = consultar_indicadores(filtros)
    if not resultado.sql_disponible:
        messages.error(request, resultado.error or 'No se pudo consultar SQL Server.')
        return redirect('maestro:gestor_indicadores_cobertura')
    wb = workbook_indicadores(resultado)
    return _excel_response(wb, 'indicadores_egresados.xlsx')


@gestor_admin_required
def gestor_config_login_egresado(request: HttpRequest) -> HttpResponse:
    config = ConfiguracionLoginEgresado.get_solo()
    situaciones_catalogo = []
    sql_disponible = True
    try:
        situaciones_catalogo = listar_situaciones_alumno()
    except SQLServerLookupError:
        sql_disponible = False

    if request.method == 'POST':
        form = ConfiguracionLoginEgresadoForm(
            request.POST,
            situaciones_catalogo=situaciones_catalogo,
        )
        if form.is_valid():
            config.situaciones_alumno_permitidas = form.cleaned_data['situaciones_alumno_permitidas']
            config.anio_egreso_desde = form.cleaned_data['anio_egreso_desde']
            config.actualizado_por = request.user
            config.save()
            messages.success(request, 'Configuración actualizada.')
            return redirect('maestro:gestor_config_login_egresado')
    else:
        form = ConfiguracionLoginEgresadoForm(
            initial={
                'situaciones_alumno_permitidas': config.situaciones_alumno_permitidas,
                'anio_egreso_desde': config.anio_egreso_desde,
            },
            situaciones_catalogo=situaciones_catalogo,
        )

    return render(
        request,
        'maestro/gestor_config_login_egresado.html',
        {
            'dashboard_section': 'configuracion',
            'form': form,
            'config': config,
            'sql_disponible': sql_disponible,
        },
    )


@gestor_admin_required
def gestor_escuelas_sync(request: HttpRequest) -> HttpResponse:
    estado = SincronizacionEscuelas.get_solo()
    sql_disponible = True

    if request.method == 'POST':
        try:
            resultado = sincronizar_programas_academicos(gestor=request.user)
            messages.success(
                request,
                (
                    f'Sincronización completada: {resultado.creados} creados, '
                    f'{resultado.actualizados} actualizados, {resultado.desactivados} desactivados. '
                    f'Total activos: {resultado.total}.'
                ),
            )
            return redirect('maestro:gestor_escuelas_sync')
        except SQLServerLookupError:
            sql_disponible = False
            messages.error(
                request,
                'No se pudo conectar a SQL Server. Verifique la configuración e intente nuevamente.',
            )

    programas = ProgramaAcademico.objects.order_by('nivel', 'tipo_posgrado', 'orden', 'nombre')
    conteos = {
        'pregrado': programas.filter(
            nivel=ProgramaAcademico.NIVEL_PREGRADO,
            activo=True,
        ).count(),
        'maestria': programas.filter(
            nivel=ProgramaAcademico.NIVEL_POSGRADO,
            tipo_posgrado=ProgramaAcademico.TIPO_MAESTRIA,
            activo=True,
        ).count(),
        'doctorado': programas.filter(
            nivel=ProgramaAcademico.NIVEL_POSGRADO,
            tipo_posgrado=ProgramaAcademico.TIPO_DOCTORADO,
            activo=True,
        ).count(),
        'segundas_especialidades': programas.filter(
            nivel=ProgramaAcademico.NIVEL_POSGRADO,
            tipo_posgrado=ProgramaAcademico.TIPO_SEGUNDAS_ESPECIALIDADES,
            activo=True,
        ).count(),
        'inactivos': programas.filter(activo=False).count(),
    }

    return render(
        request,
        'maestro/gestor_escuelas_sync.html',
        {
            'dashboard_section': 'escuelas_sync',
            'estado': estado,
            'sql_disponible': sql_disponible,
            'programas': programas,
            'conteos': conteos,
        },
    )


@gestor_admin_required
def gestor_egresados_usuarios(request: HttpRequest) -> HttpResponse:
    dni = normalize_dni(request.GET.get('dni', ''))
    codigo = (request.GET.get('codigo', '') or '').strip()
    apellido = (request.GET.get('apellido', '') or '').strip()

    filtros_aplicados = bool(dni or codigo or apellido)
    egresados = _filtrar_egresados_usuarios(
        dni=dni,
        codigo=codigo,
        apellido=apellido,
    )

    paginator = Paginator(egresados, USUARIOS_EGRESADOS_PAGE_SIZE)
    page_number = request.GET.get('page')
    if filtros_aplicados and not request.GET.get('page'):
        page_number = 1
    page_obj = paginator.get_page(page_number)

    query_params = request.GET.copy()
    query_params.pop('page', None)
    query_string = query_params.urlencode()

    return render(
        request,
        'maestro/gestor_egresados_usuarios.html',
        {
            'dashboard_section': 'usuarios_egresados',
            'page_obj': page_obj,
            'filtros_aplicados': filtros_aplicados,
            'dni_buscado': dni,
            'codigo_buscado': codigo,
            'apellido_buscado': apellido,
            'query_string': query_string,
            'total_filtrado': egresados.count(),
        },
    )


@gestor_admin_required
def gestor_egresados_usuarios_excel(request: HttpRequest) -> HttpResponse:
    dni = normalize_dni(request.GET.get('dni', ''))
    codigo = (request.GET.get('codigo', '') or '').strip()
    apellido = (request.GET.get('apellido', '') or '').strip()
    egresados = (
        _filtrar_egresados_usuarios(dni=dni, codigo=codigo, apellido=apellido)
        .prefetch_related('trayectorias')
    )
    wb = workbook_usuarios_egresados(egresados)
    return _excel_response(wb, 'usuarios_egresados.xlsx')


@gestor_admin_required
def gestor_egresados_completar_claves_sql(request: HttpRequest) -> HttpResponse:
    from .egresado_sqlserver import SQLServerLookupError
    from .egresado_trayectorias import (
        egresados_con_claves_sql_incompletas,
        sincronizar_claves_sql_trayectorias,
        trayectoria_tiene_clave_sql_completa,
    )

    incompletos = egresados_con_claves_sql_incompletas().prefetch_related('trayectorias')
    total_incompletos = incompletos.count()

    if request.method == 'POST':
        ids_raw = request.POST.getlist('egresado_id')
        if request.POST.get('todos') == '1' or not ids_raw:
            seleccion = list(incompletos)
        else:
            ids = [int(pk) for pk in ids_raw if str(pk).isdigit()]
            seleccion = list(incompletos.filter(pk__in=ids))

        if not seleccion:
            messages.warning(request, 'No hay egresados seleccionados para sincronizar.')
            return redirect('maestro:gestor_egresados_completar_claves_sql')

        try:
            resultado = sincronizar_claves_sql_trayectorias(seleccion)
        except SQLServerLookupError:
            messages.error(
                request,
                'No se pudo conectar a SQL Server. Verifique la configuración e intente nuevamente.',
            )
            return redirect('maestro:gestor_egresados_completar_claves_sql')

        if not resultado.sql_disponible and resultado.actualizados_desde_sql == 0:
            messages.error(
                request,
                (
                    f'SQL Server no respondió. Revisados: {resultado.revisados}. '
                    f'Duplicados locales eliminados: {resultado.trayectorias_eliminadas}.'
                ),
            )
        else:
            messages.success(
                request,
                (
                    f'Sincronización de claves SQL: {resultado.revisados} revisados, '
                    f'{resultado.actualizados_desde_sql} actualizados desde SQL, '
                    f'{resultado.sin_datos_sql} sin coincidencia en SQL, '
                    f'{resultado.trayectorias_eliminadas} trayectorias duplicadas eliminadas, '
                    f'{resultado.errores} con error de conexión.'
                ),
            )
        return redirect('maestro:gestor_egresados_completar_claves_sql')

    filas = []
    for egresado in incompletos[:200]:
        trayectorias = list(egresado.trayectorias.all())
        incompletas = [
            t for t in trayectorias if not trayectoria_tiene_clave_sql_completa(t)
        ]
        filas.append(
            {
                'egresado': egresado,
                'n_trayectorias': len(trayectorias),
                'n_incompletas': len(incompletas) if trayectorias else 1,
                'detalle': ', '.join(
                    (
                        (t.escuela or t.programa_posgrado or t.codigo or f'#{t.pk}')
                        for t in (incompletas or trayectorias[:3])
                    )
                )
                or 'Sin trayectorias',
            }
        )

    return render(
        request,
        'maestro/gestor_egresados_completar_claves_sql.html',
        {
            'dashboard_section': 'usuarios_egresados',
            'total_incompletos': total_incompletos,
            'filas': filas,
            'mostrando': len(filas),
        },
    )


@gestor_admin_required
def gestor_egresado_reset_password(request: HttpRequest, pk: int) -> HttpResponse:
    egresado = get_object_or_404(Egresado, pk=pk)

    if request.method == 'POST':
        form = GestorEgresadoResetPasswordForm(request.POST)
        if form.is_valid():
            egresado.set_password(form.cleaned_data['password1'])
            messages.success(
                request,
                f'Contraseña actualizada para {egresado.nombre_completo}.',
            )
            return redirect('maestro:gestor_egresados_usuarios')
    else:
        form = GestorEgresadoResetPasswordForm()

    return render(
        request,
        'maestro/gestor_egresado_reset_password.html',
        {
            'dashboard_section': 'usuarios_egresados',
            'egresado': egresado,
            'form': form,
        },
    )


@gestor_admin_required
def gestor_egresado_crear(request: HttpRequest) -> HttpResponse:
    if request.method == 'POST':
        form = GestorEgresadoCrearForm(request.POST)
        if form.is_valid():
            egresado = form.save()
            from .egresado_trayectorias import asegurar_trayectorias_desde_perfil_plano

            asegurar_trayectorias_desde_perfil_plano(egresado)
            if egresado.tiene_password_configurada:
                messages.success(
                    request,
                    f'Usuario egresado {egresado.nombre_completo} creado con contraseña inicial.',
                )
            else:
                messages.success(
                    request,
                    (
                        f'Usuario egresado {egresado.nombre_completo} creado. '
                        'Activará la cuenta con su apellido paterno en el primer ingreso.'
                    ),
                )
            return redirect('maestro:gestor_egresados_usuarios')
    else:
        form = GestorEgresadoCrearForm()

    return render(
        request,
        'maestro/gestor_egresado_crear.html',
        {
            'dashboard_section': 'usuarios_egresados',
            'form': form,
        },
    )


@gestor_completo_required
def gestor_egresado_editar(request: HttpRequest, pk: int) -> HttpResponse:
    egresado = get_object_or_404(Egresado, pk=pk)
    next_url = (request.GET.get('next') or request.POST.get('next') or '').strip()
    if next_url and not next_url.startswith('/'):
        next_url = ''

    if request.method == 'POST':
        form = GestorEgresadoEditarForm(request.POST, instance=egresado)
        formset = EgresadoTrayectoriaFormSet(request.POST, instance=egresado)
        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                form.save()
                formset.save()
            messages.success(
                request,
                f'Datos actualizados para {egresado.nombre_completo}.',
            )
            if next_url:
                return redirect(next_url)
            return redirect('maestro:gestor_egresado_editar', pk=egresado.pk)
    else:
        form = GestorEgresadoEditarForm(instance=egresado)
        formset = EgresadoTrayectoriaFormSet(instance=egresado)

    volver_url = next_url or reverse('maestro:gestor_egresados_usuarios')
    desde_consulta = 'gestores/alumnos' in (next_url or '')
    return render(
        request,
        'maestro/gestor_egresado_editar.html',
        {
            'dashboard_section': (
                'consulta_alumnos' if desde_consulta else 'usuarios_egresados'
            ),
            'egresado': egresado,
            'form': form,
            'formset': formset,
            'next_url': next_url,
            'volver_url': volver_url,
            'puede_reset_password': getattr(request.user, 'es_administrador', False),
        },
    )


@gestor_admin_required
def gestor_usuarios_escuela_lista(request: HttpRequest) -> HttpResponse:
    usuarios = (
        Gestor.objects.filter(es_usuario_escuela=True)
        .prefetch_related('programas_permitidos')
        .order_by('username')
    )
    return render(
        request,
        'maestro/gestor_usuarios_escuela_lista.html',
        {
            'dashboard_section': 'usuarios_escuela',
            'usuarios': usuarios,
        },
    )


@gestor_admin_required
def gestor_usuario_escuela_crear(request: HttpRequest) -> HttpResponse:
    if request.method == 'POST':
        form = UsuarioEscuelaForm(request.POST)
        if form.is_valid():
            usuario = form.save()
            messages.success(request, f'Usuario escuela «{usuario.username}» creado.')
            return redirect('maestro:gestor_usuarios_escuela_lista')
    else:
        form = UsuarioEscuelaForm()

    return render(
        request,
        'maestro/gestor_usuario_escuela_form.html',
        {
            'dashboard_section': 'usuarios_escuela',
            'form': form,
            'es_edicion': False,
        },
    )


@gestor_admin_required
def gestor_usuario_escuela_editar(request: HttpRequest, pk: int) -> HttpResponse:
    usuario = get_object_or_404(Gestor, pk=pk, es_usuario_escuela=True)
    if request.method == 'POST':
        form = UsuarioEscuelaForm(request.POST, instance=usuario)
        if form.is_valid():
            form.save()
            messages.success(request, f'Usuario escuela «{usuario.username}» actualizado.')
            return redirect('maestro:gestor_usuarios_escuela_lista')
    else:
        form = UsuarioEscuelaForm(instance=usuario)

    return render(
        request,
        'maestro/gestor_usuario_escuela_form.html',
        {
            'dashboard_section': 'usuarios_escuela',
            'form': form,
            'es_edicion': True,
            'usuario_escuela': usuario,
        },
    )


@gestor_login_required
@gestor_completo_required
def gestor_consulta_alumnos(request: HttpRequest) -> HttpResponse:
    dni = normalize_dni(request.GET.get('dni', ''))
    codigo = (request.GET.get('codigo', '') or '').strip()

    filtros_aplicados = bool(dni or codigo)
    alumnos = []
    sql_disponible = True
    config = ConfiguracionLoginEgresado.get_solo()
    situaciones_permitidas = config.situaciones_como_texto()

    if filtros_aplicados:
        try:
            alumnos = buscar_alumnos_para_gestor(
                dni=dni,
                codigo=codigo,
                situaciones_permitidas=situaciones_permitidas,
            )
        except SQLServerLookupError:
            sql_disponible = False

    return render(
        request,
        'maestro/gestor_consulta_alumnos.html',
        {
            'dashboard_section': 'consulta_alumnos',
            'alumnos': alumnos,
            'filtros_aplicados': filtros_aplicados,
            'dni_buscado': dni,
            'codigo_buscado': codigo,
            'sql_disponible': sql_disponible,
            'situaciones_permitidas': situaciones_permitidas,
        },
    )


@gestor_login_required
def gestor_reportes_index(request: HttpRequest) -> HttpResponse:
    encuestas = [
        e
        for e in _encuestas_para_gestor(request.user)
        if e.estado == Encuesta.ESTADO_PUBLICADA
    ]
    reporte_tipo = _reporte_tipo(request.GET.get('tipo', ''))
    return render(
        request,
        'maestro/gestor_reportes_index.html',
        {
            **_contexto_sidebar_reporte(reporte_tipo=reporte_tipo),
            'encuestas': encuestas,
        },
    )


def _get_encuesta_gestor(pk: int, gestor=None) -> Encuesta:
    encuesta = get_object_or_404(Encuesta, pk=pk)
    if gestor is not None and not gestor.puede_gestionar_encuesta(encuesta):
        raise Http404()
    return encuesta


def _encuestas_para_gestor(gestor):
    qs = (
        Encuesta.objects.filter(destino=Encuesta.DESTINO_EGRESADO)
        .annotate(num_preguntas=Count('preguntas'))
        .order_by('-actualizado_en')
    )
    if not getattr(gestor, 'acceso_restringido_escuela', False):
        return qs
    return [encuesta for encuesta in qs if gestor.puede_gestionar_encuesta(encuesta)]


def _reporte_tipo(value: str) -> str:
    tipo = (value or REPORTE_TIPO_PREGUNTAS).strip()
    if tipo not in REPORTE_TIPOS:
        return REPORTE_TIPO_PREGUNTAS
    return tipo


def _contexto_sidebar_reporte(
    *,
    encuesta: Optional[Encuesta] = None,
    reporte_tipo: str = REPORTE_TIPO_PREGUNTAS,
) -> dict:
    return {
        'dashboard_section': 'reportes',
        'reporte_encuesta': encuesta,
        'reporte_tipo': _reporte_tipo(reporte_tipo),
    }


def _query_reporte(request: HttpRequest, **overrides: str) -> str:
    params = request.GET.copy()
    params.pop('page', None)
    for key, value in overrides.items():
        if value:
            params[key] = value
        else:
            params.pop(key, None)
    return params.urlencode()


def _query_filtros_asistencia(request: HttpRequest, *, incluir_fechas: bool = True) -> str:
    params = request.GET.copy()
    for key in ('page', 'vista', 'pregunta', 'tipo', 'opcion', 'contiene', 'fila', 'matriz_opcion'):
        params.pop(key, None)
    if not incluir_fechas:
        params.pop('desde', None)
        params.pop('hasta', None)
    return params.urlencode()


def _redirect_vista_reporte_legacy(request: HttpRequest, pk: int) -> Optional[HttpResponse]:
    vista = (request.GET.get('vista') or '').strip()
    if vista == 'completados':
        destino = reverse('maestro:gestor_encuesta_reporte_completados', args=[pk])
        query = _query_filtros_asistencia(request, incluir_fechas=True)
        return redirect(f'{destino}?{query}' if query else destino)
    if vista == 'pendientes':
        destino = reverse('maestro:gestor_encuesta_reporte_pendientes', args=[pk])
        query = _query_filtros_asistencia(request, incluir_fechas=False)
        return redirect(f'{destino}?{query}' if query else destino)
    return None


def _pagina_reporte(request: HttpRequest, objetos):
    paginator = Paginator(objetos, REPORTE_ASISTENCIA_PAGE_SIZE)
    return paginator.get_page(request.GET.get('page'))


def _excel_response(wb: Workbook, filename: str) -> HttpResponse:
    out = io.BytesIO()
    wb.save(out)
    out.seek(0)

    response = HttpResponse(
        out.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


def _programas_posgrado_json() -> str:
    return json.dumps(programas_posgrado_para_json())


def _grupos_pregrado_json() -> str:
    data = {
        clave: carreras for clave, _, carreras in obtener_grupos_pregrado()
    }
    return json.dumps(data)


def _get_pregunta_encuesta(encuesta_pk: int, pregunta_pk: int, gestor=None) -> Pregunta:
    encuesta = _get_encuesta_gestor(encuesta_pk, gestor)
    return get_object_or_404(encuesta.preguntas, pk=pregunta_pk)


def _redirect_si_no_editable(request: HttpRequest, encuesta: Encuesta) -> Optional[HttpResponse]:
    if encuesta.es_editable:
        return None
    messages.warning(
        request,
        'Esta encuesta está publicada y no puede modificarse.',
    )
    return redirect('maestro:gestor_encuesta_detalle', pk=encuesta.pk)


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


def _guardar_pregunta_completa(
    request: HttpRequest,
    encuesta: Encuesta,
    pregunta: Optional[Pregunta],
) -> HttpResponse:
    instance = pregunta or Pregunta(encuesta=encuesta)
    form = PreguntaForm(request.POST, instance=instance)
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
        except FormValidationError as exc:
            mensaje = exc.messages[0]
            if 'fila' in mensaje.lower() or 'ítem' in mensaje.lower():
                filas_error = mensaje
            else:
                opciones_error = mensaje
            instancia_formset = pregunta if pregunta else None
            formset = OpcionPreguntaFormSet(request.POST, instance=instancia_formset)
            filas_formset = FilaMatrizPreguntaFormSet(request.POST, instance=instancia_formset)
        else:
            if pregunta:
                messages.success(request, 'Pregunta actualizada correctamente.')
            else:
                messages.success(request, 'Pregunta agregada correctamente.')
            return redirect('maestro:gestor_encuesta_editar', pk=encuesta.pk)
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
        'maestro/gestor_pregunta_form.html',
        _contexto_pregunta_form(
            encuesta,
            form,
            formset,
            filas_formset,
            pregunta=pregunta,
            opciones_error=opciones_error,
            filas_error=filas_error,
        ),
    )


def _guardar_pregunta_con_opciones(
    request: HttpRequest,
    encuesta: Encuesta,
    pregunta: Optional[Pregunta],
) -> HttpResponse:
    return _guardar_pregunta_completa(request, encuesta, pregunta)


@gestor_login_required
def gestor_encuestas_lista(request: HttpRequest) -> HttpResponse:
    encuestas = _encuestas_para_gestor(request.user)
    return render(
        request,
        'maestro/gestor_encuestas_lista.html',
        {
            'dashboard_section': 'encuestas',
            'encuestas': encuestas,
        },
    )


@gestor_completo_required
def gestor_encuesta_crear(request: HttpRequest) -> HttpResponse:
    if request.method == 'POST':
        form = EncuestaForm(request.POST, gestor=request.user)
        if form.is_valid():
            encuesta = form.save(commit=False)
            encuesta.creado_por = request.user
            encuesta.save()
            messages.success(request, 'Encuesta creada. Agregue las preguntas.')
            return redirect('maestro:gestor_encuesta_editar', pk=encuesta.pk)
    else:
        form = EncuestaForm(gestor=request.user)

    return render(
        request,
        'maestro/gestor_encuesta_form.html',
        {
            'dashboard_section': 'encuestas',
            'form': form,
            'es_edicion': False,
            'programas_posgrado_json': _programas_posgrado_json(),
            'grupos_pregrado_json': _grupos_pregrado_json(),
            'grupos_pregrado': grupos_pregrado_para_ui(),
        },
    )


@gestor_login_required
def gestor_encuesta_detalle(request: HttpRequest, pk: int) -> HttpResponse:
    encuesta = _get_encuesta_gestor(pk, request.user)

    if request.method == 'POST' and encuesta.estado == Encuesta.ESTADO_PUBLICADA:
        encuesta.permite_edicion_egresado = request.POST.get('permite_edicion_egresado') == 'on'
        encuesta.save(update_fields=['permite_edicion_egresado', 'actualizado_en'])
        messages.success(request, 'Configuración de edición actualizada.')
        return redirect('maestro:gestor_encuesta_detalle', pk=encuesta.pk)

    preguntas = encuesta.preguntas.prefetch_related(
        Prefetch(
            'opciones',
            queryset=OpcionPregunta.objects.order_by('orden', 'pk'),
        ),
        Prefetch(
            'filas_matriz',
            queryset=FilaMatrizPregunta.objects.order_by('orden', 'pk'),
        ),
    )
    reglas = reglas_para_encuesta(encuesta)
    return render(
        request,
        'maestro/gestor_encuesta_detalle.html',
        {
            'dashboard_section': 'encuestas',
            'encuesta': encuesta,
            'preguntas': preguntas,
            'reglas_json': reglas_a_json(reglas),
            'preguntas_condicionales_ids': preguntas_condicionales_ids(reglas),
        },
    )


@gestor_login_required
def gestor_encuesta_reporte(request: HttpRequest, pk: int) -> HttpResponse:
    redireccion = _redirect_vista_reporte_legacy(request, pk)
    if redireccion:
        return redireccion

    encuesta = _get_encuesta_gestor(pk, request.user)
    filtros = normalizar_params(request.GET)
    respuestas_qs = aplicar_filtros_respuestas(encuesta, filtros)
    resumen = resumen_encuesta(encuesta, respuestas_qs=respuestas_qs)
    items = resultados_por_pregunta(encuesta, respuestas_qs=respuestas_qs)
    meta = metadata_preguntas(encuesta)
    asistencia = resumen_asistencia(encuesta, filtros)

    return render(
        request,
        'maestro/gestor_encuesta_reporte.html',
        {
            **_contexto_sidebar_reporte(encuesta=encuesta, reporte_tipo=REPORTE_TIPO_PREGUNTAS),
            'encuesta': encuesta,
            'resumen': resumen,
            'items': items,
            'meta_reportes': meta,
            'filtros': filtros,
            'asistencia': asistencia,
            'limpiar_url': reverse('maestro:gestor_encuesta_reporte', args=[encuesta.pk]),
            'incluir_filtro_pregunta': True,
            'query_string': _query_reporte(request),
        },
    )


@gestor_login_required
def gestor_encuesta_reporte_completados(request: HttpRequest, pk: int) -> HttpResponse:
    encuesta = _get_encuesta_gestor(pk, request.user)
    filtros = normalizar_params(request.GET)
    completados_page = _pagina_reporte(
        request,
        completados_para_encuesta(encuesta, filtros),
    )
    filas = filas_completados_pagina(completados_page)

    return render(
        request,
        'maestro/gestor_encuesta_reporte_completados.html',
        {
            **_contexto_sidebar_reporte(encuesta=encuesta, reporte_tipo=REPORTE_TIPO_COMPLETADOS),
            'encuesta': encuesta,
            'asistencia': resumen_asistencia(encuesta, filtros),
            'meta_reportes': metadata_preguntas(encuesta),
            'filtros': filtros,
            'completados_page': completados_page,
            'filas': filas,
            'limpiar_url': reverse('maestro:gestor_encuesta_reporte_completados', args=[encuesta.pk]),
            'incluir_filtro_pregunta': False,
            'query_string': _query_filtros_asistencia(request, incluir_fechas=True),
        },
    )


@gestor_login_required
def gestor_encuesta_reporte_pendientes(request: HttpRequest, pk: int) -> HttpResponse:
    encuesta = _get_encuesta_gestor(pk, request.user)
    filtros = normalizar_params(request.GET)
    pendientes_page = _pagina_reporte(
        request,
        pendientes_para_encuesta(encuesta, filtros),
    )
    filas = filas_pendientes_pagina(pendientes_page)

    return render(
        request,
        'maestro/gestor_encuesta_reporte_pendientes.html',
        {
            **_contexto_sidebar_reporte(encuesta=encuesta, reporte_tipo=REPORTE_TIPO_PENDIENTES),
            'encuesta': encuesta,
            'asistencia': resumen_asistencia(encuesta, filtros),
            'meta_reportes': metadata_preguntas(encuesta, origen_catalogo='elegibles'),
            'filtros': filtros,
            'pendientes_page': pendientes_page,
            'filas': filas,
            'limpiar_url': reverse('maestro:gestor_encuesta_reporte_pendientes', args=[encuesta.pk]),
            'incluir_filtro_pregunta': False,
            'query_string': _query_filtros_asistencia(request, incluir_fechas=True),
        },
    )


@gestor_login_required
def gestor_encuesta_reporte_data(request: HttpRequest, pk: int) -> JsonResponse:
    encuesta = _get_encuesta_gestor(pk, request.user)
    filtros = normalizar_params(request.GET)
    respuestas_qs = aplicar_filtros_respuestas(encuesta, filtros)
    resumen = resumen_encuesta(encuesta, respuestas_qs=respuestas_qs)
    items = resultados_por_pregunta(encuesta, respuestas_qs=respuestas_qs)

    payload_items = []
    for item in items:
        pregunta = item['pregunta']
        out = {
            'pregunta_id': pregunta.pk,
            'orden': pregunta.orden,
            'titulo': pregunta.titulo,
            'tipo': item.get('tipo'),
            'total_respuestas': item.get('total_respuestas', 0),
        }
        if 'opciones' in item:
            out['opciones'] = item['opciones']
        if 'matriz_filas' in item:
            out['matriz_filas'] = item['matriz_filas']
        if 'respuestas' in item:
            out['respuestas'] = item['respuestas']
            out['respuestas_total'] = item.get('respuestas_total', 0)
        if 'valores' in item:
            out['valores'] = item['valores']
            out['valores_total'] = item.get('valores_total', 0)
        payload_items.append(out)

    return JsonResponse(
        {
            'resumen': {
                'total_respuestas': resumen.total_respuestas,
                'fecha_min': resumen.fecha_min.isoformat() if resumen.fecha_min else None,
                'fecha_max': resumen.fecha_max.isoformat() if resumen.fecha_max else None,
            },
            'items': payload_items,
        }
    )


@gestor_login_required
def gestor_encuesta_reporte_excel(request: HttpRequest, pk: int) -> HttpResponse:
    encuesta = _get_encuesta_gestor(pk, request.user)
    filtros = normalizar_params(request.GET)
    respuestas_qs = aplicar_filtros_respuestas(encuesta, filtros)
    resumen = resumen_encuesta(encuesta, respuestas_qs=respuestas_qs)
    headers_preguntas = excel_headers_preguntas(encuesta)
    filas = export_rows_por_respuesta(encuesta, respuestas_qs=respuestas_qs)

    wb = Workbook()
    ws_resumen = wb.active
    ws_resumen.title = 'Resumen'
    ws_resumen.append(['Encuesta', encuesta.titulo])
    ws_resumen.append(['Estado', encuesta.get_estado_display()])
    ws_resumen.append(['Nivel', encuesta.get_nivel_display()])
    ws_resumen.append(['Alcance', encuesta.alcance_display])
    ws_resumen.append(['Total respuestas', resumen.total_respuestas])
    ws_resumen.append(['Primera respuesta', resumen.fecha_min.isoformat() if resumen.fecha_min else ''])
    ws_resumen.append(['Última respuesta', resumen.fecha_max.isoformat() if resumen.fecha_max else ''])

    ws = wb.create_sheet('Respuestas')
    base_headers = [
        'respuesta_id',
        'fecha_respuesta',
        'hora_respuesta',
        'dni',
        'codigo',
        'apellido_paterno',
        'apellido_materno',
        'nombres',
        'escuela',
    ]
    ws.append(base_headers + [h['label'] for h in headers_preguntas])
    for row in filas:
        ws.append(
            [
                row['respuesta_id'],
                row.get('fecha_respuesta') or '',
                row.get('hora_respuesta') or '',
                row['dni'],
                row.get('codigo') or '',
                row['apellido_paterno'],
                row['apellido_materno'],
                row['nombres'],
                row['escuela'],
            ]
            + [row.get(h['key'], '') for h in headers_preguntas]
        )

    out = io.BytesIO()
    wb.save(out)
    out.seek(0)

    response = HttpResponse(
        out.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = f'attachment; filename=\"reporte_encuesta_{encuesta.pk}.xlsx\"'
    return response


@gestor_login_required
def gestor_encuesta_reporte_completados_excel(request: HttpRequest, pk: int) -> HttpResponse:
    encuesta = _get_encuesta_gestor(pk, request.user)
    filtros = normalizar_params(request.GET)

    wb = Workbook()
    ws = wb.active
    ws.title = 'Completados'
    ws.append(HEADERS_EXCEL_COMPLETADOS)
    for fila in filas_completados(encuesta, filtros):
        ws.append(fila_asistencia_excel_row(fila, incluir_completada=True))

    return _excel_response(wb, f'completados_encuesta_{encuesta.pk}.xlsx')


@gestor_login_required
def gestor_encuesta_reporte_pendientes_excel(request: HttpRequest, pk: int) -> HttpResponse:
    encuesta = _get_encuesta_gestor(pk, request.user)
    filtros = normalizar_params(request.GET)

    wb = Workbook()
    ws = wb.active
    ws.title = 'Pendientes'
    ws.append(HEADERS_EXCEL_PENDIENTES)
    for fila in filas_pendientes(encuesta, filtros):
        ws.append(fila_asistencia_excel_row(fila, incluir_completada=False))

    return _excel_response(wb, f'pendientes_encuesta_{encuesta.pk}.xlsx')


@gestor_login_required
def gestor_encuesta_editar(request: HttpRequest, pk: int) -> HttpResponse:
    encuesta = _get_encuesta_gestor(pk, request.user)
    bloqueo = _redirect_si_no_editable(request, encuesta)
    if bloqueo:
        return bloqueo

    if request.method == 'POST':
        form = EncuestaForm(request.POST, instance=encuesta, gestor=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Datos de la encuesta actualizados.')
            return redirect('maestro:gestor_encuesta_editar', pk=encuesta.pk)
    else:
        form = EncuestaForm(instance=encuesta, gestor=request.user)

    preguntas = encuesta.preguntas.prefetch_related('opciones', 'filas_matriz')
    return render(
        request,
        'maestro/gestor_encuesta_editar.html',
        {
            'dashboard_section': 'encuestas',
            'encuesta': encuesta,
            'form': form,
            'preguntas': preguntas,
            'programas_posgrado_json': _programas_posgrado_json(),
            'grupos_pregrado_json': _grupos_pregrado_json(),
            'grupos_pregrado': grupos_pregrado_para_ui(),
        },
    )


@gestor_completo_required
def gestor_encuesta_publicar(request: HttpRequest, pk: int) -> HttpResponse:
    encuesta = _get_encuesta_gestor(pk, request.user)
    bloqueo = _redirect_si_no_editable(request, encuesta)
    if bloqueo:
        return bloqueo

    if not encuesta.puede_publicarse():
        messages.error(
            request,
            'No se puede publicar: agregue al menos una pregunta válida '
            '(las de selección requieren 2 opciones o más).',
        )
        return redirect('maestro:gestor_encuesta_editar', pk=encuesta.pk)

    preguntas = encuesta.preguntas.prefetch_related('opciones', 'filas_matriz')

    if request.method == 'POST':
        form = EncuestaPublicarForm(encuesta, request.POST)
        if form.is_valid():
            encuesta.alcance = form.cleaned_data['alcance']
            encuesta.escuela = form.cleaned_data.get('escuela') or ''
            encuesta.permite_edicion_egresado = form.cleaned_data.get(
                'permite_edicion_egresado',
                False,
            )
            encuesta.estado = Encuesta.ESTADO_PUBLICADA
            encuesta.save(
                update_fields=[
                    'alcance',
                    'escuela',
                    'permite_edicion_egresado',
                    'estado',
                    'actualizado_en',
                ]
            )
            messages.success(request, 'Encuesta publicada correctamente.')
            return redirect('maestro:gestor_encuesta_detalle', pk=encuesta.pk)
    else:
        form = EncuestaPublicarForm(
            encuesta,
            initial={
                'alcance': encuesta.alcance or Encuesta.ALCANCE_TODOS,
                'escuela': encuesta.escuela,
            },
        )

    return render(
        request,
        'maestro/gestor_encuesta_publicar.html',
        {
            'dashboard_section': 'encuestas',
            'encuesta': encuesta,
            'preguntas': preguntas,
            'form': form,
        },
    )


@gestor_completo_required
@require_POST
def gestor_encuesta_despublicar(request: HttpRequest, pk: int) -> HttpResponse:
    encuesta = _get_encuesta_gestor(pk, request.user)
    if encuesta.estado != Encuesta.ESTADO_PUBLICADA:
        messages.warning(request, 'La encuesta no está publicada.')
        return redirect('maestro:gestor_encuesta_detalle', pk=encuesta.pk)

    encuesta.estado = Encuesta.ESTADO_BORRADOR
    encuesta.save(update_fields=['estado', 'actualizado_en'])
    messages.success(
        request,
        'Encuesta despublicada. Volvió a borrador y ya no es visible para nuevos ingresos de egresados.',
    )
    return redirect('maestro:gestor_encuesta_detalle', pk=encuesta.pk)


@gestor_login_required
def gestor_pregunta_crear(request: HttpRequest, pk: int) -> HttpResponse:
    encuesta = _get_encuesta_gestor(pk, request.user)
    bloqueo = _redirect_si_no_editable(request, encuesta)
    if bloqueo:
        return bloqueo

    if request.method == 'POST':
        return _guardar_pregunta_con_opciones(request, encuesta, None)

    form = PreguntaForm()
    formset = OpcionPreguntaFormSet()
    filas_formset = FilaMatrizPreguntaFormSet()
    return render(
        request,
        'maestro/gestor_pregunta_form.html',
        _contexto_pregunta_form(encuesta, form, formset, filas_formset),
    )


@gestor_login_required
def gestor_pregunta_editar(request: HttpRequest, pk: int, pregunta_pk: int) -> HttpResponse:
    encuesta = _get_encuesta_gestor(pk, request.user)
    bloqueo = _redirect_si_no_editable(request, encuesta)
    if bloqueo:
        return bloqueo

    pregunta = _get_pregunta_encuesta(pk, pregunta_pk, request.user)

    if request.method == 'POST':
        return _guardar_pregunta_con_opciones(request, encuesta, pregunta)

    form = PreguntaForm(instance=pregunta)
    formset = OpcionPreguntaFormSet(instance=pregunta)
    filas_formset = FilaMatrizPreguntaFormSet(instance=pregunta)
    return render(
        request,
        'maestro/gestor_pregunta_form.html',
        _contexto_pregunta_form(encuesta, form, formset, filas_formset, pregunta=pregunta),
    )


@gestor_login_required
@require_POST
def gestor_pregunta_eliminar(request: HttpRequest, pk: int, pregunta_pk: int) -> HttpResponse:
    encuesta = _get_encuesta_gestor(pk, request.user)
    bloqueo = _redirect_si_no_editable(request, encuesta)
    if bloqueo:
        return bloqueo

    pregunta = _get_pregunta_encuesta(pk, pregunta_pk, request.user)
    pregunta.delete()
    messages.success(request, 'Pregunta eliminada.')
    return redirect('maestro:gestor_encuesta_editar', pk=encuesta.pk)


def _reglas_visibilidad_respetan_orden(
    encuesta: Encuesta,
    orden_por_id: dict[int, int],
) -> bool:
    """True si todas las visibles quedan después de su disparadora."""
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
def gestor_pregunta_mover(request: HttpRequest, pk: int, pregunta_pk: int) -> HttpResponse:
    encuesta = _get_encuesta_gestor(pk, request.user)
    bloqueo = _redirect_si_no_editable(request, encuesta)
    if bloqueo:
        return bloqueo

    pregunta = _get_pregunta_encuesta(pk, pregunta_pk, request.user)
    direccion = (request.POST.get('direccion') or '').strip().lower()
    if direccion not in {'arriba', 'abajo'}:
        messages.error(request, 'Dirección de movimiento no válida.')
        return redirect('maestro:gestor_encuesta_editar', pk=encuesta.pk)

    preguntas = list(encuesta.preguntas.order_by('orden', 'pk'))
    try:
        idx = next(i for i, p in enumerate(preguntas) if p.pk == pregunta.pk)
    except StopIteration:
        raise Http404()

    if direccion == 'arriba':
        if idx == 0:
            messages.info(request, 'La pregunta ya está en la primera posición.')
            return redirect('maestro:gestor_encuesta_editar', pk=encuesta.pk)
        vecina = preguntas[idx - 1]
    else:
        if idx >= len(preguntas) - 1:
            messages.info(request, 'La pregunta ya está en la última posición.')
            return redirect('maestro:gestor_encuesta_editar', pk=encuesta.pk)
        vecina = preguntas[idx + 1]

    orden_por_id = {p.pk: p.orden for p in preguntas}
    orden_por_id[pregunta.pk], orden_por_id[vecina.pk] = (
        orden_por_id[vecina.pk],
        orden_por_id[pregunta.pk],
    )
    if not _reglas_visibilidad_respetan_orden(encuesta, orden_por_id):
        messages.error(
            request,
            'No se puede mover: una pregunta condicional quedaría antes o '
            'en la misma posición que su pregunta disparadora.',
        )
        return redirect('maestro:gestor_encuesta_editar', pk=encuesta.pk)

    with transaction.atomic():
        orden_a = pregunta.orden
        orden_b = vecina.orden
        # Evitar colisión temporal si hubiera constraint/unique en el futuro.
        pregunta.orden = 0
        pregunta.save(update_fields=['orden'])
        vecina.orden = orden_a
        vecina.save(update_fields=['orden'])
        pregunta.orden = orden_b
        pregunta.save(update_fields=['orden'])

    messages.success(request, 'Orden de la pregunta actualizado.')
    return redirect('maestro:gestor_encuesta_editar', pk=encuesta.pk)


def _datos_reglas_gestor(encuesta: Encuesta) -> dict:
    preguntas = list(
        encuesta.preguntas.prefetch_related('opciones').order_by('orden', 'pk')
    )
    disparadoras = [p for p in preguntas if p.tipo == Pregunta.TIPO_SELECCION_UNICA]
    opciones_por_pregunta = {
        str(p.pk): [
            {'id': o.pk, 'texto': o.texto}
            for o in p.opciones.all()
        ]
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
    return {
        'opciones_por_pregunta': opciones_por_pregunta,
        'preguntas_posteriores': preguntas_posteriores,
    }


@gestor_login_required
def gestor_encuesta_reglas(request: HttpRequest, pk: int) -> HttpResponse:
    encuesta = _get_encuesta_gestor(pk, request.user)
    bloqueo = _redirect_si_no_editable(request, encuesta)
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
            regla.save()
            regla.preguntas_visibles.set(form.cleaned_data['preguntas_visibles'])
            messages.success(request, 'Regla de visibilidad creada.')
            return redirect('maestro:gestor_encuesta_reglas', pk=encuesta.pk)
    else:
        form = ReglaVisibilidadForm(encuesta)

    datos_js = _datos_reglas_gestor(encuesta)
    return render(
        request,
        'maestro/gestor_encuesta_reglas.html',
        {
            'dashboard_section': 'encuestas',
            'encuesta': encuesta,
            'reglas': reglas,
            'form': form,
            'opciones_por_pregunta': datos_js['opciones_por_pregunta'],
            'preguntas_posteriores': datos_js['preguntas_posteriores'],
        },
    )


@gestor_login_required
@require_POST
def gestor_encuesta_regla_eliminar(
    request: HttpRequest,
    pk: int,
    regla_pk: int,
) -> HttpResponse:
    encuesta = _get_encuesta_gestor(pk, request.user)
    bloqueo = _redirect_si_no_editable(request, encuesta)
    if bloqueo:
        return bloqueo

    regla = get_object_or_404(ReglaVisibilidadPregunta, pk=regla_pk, encuesta=encuesta)
    regla.delete()
    messages.success(request, 'Regla eliminada.')
    return redirect('maestro:gestor_encuesta_reglas', pk=encuesta.pk)


def _iniciar_sesion_egresado(request: HttpRequest, egresado: Egresado) -> None:
    request.session.cycle_key()
    request.session[SESSION_EGRESADO_ID] = egresado.pk
    request.session.pop(SESSION_EGRESADO_DNI, None)


def _egresado_desde_sesion_dni(
    request: HttpRequest,
) -> tuple[Optional[str], Optional[Egresado], bool]:
    dni = request.session.get(SESSION_EGRESADO_DNI)
    if not dni:
        return None, None, False
    try:
        return dni, Egresado.objects.get(dni=dni), False
    except Egresado.DoesNotExist:
        request.session.pop(SESSION_EGRESADO_DNI, None)
        return None, None, True


def _redirect_tras_dni(egresado: Egresado) -> str:
    if egresado.tiene_password_configurada:
        return reverse('maestro:egresado_ingreso_password')
    return reverse('maestro:egresado_activar_cuenta')


def egresado_ingreso_dni(request: HttpRequest) -> HttpResponse:
    if request.session.get(SESSION_EGRESADO_ID):
        return redirect('maestro:egresado_panel')

    if request.method == 'POST':
        form = EgresadoDNForm(request.POST)
        if form.is_valid():
            nd = normalize_dni(form.cleaned_data['dni'])
            resultado = resolver_o_crear_egresado_por_dni(nd)
            if resultado.egresado:
                egresado = resultado.egresado
                request.session[SESSION_EGRESADO_DNI] = nd
                if resultado.creado:
                    messages.info(
                        request,
                        'Hemos registrado sus datos. Active su cuenta para continuar.',
                    )
                elif not egresado.tiene_password_configurada:
                    messages.info(request, 'Active su cuenta para continuar.')
                else:
                    messages.info(request, 'Ingrese su contraseña para continuar.')
                return redirect(_redirect_tras_dni(egresado))
            messages.error(request, resultado.error or 'No hay un egresado registrado con ese DNI.')
    else:
        form = EgresadoDNForm()

    return render(request, 'maestro/egresado_ingreso_dni.html', {'form': form})


def egresado_activar_cuenta(request: HttpRequest) -> HttpResponse:
    if request.session.get(SESSION_EGRESADO_ID):
        return redirect('maestro:egresado_panel')

    dni, egresado, egresado_eliminado = _egresado_desde_sesion_dni(request)
    if not dni or not egresado:
        if egresado_eliminado:
            messages.error(request, 'No hay un egresado registrado con ese DNI.')
        else:
            messages.warning(request, 'Primero ingrese su DNI.')
        return redirect('maestro:egresado_ingreso_dni')

    if egresado.tiene_password_configurada:
        return redirect('maestro:egresado_ingreso_password')

    if request.method == 'POST':
        form = EgresadoActivacionApellidoForm(request.POST)
        if form.is_valid():
            if egresado.coincide_apellido_paterno(form.cleaned_data['apellido_paterno']):
                messages.success(request, 'Apellido verificado. Cree su contraseña para continuar.')
                return render(
                    request,
                    'maestro/egresado_activar_password.html',
                    {
                        'form': EgresadoActivacionPasswordForm(),
                        'dni_mostrado': dni,
                    },
                )
            messages.error(request, 'El apellido paterno no coincide con nuestros registros.')
    else:
        form = EgresadoActivacionApellidoForm()

    return render(
        request,
        'maestro/egresado_activar_cuenta.html',
        {'form': form, 'dni_mostrado': dni},
    )


def egresado_activar_password(request: HttpRequest) -> HttpResponse:
    if request.session.get(SESSION_EGRESADO_ID):
        return redirect('maestro:egresado_panel')

    dni, egresado, egresado_eliminado = _egresado_desde_sesion_dni(request)
    if not dni or not egresado:
        if egresado_eliminado:
            messages.error(request, 'No hay un egresado registrado con ese DNI.')
        else:
            messages.warning(request, 'Primero ingrese su DNI.')
        return redirect('maestro:egresado_ingreso_dni')

    if egresado.tiene_password_configurada:
        return redirect('maestro:egresado_ingreso_password')

    if request.method != 'POST':
        messages.warning(request, 'Primero verifique su apellido paterno.')
        return redirect('maestro:egresado_activar_cuenta')

    form = EgresadoActivacionPasswordForm(request.POST)
    if form.is_valid():
        egresado.set_password(form.cleaned_data['password1'])
        _iniciar_sesion_egresado(request, egresado)
        messages.success(request, 'Cuenta activada. Bienvenido.')
        return redirect('maestro:egresado_panel')

    return render(
        request,
        'maestro/egresado_activar_password.html',
        {'form': form, 'dni_mostrado': dni},
    )


def egresado_ingreso_password(request: HttpRequest) -> HttpResponse:
    if request.session.get(SESSION_EGRESADO_ID):
        return redirect('maestro:egresado_panel')

    dni, egresado, egresado_eliminado = _egresado_desde_sesion_dni(request)
    if not dni or not egresado:
        if egresado_eliminado:
            messages.error(request, 'No hay un egresado registrado con ese DNI.')
        else:
            messages.warning(request, 'Primero ingrese su DNI.')
        return redirect('maestro:egresado_ingreso_dni')

    if not egresado.tiene_password_configurada:
        return redirect('maestro:egresado_activar_cuenta')

    if request.method == 'POST':
        form = EgresadoIngresoPasswordForm(request.POST)
        if form.is_valid():
            if egresado.check_password(form.cleaned_data['password']):
                _iniciar_sesion_egresado(request, egresado)
                messages.success(request, 'Bienvenido.')
                return redirect('maestro:egresado_panel')
            messages.error(request, 'Contraseña incorrecta.')
    else:
        form = EgresadoIngresoPasswordForm()

    return render(
        request,
        'maestro/egresado_ingreso_password.html',
        {'form': form, 'dni_mostrado': dni},
    )


def egresado_ingreso_apellido(request: HttpRequest) -> HttpResponse:
    return redirect('maestro:egresado_activar_cuenta')


def egresado_logout(request: HttpRequest) -> HttpResponse:
    request.session.pop(SESSION_EGRESADO_ID, None)
    request.session.pop(SESSION_EGRESADO_DNI, None)
    messages.info(request, 'Ha cerrado sesión como egresado.')
    return redirect('maestro:egresado_ingreso_dni')


def _egresado_desde_sesion(request: HttpRequest) -> Optional[Egresado]:
    eid = request.session.get(SESSION_EGRESADO_ID)
    if not eid:
        return None
    return Egresado.objects.filter(pk=eid).first()


def _egresado_autenticado(request: HttpRequest) -> Optional[Egresado]:
    egresado = _egresado_desde_sesion(request)
    if not egresado:
        return None
    return egresado


@gestor_login_required
@gestor_completo_required
def gestor_auditoria_index(request: HttpRequest) -> HttpResponse:
    from .utils import normalize_dni

    encuesta_id = (request.GET.get('encuesta') or '').strip()
    dni = normalize_dni((request.GET.get('dni') or '').strip())
    tipo = (request.GET.get('tipo') or '').strip()
    fecha_desde = (request.GET.get('desde') or '').strip()
    fecha_hasta = (request.GET.get('hasta') or '').strip()

    eventos = EventoAuditoriaEncuesta.objects.select_related(
        'egresado',
        'encuesta',
        'respuesta_encuesta',
    )
    if encuesta_id.isdigit():
        eventos = eventos.filter(encuesta_id=int(encuesta_id))
    if dni:
        eventos = eventos.filter(egresado__dni=dni)
    if tipo in dict(EventoAuditoriaEncuesta.TIPO_CHOICES):
        eventos = eventos.filter(tipo=tipo)
    if fecha_desde:
        eventos = eventos.filter(registrado_en__date__gte=fecha_desde)
    if fecha_hasta:
        eventos = eventos.filter(registrado_en__date__lte=fecha_hasta)

    paginator = Paginator(eventos.order_by('-registrado_en', '-pk'), 25)
    page = paginator.get_page(request.GET.get('page'))

    respuestas_egresado = []
    if dni:
        respuestas_qs = RespuestaEncuesta.objects.filter(egresado__dni=dni)
        if encuesta_id.isdigit():
            respuestas_qs = respuestas_qs.filter(encuesta_id=int(encuesta_id))
        respuestas_egresado = (
            respuestas_qs.select_related('encuesta', 'egresado')
            .prefetch_related(
                Prefetch(
                    'eventos_auditoria',
                    queryset=EventoAuditoriaEncuesta.objects.order_by(
                        '-registrado_en',
                        '-pk',
                    ),
                    to_attr='eventos_ordenados',
                ),
            )
            .order_by('-completada_en')
        )

    encuestas_publicadas = Encuesta.objects.filter(
        estado=Encuesta.ESTADO_PUBLICADA,
    ).order_by('titulo')

    return render(
        request,
        'maestro/gestor_auditoria_index.html',
        {
            'dashboard_section': 'auditoria',
            'page_obj': page,
            'eventos': page.object_list,
            'encuestas_publicadas': encuestas_publicadas,
            'respuestas_egresado': respuestas_egresado,
            'filtros': {
                'encuesta': encuesta_id,
                'dni': dni,
                'tipo': tipo,
                'desde': fecha_desde,
                'hasta': fecha_hasta,
            },
        },
    )


@gestor_login_required
@gestor_completo_required
def gestor_auditoria_detalle(request: HttpRequest, pk: int) -> HttpResponse:
    evento = get_object_or_404(
        EventoAuditoriaEncuesta.objects.select_related(
            'egresado',
            'encuesta',
            'respuesta_encuesta',
        ),
        pk=pk,
    )
    return render(
        request,
        'maestro/gestor_auditoria_detalle.html',
        {
            'dashboard_section': 'auditoria',
            'evento': evento,
        },
    )


def egresado_panel(request: HttpRequest) -> HttpResponse:
    egresado = _egresado_autenticado(request)
    if not egresado:
        return redirect('maestro:egresado_ingreso_dni')
    return render(
        request,
        'maestro/egresado_panel.html',
        {'egresado': egresado, 'dashboard_section': 'inicio'},
    )


def egresado_perfil(request: HttpRequest) -> HttpResponse:
    egresado = _egresado_autenticado(request)
    if not egresado:
        return redirect('maestro:egresado_ingreso_dni')
    from .egresado_trayectorias import asegurar_trayectorias_desde_perfil_plano

    asegurar_trayectorias_desde_perfil_plano(egresado)
    trayectorias = list(egresado.trayectorias.all())
    return render(
        request,
        'maestro/egresado_perfil.html',
        {
            'egresado': egresado,
            'trayectorias': trayectorias,
            'dashboard_section': 'perfil',
            'puede_descargar_constancia': puede_descargar_constancia(egresado),
        },
    )


def egresado_cambiar_password(request: HttpRequest) -> HttpResponse:
    egresado = _egresado_autenticado(request)
    if not egresado:
        return redirect('maestro:egresado_ingreso_dni')

    if request.method == 'POST':
        form = EgresadoCambiarPasswordForm(egresado, request.POST)
        if form.is_valid():
            egresado.set_password(form.cleaned_data['password1'])
            messages.success(request, 'Su contraseña se actualizó correctamente.')
            return redirect('maestro:egresado_perfil')
    else:
        form = EgresadoCambiarPasswordForm(egresado)

    return render(
        request,
        'maestro/egresado_cambiar_password.html',
        {
            'egresado': egresado,
            'form': form,
            'dashboard_section': 'perfil',
        },
    )


def egresado_constancia_descargar(request: HttpRequest) -> HttpResponse:
    egresado = _egresado_autenticado(request)
    if not egresado:
        return redirect('maestro:egresado_ingreso_dni')
    if not puede_descargar_constancia(egresado):
        messages.error(
            request,
            'Debe completar todas sus encuestas pendientes antes de descargar la constancia.',
        )
        return redirect('maestro:egresado_perfil')

    from .egresado_trayectorias import asegurar_trayectorias_desde_perfil_plano

    asegurar_trayectorias_desde_perfil_plano(egresado)
    trayectorias = list(egresado.trayectorias.all())
    trayectoria_id = (request.GET.get('trayectoria') or request.POST.get('trayectoria') or '').strip()
    trayectoria: Optional[EgresadoTrayectoria] = None

    if trayectoria_id:
        trayectoria = get_object_or_404(
            EgresadoTrayectoria,
            pk=trayectoria_id,
            egresado=egresado,
        )
    elif len(trayectorias) > 1:
        opciones = [
            {
                'id': t.pk,
                'etiqueta': etiqueta_trayectoria_constancia(t),
                'nivel': t.get_nivel_academico_display(),
                'programa': (
                    (t.programa_posgrado or t.escuela or '').strip()
                    if t.nivel_academico == Egresado.NIVEL_ACADEMICO_POSGRADO
                    else (t.escuela or '').strip()
                )
                or 'No registrado',
                'anio_egreso': t.anio_egreso,
                'facultad': (t.facultad or '').strip(),
            }
            for t in trayectorias
        ]
        return render(
            request,
            'maestro/egresado_constancia_seleccionar.html',
            {
                'egresado': egresado,
                'opciones': opciones,
                'dashboard_section': 'perfil',
            },
        )
    elif len(trayectorias) == 1:
        trayectoria = trayectorias[0]

    token = asegurar_constancia_token(egresado)
    url_verificacion = request.build_absolute_uri(
        reverse('maestro:constancia_publica', kwargs={'token': token})
    )
    pdf_bytes = generar_constancia_pdf(
        contexto_constancia(egresado, trayectoria=trayectoria),
        url_verificacion,
    )
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="constancia-{egresado.dni}.pdf"'
    return response


def constancia_publica(request: HttpRequest, token: str) -> HttpResponse:
    egresado = get_object_or_404(Egresado, constancia_token=token)
    vigente = puede_descargar_constancia(egresado)
    return render(
        request,
        'maestro/constancia_publica.html',
        {
            'egresado': egresado,
            'contexto': contexto_constancia(egresado),
            'vigente': vigente,
        },
    )


def _items_pregunta_respuesta(
    preguntas,
    respuestas_mapa: dict,
    errores_pregunta: dict,
    post_data,
    *,
    egresado: Egresado,
    encuesta: Encuesta,
    solo_lectura: bool,
    modo_edicion: bool = False,
) -> list:
    items = []
    for pregunta in preguntas:
        saved = respuestas_mapa.get(pregunta.pk)
        item = {
            'pregunta': pregunta,
            'error': errores_pregunta.get(f'pregunta_{pregunta.pk}'),
            'saved': saved,
        }
        if (
            pregunta.tipo == Pregunta.TIPO_SELECCION_MULTIPLE_CURSOS
            and not solo_lectura
        ):
            opciones_cursos, sql_disponible = opciones_cursos_para_egresado(
                egresado,
                encuesta,
            )
            item['cursos_opciones'] = opciones_cursos
            item['cursos_sql_disponible'] = sql_disponible
            item['cursos_solo_ninguno'] = len(opciones_cursos) == 1
            if post_data:
                prefijo = f'pregunta_{pregunta.pk}_curso_'
                item['post_cursos_claves'] = [
                    key[len(prefijo):]
                    for key in post_data.keys()
                    if key.startswith(prefijo) and post_data.get(key)
                ]
            elif modo_edicion and saved and saved.get('tipo') == 'cursos_multiple':
                item['post_cursos_claves'] = saved.get('claves', [])
        if pregunta.tipo == Pregunta.TIPO_MATRIZ_SELECCION:
            seleccion_por_fila = {}
            if saved and saved.get('tipo') == 'matriz':
                for fila_id, celda in saved.get('celdas', {}).items():
                    seleccion_por_fila[int(fila_id)] = celda.get('opcion_id')
            if post_data and not solo_lectura:
                for fila in pregunta.filas_matriz.all():
                    raw = (post_data.get(f'matriz_{fila.pk}') or '').strip()
                    if raw:
                        seleccion_por_fila[fila.pk] = int(raw)
            item['matriz_filas'] = [
                {
                    'fila': fila,
                    'opcion_id': seleccion_por_fila.get(fila.pk),
                }
                for fila in pregunta.filas_matriz.all()
            ]
        if post_data and not solo_lectura:
            item['post_valor'] = post_data.get(f'pregunta_{pregunta.pk}', '')
            if pregunta.tipo == Pregunta.TIPO_SELECCION_MULTIPLE:
                item['post_check_ids'] = [
                    opcion.pk
                    for opcion in pregunta.opciones.all()
                    if post_data.get(f'pregunta_{pregunta.pk}_{opcion.pk}')
                ]
        elif modo_edicion and saved and not solo_lectura:
            if saved.get('tipo') == 'unica':
                item['post_valor'] = str(saved.get('opcion_id', ''))
            elif saved.get('tipo') in ('texto', 'entero', 'decimal'):
                item['post_valor'] = saved.get('valor', '')
            elif saved.get('tipo') == 'multiple':
                item['post_check_ids'] = saved.get('opcion_ids', [])
        items.append(item)
    return items


def _get_encuesta_egresado(pk: int, egresado: Egresado) -> Encuesta:
    encuesta = get_object_or_404(Encuesta, pk=pk)
    respondio = RespuestaEncuesta.objects.filter(
        encuesta=encuesta,
        egresado=egresado,
    ).exists()
    if respondio and encuesta.estado != Encuesta.ESTADO_PUBLICADA:
        return encuesta
    if encuesta.estado != Encuesta.ESTADO_PUBLICADA:
        raise Http404('Encuesta no disponible.')
    if not encuesta.visible_para_egresado(egresado):
        raise Http404('Encuesta no disponible.')
    return encuesta


def egresado_encuestas_lista(request: HttpRequest) -> HttpResponse:
    egresado = _egresado_autenticado(request)
    if not egresado:
        return redirect('maestro:egresado_ingreso_dni')

    encuestas = encuestas_visibles_para_egresado(egresado)
    encuestas_editables_ids = [
        encuesta.pk
        for encuesta in encuestas
        if puede_editar_respuesta(encuesta, egresado)
    ]
    encuestas_reenvio_pendientes_ids = ids_reenvio_pendiente_para_egresado(egresado)
    return render(
        request,
        'maestro/egresado_encuestas_lista.html',
        {
            'egresado': egresado,
            'dashboard_section': 'encuestas',
            'encuestas': encuestas,
            'encuestas_editables_ids': encuestas_editables_ids,
            'encuestas_reenvio_pendientes_ids': encuestas_reenvio_pendientes_ids,
        },
    )


def egresado_encuesta_responder(request: HttpRequest, pk: int) -> HttpResponse:
    egresado = _egresado_autenticado(request)
    if not egresado:
        return redirect('maestro:egresado_ingreso_dni')

    encuesta = _get_encuesta_egresado(pk, egresado)
    respuesta_guardada = RespuestaEncuesta.objects.filter(
        encuesta=encuesta,
        egresado=egresado,
    ).first()

    preguntas = encuesta.preguntas.prefetch_related(
        Prefetch(
            'opciones',
            queryset=OpcionPregunta.objects.order_by('orden', 'pk'),
        ),
        Prefetch(
            'filas_matriz',
            queryset=FilaMatrizPregunta.objects.order_by('orden', 'pk'),
        ),
    )
    preguntas = [p for p in preguntas if p.visible_para_egresado(egresado)]
    reglas = reglas_para_encuesta(encuesta)
    reglas_json = reglas_a_json(reglas)
    condicionales_ids = preguntas_condicionales_ids(reglas)

    errores_pregunta: dict = {}
    modo_reenvio = tiene_reenvio_pendiente(encuesta, egresado)
    modo_edicion = (
        bool(respuesta_guardada)
        and not modo_reenvio
        and puede_editar_respuesta(encuesta, egresado)
    )
    solo_lectura = respuesta_guardada is not None and not modo_edicion and not modo_reenvio

    if request.method == 'POST' and not solo_lectura:
        if modo_reenvio and respuesta_guardada:
            respuesta_guardada, errores_pregunta = validar_y_reenviar_respuestas(
                encuesta,
                egresado,
                request.POST,
                respuesta_guardada,
            )
            if respuesta_guardada and not errores_pregunta:
                messages.success(request, 'Encuesta reenviada correctamente.')
                return redirect('maestro:egresado_encuesta_responder', pk=encuesta.pk)
        elif modo_edicion and respuesta_guardada:
            respuesta_guardada, errores_pregunta = validar_y_actualizar_respuestas(
                encuesta,
                egresado,
                request.POST,
                respuesta_guardada,
            )
            if respuesta_guardada and not errores_pregunta:
                messages.success(request, 'Respuestas actualizadas correctamente.')
                return redirect('maestro:egresado_encuesta_responder', pk=encuesta.pk)
        else:
            respuesta_guardada, errores_pregunta = validar_y_guardar_respuestas(
                encuesta,
                egresado,
                request.POST,
            )
            if respuesta_guardada:
                messages.success(request, 'Encuesta enviada correctamente.')
                return redirect('maestro:egresado_encuesta_responder', pk=encuesta.pk)
        modo_reenvio = tiene_reenvio_pendiente(encuesta, egresado)
        modo_edicion = (
            bool(respuesta_guardada)
            and not modo_reenvio
            and puede_editar_respuesta(encuesta, egresado)
        )
        solo_lectura = respuesta_guardada is not None and not modo_edicion and not modo_reenvio

    respuestas_mapa = {}
    if respuesta_guardada:
        respuestas_mapa = mapa_respuestas_guardadas(respuesta_guardada)

    preguntas_items = _items_pregunta_respuesta(
        preguntas,
        respuestas_mapa,
        errores_pregunta,
        request.POST if errores_pregunta else None,
        egresado=egresado,
        encuesta=encuesta,
        solo_lectura=solo_lectura,
        modo_edicion=modo_edicion or modo_reenvio,
    )

    return render(
        request,
        'maestro/egresado_encuesta_responder.html',
        {
            'egresado': egresado,
            'dashboard_section': 'encuestas',
            'encuesta': encuesta,
            'preguntas_items': preguntas_items,
            'solo_lectura': solo_lectura,
            'modo_edicion': modo_edicion,
            'modo_reenvio': modo_reenvio,
            'respuesta_guardada': respuesta_guardada,
            'reglas_json': reglas_json,
            'preguntas_condicionales_ids': condicionales_ids,
        },
    )


def egresado_perfil_editar(request: HttpRequest) -> HttpResponse:
    egresado = _egresado_autenticado(request)
    if not egresado:
        return redirect('maestro:egresado_ingreso_dni')

    if request.method == 'POST':
        form = EgresadoPerfilForm(request.POST, instance=egresado)
        if form.is_valid():
            egresado_guardado = form.save(commit=False)
            egresado_guardado.datos_actualizados_en = timezone.now()
            egresado_guardado.save()
            messages.success(request, 'Perfil actualizado correctamente.')
            return redirect('maestro:egresado_perfil')
    else:
        form = EgresadoPerfilForm(instance=egresado)

    return render(
        request,
        'maestro/egresado_perfil_editar.html',
        {
            'egresado': egresado,
            'form': form,
            'dashboard_section': 'perfil',
        },
    )


def _criterios_reenvio_desde_form(form: ReenvioEncuestaCriteriosForm) -> CriteriosReenvioEncuesta:
    data = form.cleaned_data
    return CriteriosReenvioEncuesta(
        escuela=data.get('escuela') or '',
        carreras_pregrado=tuple(data.get('carreras_pregrado') or ()),
        tipo_posgrado=data.get('tipo_posgrado') or '',
        programas_posgrado=tuple(data.get('programas_posgrado') or ()),
    )


@gestor_login_required
@gestor_completo_required
def gestor_bolsa_laboral_lista(request: HttpRequest) -> HttpResponse:
    publicaciones = PublicacionBolsaLaboral.objects.order_by('-actualizado_en')
    return render(
        request,
        'maestro/gestor_bolsa_laboral_lista.html',
        {
            'dashboard_section': 'bolsa_laboral',
            'publicaciones': publicaciones,
        },
    )


@gestor_login_required
@gestor_completo_required
def gestor_bolsa_laboral_crear(request: HttpRequest) -> HttpResponse:
    if request.method == 'POST':
        form = PublicacionBolsaLaboralForm(request.POST, request.FILES)
        if form.is_valid():
            publicacion = form.save(commit=False)
            publicacion.creado_por = request.user
            publicacion.save()
            messages.success(request, 'Publicación creada.')
            return redirect('maestro:gestor_bolsa_laboral_editar', pk=publicacion.pk)
    else:
        form = PublicacionBolsaLaboralForm()

    return render(
        request,
        'maestro/gestor_bolsa_laboral_form.html',
        {
            'dashboard_section': 'bolsa_laboral',
            'form': form,
            'es_edicion': False,
        },
    )


@gestor_login_required
@gestor_completo_required
def gestor_bolsa_laboral_editar(request: HttpRequest, pk: int) -> HttpResponse:
    publicacion = get_object_or_404(PublicacionBolsaLaboral, pk=pk)
    if request.method == 'POST':
        form = PublicacionBolsaLaboralForm(
            request.POST,
            request.FILES,
            instance=publicacion,
        )
        if form.is_valid():
            form.save()
            messages.success(request, 'Publicación actualizada.')
            return redirect('maestro:gestor_bolsa_laboral_lista')
    else:
        form = PublicacionBolsaLaboralForm(instance=publicacion)

    return render(
        request,
        'maestro/gestor_bolsa_laboral_form.html',
        {
            'dashboard_section': 'bolsa_laboral',
            'form': form,
            'publicacion': publicacion,
            'es_edicion': True,
        },
    )


@gestor_login_required
@gestor_completo_required
@require_POST
def gestor_bolsa_laboral_publicar(request: HttpRequest, pk: int) -> HttpResponse:
    publicacion = get_object_or_404(PublicacionBolsaLaboral, pk=pk)
    publicacion.estado = PublicacionBolsaLaboral.ESTADO_PUBLICADA
    publicacion.save(update_fields=['estado', 'actualizado_en'])
    messages.success(request, 'Publicación publicada en bolsa laboral.')
    return redirect('maestro:gestor_bolsa_laboral_lista')


@gestor_login_required
@gestor_completo_required
@require_POST
def gestor_bolsa_laboral_eliminar(request: HttpRequest, pk: int) -> HttpResponse:
    publicacion = get_object_or_404(PublicacionBolsaLaboral, pk=pk)
    publicacion.delete()
    messages.success(request, 'Publicación eliminada.')
    return redirect('maestro:gestor_bolsa_laboral_lista')


def egresado_bolsa_laboral_lista(request: HttpRequest) -> HttpResponse:
    egresado = _egresado_autenticado(request)
    if not egresado:
        return redirect('maestro:egresado_ingreso_dni')

    al_dia = puede_ver_bolsa_laboral(egresado)
    return render(
        request,
        'maestro/egresado_bolsa_laboral_lista.html',
        {
            'egresado': egresado,
            'dashboard_section': 'bolsa_laboral',
            'al_dia': al_dia,
            'encuestas_pendientes': (
                encuestas_obligatorias_pendientes_para_egresado(egresado) if not al_dia else []
            ),
            'publicaciones': publicaciones_visibles() if al_dia else [],
        },
    )


def egresado_bolsa_laboral_detalle(request: HttpRequest, pk: int) -> HttpResponse:
    egresado = _egresado_autenticado(request)
    if not egresado:
        return redirect('maestro:egresado_ingreso_dni')

    if not puede_ver_bolsa_laboral(egresado):
        messages.error(
            request,
            'Complete sus encuestas obligatorias pendientes para acceder a la bolsa laboral.',
        )
        return redirect('maestro:egresado_bolsa_laboral_lista')

    publicacion = get_object_or_404(
        PublicacionBolsaLaboral,
        pk=pk,
        estado=PublicacionBolsaLaboral.ESTADO_PUBLICADA,
    )
    return render(
        request,
        'maestro/egresado_bolsa_laboral_detalle.html',
        {
            'egresado': egresado,
            'dashboard_section': 'bolsa_laboral',
            'publicacion': publicacion,
        },
    )


@gestor_login_required
def gestor_encuesta_reenvio(request: HttpRequest, pk: int) -> HttpResponse:
    encuesta = _get_encuesta_gestor(pk, request.user)
    if encuesta.estado != Encuesta.ESTADO_PUBLICADA:
        messages.error(request, 'Solo puede gestionar reenvíos en encuestas publicadas.')
        return redirect('maestro:gestor_encuesta_detalle', pk=encuesta.pk)

    form = ReenvioEncuestaCriteriosForm()
    preview_count = None
    if request.method == 'POST' and request.POST.get('accion') == 'preview':
        form = ReenvioEncuestaCriteriosForm(request.POST)
        if form.is_valid():
            criterios = _criterios_reenvio_desde_form(form)
            preview_count = len(egresados_para_reenvio_por_criterios(encuesta, criterios))
    elif request.method == 'POST' and request.POST.get('accion') == 'aplicar':
        form = ReenvioEncuestaCriteriosForm(request.POST)
        if form.is_valid():
            criterios = _criterios_reenvio_desde_form(form)
            egresados = egresados_para_reenvio_por_criterios(encuesta, criterios)
            creadas = crear_obligaciones_reenvio(
                encuesta,
                egresados,
                origen=ObligacionReenvioEncuesta.ORIGEN_CRITERIO,
                gestor=request.user,
            )
            messages.success(
                request,
                f'Se registraron {creadas} obligación(es) de reenvío por criterios.',
            )
            return redirect('maestro:gestor_encuesta_reenvio', pk=encuesta.pk)

    obligaciones = obligaciones_activas_para_encuesta(encuesta)
    return render(
        request,
        'maestro/gestor_encuesta_reenvio.html',
        {
            'dashboard_section': 'encuestas',
            'encuesta': encuesta,
            'form': form,
            'preview_count': preview_count,
            'obligaciones': obligaciones,
            'programas_posgrado_json': _programas_posgrado_json(),
            'grupos_pregrado_json': _grupos_pregrado_json(),
            'grupos_pregrado': grupos_pregrado_para_ui(),
        },
    )


@gestor_login_required
@require_POST
def gestor_encuesta_reenvio_cancelar(request: HttpRequest, pk: int, obligacion_pk: int) -> HttpResponse:
    encuesta = _get_encuesta_gestor(pk, request.user)
    obligacion = get_object_or_404(
        ObligacionReenvioEncuesta,
        pk=obligacion_pk,
        encuesta=encuesta,
        activa=True,
        cumplida_en__isnull=True,
    )
    cancelar_obligacion(obligacion.pk)
    messages.success(request, f'Reenvío cancelado para {obligacion.egresado.dni}.')
    return redirect('maestro:gestor_encuesta_reenvio', pk=encuesta.pk)


@gestor_login_required
@require_POST
def gestor_encuesta_reporte_completados_reenvio(request: HttpRequest, pk: int) -> HttpResponse:
    encuesta = _get_encuesta_gestor(pk, request.user)
    if encuesta.estado != Encuesta.ESTADO_PUBLICADA:
        messages.error(request, 'La encuesta debe estar publicada.')
        return redirect('maestro:gestor_encuesta_detalle', pk=encuesta.pk)

    egresado_ids = [int(value) for value in request.POST.getlist('egresado_ids') if value.isdigit()]
    if not egresado_ids:
        messages.error(request, 'Seleccione al menos un egresado.')
        return redirect('maestro:gestor_encuesta_reporte_completados', pk=encuesta.pk)

    egresados = list(
        Egresado.objects.filter(pk__in=egresado_ids).order_by('apellido_paterno', 'dni')
    )
    creadas = crear_obligaciones_reenvio(
        encuesta,
        egresados,
        origen=ObligacionReenvioEncuesta.ORIGEN_MANUAL,
        gestor=request.user,
    )
    messages.success(
        request,
        f'Se registraron {creadas} obligación(es) de reenvío manual.',
    )
    return redirect('maestro:gestor_encuesta_reporte_completados', pk=encuesta.pk)
