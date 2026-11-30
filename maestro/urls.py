from django.urls import path

from . import indicadores_institucionales_views as ind_views
from . import licenciamiento_views as lic_views
from . import views
from . import views_encuestas_empleador as emp_views

app_name = 'maestro'

urlpatterns = [
    path('', views.egresado_ingreso_dni, name='egresado_ingreso_dni'),
    path('activar/', views.egresado_activar_cuenta, name='egresado_activar_cuenta'),
    path('activar-password/', views.egresado_activar_password, name='egresado_activar_password'),
    path('ingreso-password/', views.egresado_ingreso_password, name='egresado_ingreso_password'),
    path('acceso/gestores/', views.GestorLoginView.as_view(), name='gestor_login'),
    path('gestores/login/', views.GestorLoginView.as_view()),
    path('gestores/logout/', views.GestorLogoutView.as_view(), name='gestor_logout'),
    path('gestores/panel/', views.gestor_panel, name='gestor_panel'),
    path(
        'gestores/indicadores/',
        views.gestor_indicadores_cobertura,
        name='gestor_indicadores_cobertura',
    ),
    path(
        'gestores/indicadores/excel/',
        views.gestor_indicadores_cobertura_excel,
        name='gestor_indicadores_cobertura_excel',
    ),
    path(
        'gestores/indicadores-institucionales/',
        ind_views.indicadores_lista,
        name='gestor_indicadores_institucionales',
    ),
    path(
        'gestores/indicadores-institucionales/nuevo/',
        ind_views.indicador_crear,
        name='gestor_indicador_institucional_crear',
    ),
    path(
        'gestores/indicadores-institucionales/<int:pk>/',
        ind_views.indicador_detalle,
        name='gestor_indicador_institucional_detalle',
    ),
    path(
        'gestores/indicadores-institucionales/<int:pk>/editar/',
        ind_views.indicador_editar,
        name='gestor_indicador_institucional_editar',
    ),
    path(
        'gestores/indicadores-institucionales/<int:pk>/eliminar/',
        ind_views.indicador_eliminar,
        name='gestor_indicador_institucional_eliminar',
    ),
    path(
        'gestores/indicadores-institucionales/<int:pk>/excel/',
        ind_views.indicador_excel,
        name='gestor_indicador_institucional_excel',
    ),
    path(
        'gestores/indicadores-institucionales/api/encuestas/<int:encuesta_id>/preguntas/',
        ind_views.api_preguntas_encuesta,
        name='gestor_indicador_api_preguntas',
    ),
    path(
        'gestores/indicadores-institucionales/tableros/nuevo/',
        ind_views.tablero_crear,
        name='gestor_tablero_indicadores_crear',
    ),
    path(
        'gestores/indicadores-institucionales/tableros/<int:pk>/',
        ind_views.tablero_detalle,
        name='gestor_tablero_indicadores_detalle',
    ),
    path(
        'gestores/indicadores-institucionales/tableros/<int:pk>/editar/',
        ind_views.tablero_editar,
        name='gestor_tablero_indicadores_editar',
    ),
    path(
        'gestores/indicadores-institucionales/tableros/<int:pk>/excel/',
        ind_views.tablero_excel,
        name='gestor_tablero_indicadores_excel',
    ),
    path(
        'gestores/licenciamiento/',
        lic_views.licenciamiento_index,
        name='gestor_licenciamiento',
    ),
    path(
        'gestores/licenciamiento/excel/',
        lic_views.licenciamiento_excel,
        name='gestor_licenciamiento_excel',
    ),
    path(
        'gestores/configuracion/login-egresado/',
        views.gestor_config_login_egresado,
        name='gestor_config_login_egresado',
    ),
    path(
        'gestores/configuracion/escuelas/',
        views.gestor_escuelas_sync,
        name='gestor_escuelas_sync',
    ),
    path(
        'gestores/usuarios-egresados/',
        views.gestor_egresados_usuarios,
        name='gestor_egresados_usuarios',
    ),
    path(
        'gestores/usuarios-egresados/excel/',
        views.gestor_egresados_usuarios_excel,
        name='gestor_egresados_usuarios_excel',
    ),
    path(
        'gestores/usuarios-egresados/completar-claves-sql/',
        views.gestor_egresados_completar_claves_sql,
        name='gestor_egresados_completar_claves_sql',
    ),
    path(
        'gestores/usuarios-egresados/nuevo/',
        views.gestor_egresado_crear,
        name='gestor_egresado_crear',
    ),
    path(
        'gestores/usuarios-egresados/<int:pk>/editar/',
        views.gestor_egresado_editar,
        name='gestor_egresado_editar',
    ),
    path(
        'gestores/usuarios-egresados/<int:pk>/password/',
        views.gestor_egresado_reset_password,
        name='gestor_egresado_reset_password',
    ),
    path(
        'gestores/usuarios-escuela/',
        views.gestor_usuarios_escuela_lista,
        name='gestor_usuarios_escuela_lista',
    ),
    path(
        'gestores/usuarios-escuela/nuevo/',
        views.gestor_usuario_escuela_crear,
        name='gestor_usuario_escuela_crear',
    ),
    path(
        'gestores/usuarios-escuela/<int:pk>/editar/',
        views.gestor_usuario_escuela_editar,
        name='gestor_usuario_escuela_editar',
    ),
    path('gestores/alumnos/', views.gestor_consulta_alumnos, name='gestor_consulta_alumnos'),
    path('gestores/reportes/', views.gestor_reportes_index, name='gestor_reportes_index'),
    path('gestores/auditoria/', views.gestor_auditoria_index, name='gestor_auditoria_index'),
    path(
        'gestores/auditoria/<int:pk>/',
        views.gestor_auditoria_detalle,
        name='gestor_auditoria_detalle',
    ),
    path('gestores/encuestas/', views.gestor_encuestas_lista, name='gestor_encuestas_lista'),
    path('gestores/encuestas/nueva/', views.gestor_encuesta_crear, name='gestor_encuesta_crear'),
    path('gestores/encuestas/<int:pk>/', views.gestor_encuesta_detalle, name='gestor_encuesta_detalle'),
    path('gestores/encuestas/<int:pk>/reporte/', views.gestor_encuesta_reporte, name='gestor_encuesta_reporte'),
    path(
        'gestores/encuestas/<int:pk>/reporte/completados/',
        views.gestor_encuesta_reporte_completados,
        name='gestor_encuesta_reporte_completados',
    ),
    path(
        'gestores/encuestas/<int:pk>/reporte/pendientes/',
        views.gestor_encuesta_reporte_pendientes,
        name='gestor_encuesta_reporte_pendientes',
    ),
    path(
        'gestores/encuestas/<int:pk>/reporte/data/',
        views.gestor_encuesta_reporte_data,
        name='gestor_encuesta_reporte_data',
    ),
    path(
        'gestores/encuestas/<int:pk>/reporte/excel/',
        views.gestor_encuesta_reporte_excel,
        name='gestor_encuesta_reporte_excel',
    ),
    path(
        'gestores/encuestas/<int:pk>/reporte/completados/excel/',
        views.gestor_encuesta_reporte_completados_excel,
        name='gestor_encuesta_reporte_completados_excel',
    ),
    path(
        'gestores/encuestas/<int:pk>/reporte/pendientes/excel/',
        views.gestor_encuesta_reporte_pendientes_excel,
        name='gestor_encuesta_reporte_pendientes_excel',
    ),
    path('gestores/encuestas/<int:pk>/editar/', views.gestor_encuesta_editar, name='gestor_encuesta_editar'),
    path(
        'gestores/encuestas/<int:pk>/publicar/',
        views.gestor_encuesta_publicar,
        name='gestor_encuesta_publicar',
    ),
    path(
        'gestores/encuestas/<int:pk>/despublicar/',
        views.gestor_encuesta_despublicar,
        name='gestor_encuesta_despublicar',
    ),
    path(
        'gestores/encuestas/<int:pk>/reglas/',
        views.gestor_encuesta_reglas,
        name='gestor_encuesta_reglas',
    ),
    path(
        'gestores/encuestas/<int:pk>/reglas/<int:regla_pk>/eliminar/',
        views.gestor_encuesta_regla_eliminar,
        name='gestor_encuesta_regla_eliminar',
    ),
    path(
        'gestores/encuestas/<int:pk>/preguntas/nueva/',
        views.gestor_pregunta_crear,
        name='gestor_pregunta_crear',
    ),
    path(
        'gestores/encuestas/<int:pk>/preguntas/<int:pregunta_pk>/editar/',
        views.gestor_pregunta_editar,
        name='gestor_pregunta_editar',
    ),
    path(
        'gestores/encuestas/<int:pk>/preguntas/<int:pregunta_pk>/eliminar/',
        views.gestor_pregunta_eliminar,
        name='gestor_pregunta_eliminar',
    ),
    path(
        'gestores/encuestas/<int:pk>/preguntas/<int:pregunta_pk>/mover/',
        views.gestor_pregunta_mover,
        name='gestor_pregunta_mover',
    ),
    path(
        'gestores/encuestas/<int:pk>/reenvio/',
        views.gestor_encuesta_reenvio,
        name='gestor_encuesta_reenvio',
    ),
    path(
        'gestores/encuestas/<int:pk>/reenvio/cancelar/<int:obligacion_pk>/',
        views.gestor_encuesta_reenvio_cancelar,
        name='gestor_encuesta_reenvio_cancelar',
    ),
    path(
        'gestores/encuestas/<int:pk>/reporte/completados/reenvio/',
        views.gestor_encuesta_reporte_completados_reenvio,
        name='gestor_encuesta_reporte_completados_reenvio',
    ),
    # Encuestas a empleadores
    path(
        'gestores/encuestas-empleadores/',
        emp_views.gestor_encuestas_empleador_lista,
        name='gestor_encuestas_empleador_lista',
    ),
    path(
        'gestores/encuestas-empleadores/nueva/',
        emp_views.gestor_encuesta_empleador_crear,
        name='gestor_encuesta_empleador_crear',
    ),
    path(
        'gestores/encuestas-empleadores/<int:pk>/',
        emp_views.gestor_encuesta_empleador_detalle,
        name='gestor_encuesta_empleador_detalle',
    ),
    path(
        'gestores/encuestas-empleadores/<int:pk>/editar/',
        emp_views.gestor_encuesta_empleador_editar,
        name='gestor_encuesta_empleador_editar',
    ),
    path(
        'gestores/encuestas-empleadores/<int:pk>/publicar/',
        emp_views.gestor_encuesta_empleador_publicar,
        name='gestor_encuesta_empleador_publicar',
    ),
    path(
        'gestores/encuestas-empleadores/<int:pk>/despublicar/',
        emp_views.gestor_encuesta_empleador_despublicar,
        name='gestor_encuesta_empleador_despublicar',
    ),
    path(
        'gestores/encuestas-empleadores/<int:pk>/reglas/',
        emp_views.gestor_encuesta_empleador_reglas,
        name='gestor_encuesta_empleador_reglas',
    ),
    path(
        'gestores/encuestas-empleadores/<int:pk>/reglas/<int:regla_pk>/eliminar/',
        emp_views.gestor_encuesta_empleador_regla_eliminar,
        name='gestor_encuesta_empleador_regla_eliminar',
    ),
    path(
        'gestores/encuestas-empleadores/<int:pk>/preguntas/nueva/',
        emp_views.gestor_pregunta_empleador_crear,
        name='gestor_pregunta_empleador_crear',
    ),
    path(
        'gestores/encuestas-empleadores/<int:pk>/preguntas/<int:pregunta_pk>/editar/',
        emp_views.gestor_pregunta_empleador_editar,
        name='gestor_pregunta_empleador_editar',
    ),
    path(
        'gestores/encuestas-empleadores/<int:pk>/preguntas/<int:pregunta_pk>/eliminar/',
        emp_views.gestor_pregunta_empleador_eliminar,
        name='gestor_pregunta_empleador_eliminar',
    ),
    path(
        'gestores/encuestas-empleadores/<int:pk>/preguntas/<int:pregunta_pk>/mover/',
        emp_views.gestor_pregunta_empleador_mover,
        name='gestor_pregunta_empleador_mover',
    ),
    path(
        'gestores/encuestas-empleadores/<int:pk>/reporte/',
        emp_views.gestor_encuesta_empleador_reporte,
        name='gestor_encuesta_empleador_reporte',
    ),
    path(
        'gestores/encuestas-empleadores/<int:pk>/reporte/data/',
        emp_views.gestor_encuesta_empleador_reporte_data,
        name='gestor_encuesta_empleador_reporte_data',
    ),
    path(
        'gestores/encuestas-empleadores/<int:pk>/reporte/respuestas/',
        emp_views.gestor_encuesta_empleador_reporte_respuestas,
        name='gestor_encuesta_empleador_reporte_respuestas',
    ),
    path(
        'gestores/encuestas-empleadores/<int:pk>/reporte/excel/',
        emp_views.gestor_encuesta_empleador_reporte_excel,
        name='gestor_encuesta_empleador_reporte_excel',
    ),
    path(
        'empleadores/e/<uuid:token>/',
        emp_views.empleador_encuesta_responder,
        name='empleador_encuesta_responder',
    ),
    path('gestores/bolsa-laboral/', views.gestor_bolsa_laboral_lista, name='gestor_bolsa_laboral_lista'),
    path('gestores/bolsa-laboral/nueva/', views.gestor_bolsa_laboral_crear, name='gestor_bolsa_laboral_crear'),
    path(
        'gestores/bolsa-laboral/<int:pk>/editar/',
        views.gestor_bolsa_laboral_editar,
        name='gestor_bolsa_laboral_editar',
    ),
    path(
        'gestores/bolsa-laboral/<int:pk>/publicar/',
        views.gestor_bolsa_laboral_publicar,
        name='gestor_bolsa_laboral_publicar',
    ),
    path(
        'gestores/bolsa-laboral/<int:pk>/eliminar/',
        views.gestor_bolsa_laboral_eliminar,
        name='gestor_bolsa_laboral_eliminar',
    ),
    path('acceso/egresados/', views.egresado_ingreso_dni),
    path('acceso/egresados/activar/', views.egresado_activar_cuenta),
    path('acceso/egresados/activar-password/', views.egresado_activar_password),
    path('acceso/egresados/password/', views.egresado_ingreso_password),
    path('acceso/egresados/apellido/', views.egresado_ingreso_apellido, name='egresado_ingreso_apellido'),
    path('egresados/ingreso/', views.egresado_ingreso_dni),
    path('egresados/ingreso/activar/', views.egresado_activar_cuenta),
    path('egresados/ingreso/activar-password/', views.egresado_activar_password),
    path('egresados/ingreso/password/', views.egresado_ingreso_password),
    path('egresados/ingreso/apellido/', views.egresado_ingreso_apellido),
    path('egresados/salir/', views.egresado_logout, name='egresado_logout'),
    path('egresados/panel/', views.egresado_panel, name='egresado_panel'),
    path('egresados/perfil/', views.egresado_perfil, name='egresado_perfil'),
    path(
        'egresados/perfil/constancia/descargar/',
        views.egresado_constancia_descargar,
        name='egresado_constancia_descargar',
    ),
    path('egresados/perfil/editar/', views.egresado_perfil_editar, name='egresado_perfil_editar'),
    path(
        'egresados/perfil/cambiar-password/',
        views.egresado_cambiar_password,
        name='egresado_cambiar_password',
    ),
    path('egresados/encuestas/', views.egresado_encuestas_lista, name='egresado_encuestas_lista'),
    path(
        'egresados/encuestas/<int:pk>/',
        views.egresado_encuesta_responder,
        name='egresado_encuesta_responder',
    ),
    path('egresados/bolsa-laboral/', views.egresado_bolsa_laboral_lista, name='egresado_bolsa_laboral_lista'),
    path(
        'egresados/bolsa-laboral/<int:pk>/',
        views.egresado_bolsa_laboral_detalle,
        name='egresado_bolsa_laboral_detalle',
    ),
    path(
        'constancia/<uuid:token>/',
        views.constancia_publica,
        name='constancia_publica',
    ),
]
