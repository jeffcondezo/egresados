from django.urls import path

from . import views

app_name = 'maestro'

urlpatterns = [
    path('', views.egresado_ingreso_dni, name='egresado_ingreso_dni'),
    path('acceso/gestores/', views.GestorLoginView.as_view(), name='gestor_login'),
    path('gestores/login/', views.GestorLoginView.as_view()),
    path('gestores/logout/', views.GestorLogoutView.as_view(), name='gestor_logout'),
    path('gestores/panel/', views.gestor_panel, name='gestor_panel'),
    path('gestores/alumnos/', views.gestor_consulta_alumnos, name='gestor_consulta_alumnos'),
    path('gestores/reportes/', views.gestor_reportes_index, name='gestor_reportes_index'),
    path('gestores/encuestas/', views.gestor_encuestas_lista, name='gestor_encuestas_lista'),
    path('gestores/encuestas/nueva/', views.gestor_encuesta_crear, name='gestor_encuesta_crear'),
    path('gestores/encuestas/<int:pk>/', views.gestor_encuesta_detalle, name='gestor_encuesta_detalle'),
    path('gestores/encuestas/<int:pk>/reporte/', views.gestor_encuesta_reporte, name='gestor_encuesta_reporte'),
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
    path('gestores/encuestas/<int:pk>/editar/', views.gestor_encuesta_editar, name='gestor_encuesta_editar'),
    path(
        'gestores/encuestas/<int:pk>/publicar/',
        views.gestor_encuesta_publicar,
        name='gestor_encuesta_publicar',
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
    path('acceso/egresados/', views.egresado_ingreso_dni),
    path('acceso/egresados/apellido/', views.egresado_ingreso_apellido, name='egresado_ingreso_apellido'),
    path('egresados/ingreso/', views.egresado_ingreso_dni),
    path('egresados/ingreso/apellido/', views.egresado_ingreso_apellido),
    path('egresados/salir/', views.egresado_logout, name='egresado_logout'),
    path('egresados/panel/', views.egresado_panel, name='egresado_panel'),
    path('egresados/perfil/', views.egresado_perfil, name='egresado_perfil'),
    path('egresados/perfil/editar/', views.egresado_perfil_editar, name='egresado_perfil_editar'),
    path('egresados/encuestas/', views.egresado_encuestas_lista, name='egresado_encuestas_lista'),
    path(
        'egresados/encuestas/<int:pk>/',
        views.egresado_encuesta_responder,
        name='egresado_encuesta_responder',
    ),
]
