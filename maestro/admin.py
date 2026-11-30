from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import (
    ConfiguracionLoginEgresado,
    Egresado,
    EgresadoTrayectoria,
    Encuesta,
    EventoAuditoriaEncuesta,
    FilaMatrizPregunta,
    Gestor,
    IndicadorFuenteEncuesta,
    IndicadorInstitucional,
    ObligacionReenvioEncuesta,
    OpcionPregunta,
    Pregunta,
    ProgramaAcademico,
    PublicacionBolsaLaboral,
    ReglaVisibilidadPregunta,
    RespuestaEncuesta,
    RespuestaMatriz,
    RespuestaPregunta,
    RespuestaPreguntaCurso,
    SincronizacionEscuelas,
    TableroIndicadorItem,
    TableroIndicadores,
)


class OpcionPreguntaInline(admin.TabularInline):
    model = OpcionPregunta
    extra = 1


class FilaMatrizPreguntaInline(admin.TabularInline):
    model = FilaMatrizPregunta
    extra = 1


class PreguntaInline(admin.TabularInline):
    model = Pregunta
    extra = 0
    show_change_link = True


class RespuestaPreguntaInline(admin.TabularInline):
    model = RespuestaPregunta
    extra = 0
    readonly_fields = ('pregunta', 'valor_texto', 'valor_entero', 'valor_decimal', 'opcion')


class RespuestaMatrizInline(admin.TabularInline):
    model = RespuestaMatriz
    extra = 0
    readonly_fields = ('fila', 'opcion')


class RespuestaPreguntaCursoInline(admin.TabularInline):
    model = RespuestaPreguntaCurso
    extra = 0
    readonly_fields = ('clave', 'etiqueta', 'es_ninguno')


@admin.register(RespuestaPregunta)
class RespuestaPreguntaAdmin(admin.ModelAdmin):
    list_display = ('respuesta_encuesta', 'pregunta', 'opcion')
    list_filter = ('pregunta__encuesta', 'pregunta')
    inlines = [RespuestaPreguntaCursoInline]


@admin.register(RespuestaEncuesta)
class RespuestaEncuestaAdmin(admin.ModelAdmin):
    list_display = ('encuesta', 'egresado', 'completada_en')
    list_filter = ('encuesta',)
    search_fields = ('egresado__dni', 'egresado__apellido_paterno', 'encuesta__titulo')
    inlines = [RespuestaPreguntaInline, RespuestaMatrizInline]


@admin.register(Encuesta)
class EncuestaAdmin(admin.ModelAdmin):
    list_display = ('titulo', 'nivel', 'estado', 'es_obligatoria', 'alcance', 'escuela', 'creado_por', 'actualizado_en')
    list_filter = ('estado', 'alcance', 'nivel')
    search_fields = ('titulo', 'descripcion', 'escuela')
    inlines = [PreguntaInline]


@admin.register(Pregunta)
class PreguntaAdmin(admin.ModelAdmin):
    list_display = ('titulo', 'encuesta', 'tipo', 'alcance', 'escuela', 'orden', 'obligatoria')
    list_filter = ('tipo', 'encuesta', 'alcance')
    inlines = [OpcionPreguntaInline, FilaMatrizPreguntaInline]


@admin.register(ReglaVisibilidadPregunta)
class ReglaVisibilidadPreguntaAdmin(admin.ModelAdmin):
    list_display = ('encuesta', 'pregunta_disparadora', 'opcion')
    list_filter = ('encuesta',)
    filter_horizontal = ('preguntas_visibles',)


@admin.register(Gestor)
class GestorAdmin(BaseUserAdmin):
    list_display = BaseUserAdmin.list_display + ('es_administrador', 'es_usuario_escuela')
    list_filter = BaseUserAdmin.list_filter + ('es_administrador', 'es_usuario_escuela')
    fieldsets = BaseUserAdmin.fieldsets + (
        ('Rol', {'fields': ('es_administrador', 'es_usuario_escuela', 'programas_permitidos')}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ('Rol', {'fields': ('es_administrador', 'es_usuario_escuela')}),
    )
    filter_horizontal = ('programas_permitidos', 'groups', 'user_permissions')


@admin.register(ConfiguracionLoginEgresado)
class ConfiguracionLoginEgresadoAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'situaciones_alumno_permitidas',
        'anio_egreso_desde',
        'actualizado_en',
        'actualizado_por',
    )
    readonly_fields = ('actualizado_en',)


@admin.register(ProgramaAcademico)
class ProgramaAcademicoAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'nivel', 'tipo_posgrado', 'cod_fac', 'cod_eap', 'facultad', 'activo', 'orden')
    list_filter = ('nivel', 'tipo_posgrado', 'activo', 'id_niv_acad')
    search_fields = ('nombre', 'facultad', 'cod_fac', 'cod_eap')
    ordering = ('nivel', 'tipo_posgrado', 'orden', 'nombre')


@admin.register(SincronizacionEscuelas)
class SincronizacionEscuelasAdmin(admin.ModelAdmin):
    list_display = ('id', 'actualizado_en', 'actualizado_por', 'total_programas')
    readonly_fields = ('actualizado_en', 'actualizado_por', 'total_programas')


@admin.register(Egresado)
class EgresadoAdmin(admin.ModelAdmin):
    list_display = (
        'dni',
        'apellido_paterno',
        'apellido_materno',
        'nombres',
        'codigo',
        'facultad',
        'escuela',
        'registrado_en',
    )
    search_fields = (
        'dni',
        'apellido_paterno',
        'apellido_materno',
        'nombres',
        'correo',
        'celular',
        'codigo',
        'facultad',
        'escuela',
    )
    list_filter = ('sexo', 'facultad', 'escuela', 'anio_ingreso', 'anio_egreso')
    ordering = ('apellido_paterno', 'apellido_materno', 'nombres', 'dni')
    readonly_fields = ('registrado_en', 'datos_actualizados_en')
    fieldsets = (
        (
            'Identificación',
            {
                'fields': (
                    'dni',
                    ('apellido_paterno', 'apellido_materno'),
                    'nombres',
                    'sexo',
                    'fecha_nacimiento',
                )
            },
        ),
        (
            'Contacto',
            {
                'fields': (
                    'correo',
                    'celular',
                    'direccion',
                )
            },
        ),
        (
            'Datos académicos',
            {
                'fields': (
                    'codigo',
                    'id_sit_alum',
                    'situacion_academica',
                    'tiempo_estudio',
                    'anio_ingreso',
                    'anio_egreso',
                    'facultad',
                    'escuela',
                    'nivel_academico',
                    'tipo_posgrado',
                    'programa_posgrado',
                )
            },
        ),
        (
            'Lugar de nacimiento',
            {
                'fields': (
                    'departamento_nacimiento',
                    'provincia_nacimiento',
                    'distrito_nacimiento',
                )
            },
        ),
        (
            'Registro en el portal',
            {
                'fields': (
                    'registrado_en',
                    'datos_actualizados_en',
                )
            },
        ),
    )


@admin.register(EgresadoTrayectoria)
class EgresadoTrayectoriaAdmin(admin.ModelAdmin):
    list_display = (
        'egresado',
        'nivel_academico',
        'escuela',
        'tipo_posgrado',
        'codigo',
        'id_gen',
        'cod_fac',
        'cod_eap',
        'anio_egreso',
    )
    list_filter = ('nivel_academico', 'tipo_posgrado')
    search_fields = ('egresado__dni', 'codigo', 'escuela', 'facultad', 'cod_fac', 'cod_eap')
    ordering = ('-anio_egreso', 'pk')


@admin.register(EventoAuditoriaEncuesta)
class EventoAuditoriaEncuestaAdmin(admin.ModelAdmin):
    list_display = (
        'registrado_en',
        'tipo',
        'egresado',
        'encuesta',
        'total_cambios_display',
    )
    list_filter = ('tipo', 'encuesta')
    search_fields = ('egresado__dni', 'egresado__apellido_paterno', 'encuesta__titulo')
    readonly_fields = (
        'tipo',
        'respuesta_encuesta',
        'encuesta',
        'egresado',
        'registrado_en',
        'snapshot_antes',
        'snapshot_despues',
        'cambios',
    )

    @admin.display(description='Cambios')
    def total_cambios_display(self, obj: EventoAuditoriaEncuesta) -> int:
        return obj.total_cambios


@admin.register(PublicacionBolsaLaboral)
class PublicacionBolsaLaboralAdmin(admin.ModelAdmin):
    list_display = ('titulo', 'estado', 'creado_por', 'actualizado_en')
    list_filter = ('estado',)
    search_fields = ('titulo', 'descripcion')


@admin.register(ObligacionReenvioEncuesta)
class ObligacionReenvioEncuestaAdmin(admin.ModelAdmin):
    list_display = (
        'encuesta',
        'egresado',
        'origen',
        'activa',
        'solicitada_en',
        'cumplida_en',
    )
    list_filter = ('origen', 'activa', 'encuesta')
    search_fields = ('egresado__dni', 'egresado__apellido_paterno', 'encuesta__titulo')
    readonly_fields = (
        'encuesta',
        'egresado',
        'origen',
        'solicitado_por',
        'solicitada_en',
        'cumplida_en',
        'activa',
    )


class IndicadorFuenteEncuestaInline(admin.TabularInline):
    model = IndicadorFuenteEncuesta
    extra = 0
    filter_horizontal = ('filas_matriz',)


class TableroIndicadorItemInline(admin.TabularInline):
    model = TableroIndicadorItem
    extra = 1
    autocomplete_fields = ('indicador',)


@admin.register(IndicadorInstitucional)
class IndicadorInstitucionalAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'nombre', 'tipo', 'activo', 'actualizado_en')
    list_filter = ('tipo', 'activo')
    search_fields = ('codigo', 'nombre')
    filter_horizontal = ('opciones_positivas',)
    inlines = [IndicadorFuenteEncuestaInline]


@admin.register(TableroIndicadores)
class TableroIndicadoresAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'activo', 'actualizado_en')
    list_filter = ('activo',)
    search_fields = ('nombre',)
    inlines = [TableroIndicadorItemInline]
