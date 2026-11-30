from typing import Optional

from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models

from .utils import normalizar_escuela, normalize_apellido, normalize_dni


class Gestor(AbstractUser):
    """Usuario interno: acceso con nombre de usuario y contraseña (auth Django)."""

    es_administrador = models.BooleanField(
        'Es administrador',
        default=False,
        help_text='Puede acceder a la configuración del sistema.',
    )
    es_usuario_escuela = models.BooleanField(
        'Es usuario escuela',
        default=False,
        help_text=(
            'Acceso limitado: solo puede ver encuestas y resultados de las '
            'escuelas o programas asignados. No puede crear, publicar ni '
            'despublicar encuestas.'
        ),
    )
    programas_permitidos = models.ManyToManyField(
        'ProgramaAcademico',
        blank=True,
        related_name='gestores_asignados',
        verbose_name='Programas / escuelas permitidos',
        help_text='Solo aplica a usuarios escuela. Define para qué carreras o programas puede operar.',
    )

    class Meta:
        verbose_name = 'Gestor'
        verbose_name_plural = 'Gestores'

    @property
    def acceso_restringido_escuela(self) -> bool:
        """Administradores no quedan restringidos aunque tengan la marca de usuario escuela."""
        return bool(self.es_usuario_escuela) and not bool(self.es_administrador)

    def nombres_programas_permitidos(self) -> set[str]:
        if not self.acceso_restringido_escuela:
            return set()
        return {
            normalizar_escuela(nombre)
            for nombre in self.programas_permitidos.filter(activo=True).values_list(
                'nombre', flat=True
            )
            if nombre
        }

    def puede_gestionar_encuesta(self, encuesta: 'Encuesta') -> bool:
        if not self.acceso_restringido_escuela:
            return True
        if encuesta.creado_por_id == self.pk:
            return True
        permitidos = self.nombres_programas_permitidos()
        if not permitidos:
            return False
        if encuesta.nivel == Encuesta.NIVEL_PREGRADO:
            return any(
                normalizar_escuela(c) in permitidos
                for c in (encuesta.carreras_pregrado or [])
            )
        return any(
            normalizar_escuela(p) in permitidos
            for p in (encuesta.programas_posgrado or [])
        )


class ConfiguracionLoginEgresado(models.Model):
    SITUACIONES_DEFAULT = [2, 3, 4, 13, 14]
    ANIO_EGRESO_DESDE_DEFAULT = 2015

    situaciones_alumno_permitidas = models.JSONField(
        'Situaciones de alumno permitidas',
        default=list,
        help_text='Valores de Id_Sit_Alum aceptados para el login de egresados.',
    )
    anio_egreso_desde = models.PositiveSmallIntegerField(
        'Año de egreso desde (indicadores)',
        default=ANIO_EGRESO_DESDE_DEFAULT,
        help_text=(
            'Solo se contabilizan en indicadores de cobertura los alumnos '
            'con Anio_Egre mayor o igual a este valor.'
        ),
    )
    actualizado_en = models.DateTimeField('Actualizado en', auto_now=True)
    actualizado_por = models.ForeignKey(
        Gestor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='configs_login_egresado',
        verbose_name='Actualizado por',
    )

    class Meta:
        verbose_name = 'Configuración de login de egresados'
        verbose_name_plural = 'Configuración de login de egresados'

    def __str__(self) -> str:
        return 'Configuración de login de egresados'

    @classmethod
    def get_solo(cls) -> 'ConfiguracionLoginEgresado':
        obj, _ = cls.objects.get_or_create(
            pk=1,
            defaults={
                'situaciones_alumno_permitidas': cls.SITUACIONES_DEFAULT,
                'anio_egreso_desde': cls.ANIO_EGRESO_DESDE_DEFAULT,
            },
        )
        if not obj.situaciones_alumno_permitidas:
            obj.situaciones_alumno_permitidas = cls.SITUACIONES_DEFAULT
            obj.save(update_fields=['situaciones_alumno_permitidas'])
        if not obj.anio_egreso_desde:
            obj.anio_egreso_desde = cls.ANIO_EGRESO_DESDE_DEFAULT
            obj.save(update_fields=['anio_egreso_desde'])
        return obj

    def situaciones_como_texto(self) -> list[str]:
        return [str(int(v)) for v in (self.situaciones_alumno_permitidas or [])]


class ProgramaAcademico(models.Model):
    """Programa académico sincronizado desde dbo.Escuela (SQL Server)."""

    NIVEL_PREGRADO = 'pregrado'
    NIVEL_POSGRADO = 'posgrado'
    NIVEL_CHOICES = [
        (NIVEL_PREGRADO, 'Pregrado'),
        (NIVEL_POSGRADO, 'Posgrado'),
    ]
    TIPO_MAESTRIA = 'maestria'
    TIPO_DOCTORADO = 'doctorado'
    TIPO_SEGUNDAS_ESPECIALIDADES = 'segundas_especialidades'
    TIPO_POSGRADO_CHOICES = [
        (TIPO_MAESTRIA, 'Maestría'),
        (TIPO_DOCTORADO, 'Doctorado'),
        (TIPO_SEGUNDAS_ESPECIALIDADES, 'Segundas especialidades'),
    ]

    nivel = models.CharField('Nivel', max_length=20, choices=NIVEL_CHOICES)
    tipo_posgrado = models.CharField(
        'Tipo de posgrado',
        max_length=30,
        blank=True,
        choices=TIPO_POSGRADO_CHOICES,
    )
    cod_fac = models.CharField('Código facultad', max_length=10)
    cod_eap = models.CharField('Código EAP', max_length=10)
    nombre = models.CharField('Nombre', max_length=180)
    facultad = models.CharField('Facultad', max_length=180, blank=True)
    id_niv_acad = models.CharField('Id. nivel académico', max_length=5)
    activo = models.BooleanField('Activo', default=True)
    orden = models.PositiveIntegerField('Orden', default=0)
    creado_en = models.DateTimeField('Creado en', auto_now_add=True)
    actualizado_en = models.DateTimeField('Actualizado en', auto_now=True)

    class Meta:
        verbose_name = 'Programa académico'
        verbose_name_plural = 'Programas académicos'
        ordering = ['nivel', 'tipo_posgrado', 'orden', 'nombre']
        constraints = [
            models.UniqueConstraint(
                fields=['cod_fac', 'cod_eap'],
                name='uniq_programa_academico_cod_fac_cod_eap',
            ),
        ]

    def __str__(self) -> str:
        return self.nombre


class SincronizacionEscuelas(models.Model):
    """Estado de la última sincronización de programas académicos desde SQL Server."""

    actualizado_en = models.DateTimeField('Última sincronización', blank=True, null=True)
    actualizado_por = models.ForeignKey(
        Gestor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='sincronizaciones_escuelas',
        verbose_name='Sincronizado por',
    )
    total_programas = models.PositiveIntegerField('Total programas', default=0)

    class Meta:
        verbose_name = 'Sincronización de escuelas'
        verbose_name_plural = 'Sincronización de escuelas'

    def __str__(self) -> str:
        return 'Sincronización de escuelas'

    @classmethod
    def get_solo(cls) -> 'SincronizacionEscuelas':
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class Egresado(models.Model):
    """Persona egresada: ingreso con DNI y contraseña (activación inicial con apellido paterno)."""

    SEXO_CHOICES = [
        ('M', 'Masculino'),
        ('F', 'Femenino'),
        ('O', 'Otro'),
    ]

    dni = models.CharField('DNI', max_length=20, unique=True, db_index=True)
    password = models.CharField('Contraseña', max_length=128, blank=True)
    apellido_paterno = models.CharField('Apellido paterno', max_length=120)
    apellido_materno = models.CharField('Apellido materno', max_length=120, blank=True)
    nombres = models.CharField('Nombres', max_length=180, blank=True)
    fecha_nacimiento = models.DateField('Fecha de nacimiento', blank=True, null=True)
    correo = models.EmailField('Correo', blank=True)
    celular = models.CharField('Celular', max_length=20, blank=True)
    sexo = models.CharField('Sexo', max_length=1, choices=SEXO_CHOICES, blank=True)
    codigo = models.CharField('Código', max_length=30, blank=True)
    id_sit_alum = models.CharField('Id. situación académica', max_length=10, blank=True)
    situacion_academica = models.CharField('Situación académica', max_length=120, blank=True)
    tiempo_estudio = models.CharField('Tiempo de estudio', max_length=80, blank=True)
    anio_ingreso = models.PositiveSmallIntegerField('Año de ingreso', blank=True, null=True)
    anio_egreso = models.PositiveSmallIntegerField('Año de egreso', blank=True, null=True)
    facultad = models.CharField('Facultad', max_length=180, blank=True)
    escuela = models.CharField('Escuela', max_length=180, blank=True)
    NIVEL_ACADEMICO_PREGRADO = 'pregrado'
    NIVEL_ACADEMICO_POSGRADO = 'posgrado'
    NIVEL_ACADEMICO_CHOICES = [
        (NIVEL_ACADEMICO_PREGRADO, 'Pregrado'),
        (NIVEL_ACADEMICO_POSGRADO, 'Posgrado'),
    ]
    nivel_academico = models.CharField(
        'Nivel académico',
        max_length=20,
        choices=NIVEL_ACADEMICO_CHOICES,
        default=NIVEL_ACADEMICO_PREGRADO,
    )
    tipo_posgrado = models.CharField('Tipo de posgrado', max_length=30, blank=True)
    programa_posgrado = models.CharField('Programa de posgrado', max_length=180, blank=True)
    departamento_nacimiento = models.CharField('Departamento de nacimiento', max_length=120, blank=True)
    provincia_nacimiento = models.CharField('Provincia de nacimiento', max_length=120, blank=True)
    distrito_nacimiento = models.CharField('Distrito de nacimiento', max_length=120, blank=True)
    direccion = models.TextField('Dirección', blank=True)
    constancia_token = models.UUIDField(
        'Token de constancia',
        unique=True,
        editable=False,
        null=True,
        blank=True,
    )
    registrado_en = models.DateTimeField(
        'Fecha de registro',
        auto_now_add=True,
        help_text='Fecha y hora en que el egresado se registró en el portal.',
    )
    datos_actualizados_en = models.DateTimeField('Datos actualizados en', null=True, blank=True)

    class Meta:
        verbose_name = 'Egresado'
        verbose_name_plural = 'Egresados'
        ordering = ['apellido_paterno', 'apellido_materno', 'nombres', 'dni']

    def __str__(self) -> str:
        return f'{self.nombre_completo} ({self.dni})'

    @property
    def nombre_completo(self) -> str:
        partes = [self.apellido_paterno, self.apellido_materno, self.nombres]
        return ' '.join(parte for parte in partes if parte).strip() or self.dni

    def clean(self) -> None:
        super().clean()
        nd = normalize_dni(self.dni)
        if not nd:
            raise ValidationError({'dni': 'Ingrese un DNI válido.'})
        if not (self.apellido_paterno or '').strip():
            raise ValidationError({'apellido_paterno': 'El apellido paterno es obligatorio.'})

    def save(self, *args, **kwargs) -> None:
        self.dni = normalize_dni(self.dni)
        super().save(*args, **kwargs)

    def coincide_apellido_paterno(self, raw_apellido: str) -> bool:
        return normalize_apellido(self.apellido_paterno) == normalize_apellido(raw_apellido)

    @property
    def tiene_password_configurada(self) -> bool:
        return bool(self.password)

    def set_password(self, raw_password: str) -> None:
        self.password = make_password(raw_password)
        self.save(update_fields=['password'])

    def check_password(self, raw_password: str) -> bool:
        if not self.password:
            return False
        return check_password(raw_password, self.password)

    def perfiles_academicos(self) -> list[dict]:
        """
        Perfiles para filtrar encuestas: trayectorias SQL si existen;
        si no, el perfil plano del egresado (compatibilidad).
        """
        trayectorias = list(self.trayectorias.all())
        if trayectorias:
            return [
                {
                    'nivel_academico': t.nivel_academico,
                    'escuela': t.escuela,
                    'tipo_posgrado': t.tipo_posgrado,
                    'programa_posgrado': t.programa_posgrado,
                }
                for t in trayectorias
            ]
        return [
            {
                'nivel_academico': self.nivel_academico,
                'escuela': self.escuela,
                'tipo_posgrado': self.tipo_posgrado,
                'programa_posgrado': self.programa_posgrado,
            }
        ]


class EgresadoTrayectoria(models.Model):
    """Programa/carrera del egresado obtenido desde SQL Server (uno o varios)."""

    egresado = models.ForeignKey(
        Egresado,
        on_delete=models.CASCADE,
        related_name='trayectorias',
        verbose_name='Egresado',
    )
    codigo = models.CharField('Código alumno', max_length=30, blank=True)
    id_alumno = models.CharField('Id. alumno SQL', max_length=30, blank=True)
    id_sit_alum = models.CharField('Id. situación académica', max_length=10, blank=True)
    situacion_academica = models.CharField('Situación académica', max_length=120, blank=True)
    anio_ingreso = models.PositiveSmallIntegerField('Año de ingreso', blank=True, null=True)
    anio_egreso = models.PositiveSmallIntegerField('Año de egreso', blank=True, null=True)
    tiempo_estudio = models.CharField('Tiempo de estudio', max_length=80, blank=True)
    facultad = models.CharField('Facultad', max_length=180, blank=True)
    escuela = models.CharField('Escuela / programa', max_length=180, blank=True)
    id_gen = models.CharField('Id. generación SQL', max_length=10, blank=True)
    cod_fac = models.CharField('Código facultad SQL', max_length=10, blank=True)
    cod_eap = models.CharField('Código escuela/programa SQL', max_length=10, blank=True)
    id_niv_acad = models.CharField('Id. nivel académico SQL', max_length=5, blank=True)
    nivel_academico = models.CharField(
        'Nivel académico',
        max_length=20,
        choices=Egresado.NIVEL_ACADEMICO_CHOICES,
        default=Egresado.NIVEL_ACADEMICO_PREGRADO,
    )
    tipo_posgrado = models.CharField('Tipo de posgrado', max_length=30, blank=True)
    programa_posgrado = models.CharField('Programa de posgrado', max_length=180, blank=True)

    class Meta:
        verbose_name = 'Trayectoria académica'
        verbose_name_plural = 'Trayectorias académicas'
        ordering = ['-anio_egreso', 'pk']
        constraints = [
            models.UniqueConstraint(
                fields=['egresado', 'codigo', 'id_alumno', 'escuela'],
                name='uniq_egresado_trayectoria_codigo_escuela',
            ),
        ]

    def __str__(self) -> str:
        return f'{self.egresado.dni} · {self.escuela or self.codigo or self.pk}'


class Encuesta(models.Model):
    ESTADO_BORRADOR = 'borrador'
    ESTADO_PUBLICADA = 'publicada'
    ESTADO_CHOICES = [
        (ESTADO_BORRADOR, 'Borrador'),
        (ESTADO_PUBLICADA, 'Publicada'),
    ]
    DESTINO_EGRESADO = 'egresado'
    DESTINO_EMPLEADOR = 'empleador'
    DESTINO_CHOICES = [
        (DESTINO_EGRESADO, 'Egresados'),
        (DESTINO_EMPLEADOR, 'Empleadores'),
    ]
    ALCANCE_TODOS = 'todos'
    ALCANCE_ESCUELA = 'escuela'
    ALCANCE_CHOICES = [
        (ALCANCE_TODOS, 'Todos los egresados'),
        (ALCANCE_ESCUELA, 'Solo una escuela'),
    ]
    NIVEL_PREGRADO = 'pregrado'
    NIVEL_POSGRADO = 'posgrado'
    NIVEL_CHOICES = [
        (NIVEL_PREGRADO, 'Pregrado'),
        (NIVEL_POSGRADO, 'Posgrado'),
    ]
    TIPO_POSGRADO_MAESTRIA = 'maestria'
    TIPO_POSGRADO_DOCTORADO = 'doctorado'
    TIPO_POSGRADO_SEGUNDAS_ESPECIALIDADES = 'segundas_especialidades'

    titulo = models.CharField('Título', max_length=200)
    descripcion = models.TextField('Descripción', blank=True)
    destino = models.CharField(
        'Destino',
        max_length=20,
        choices=DESTINO_CHOICES,
        default=DESTINO_EGRESADO,
        db_index=True,
    )
    enlace_publico_token = models.UUIDField(
        'Token de enlace público',
        null=True,
        blank=True,
        unique=True,
        editable=False,
    )
    nivel = models.CharField(
        'Dirigida a',
        max_length=30,
        choices=NIVEL_CHOICES,
        default=NIVEL_PREGRADO,
    )
    tipo_posgrado = models.CharField('Tipo de posgrado', max_length=30, blank=True)
    carreras_pregrado = models.JSONField(
        'Carreras de pregrado',
        default=list,
        blank=True,
    )
    programas_posgrado = models.JSONField(
        'Programas de posgrado',
        default=list,
        blank=True,
    )
    estado = models.CharField(
        'Estado',
        max_length=20,
        choices=ESTADO_CHOICES,
        default=ESTADO_BORRADOR,
    )
    alcance = models.CharField(
        'Alcance',
        max_length=20,
        choices=ALCANCE_CHOICES,
        default=ALCANCE_TODOS,
    )
    escuela = models.CharField('Escuela', max_length=180, blank=True)
    permite_edicion_egresado = models.BooleanField(
        'Permite edición por egresado',
        default=False,
        help_text='Si está activo, el egresado puede modificar sus respuestas mientras la encuesta esté publicada.',
    )
    es_obligatoria = models.BooleanField(
        'Encuesta obligatoria',
        default=True,
        help_text=(
            'Si está activa, el egresado debe completarla antes de acceder a la bolsa laboral '
            'y descargar la constancia.'
        ),
    )
    creado_por = models.ForeignKey(
        Gestor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='encuestas_creadas',
        verbose_name='Creado por',
    )
    creado_en = models.DateTimeField('Creado en', auto_now_add=True)
    actualizado_en = models.DateTimeField('Actualizado en', auto_now=True)

    class Meta:
        verbose_name = 'Encuesta'
        verbose_name_plural = 'Encuestas'
        ordering = ['-actualizado_en']

    def __str__(self) -> str:
        return self.titulo

    @property
    def es_editable(self) -> bool:
        return self.estado == self.ESTADO_BORRADOR

    @property
    def es_para_empleador(self) -> bool:
        return self.destino == self.DESTINO_EMPLEADOR

    @property
    def es_para_egresado(self) -> bool:
        return self.destino == self.DESTINO_EGRESADO

    def pregunta_validadora(self) -> Optional['Pregunta']:
        return self.preguntas.filter(es_validador=True).first()

    def puede_publicarse(self) -> bool:
        preguntas = list(self.preguntas.all())
        if not preguntas:
            return False
        if self.es_para_empleador and not any(p.es_validador for p in preguntas):
            return False
        for pregunta in preguntas:
            if pregunta.requiere_opciones() and pregunta.opciones.count() < 2:
                return False
            if pregunta.requiere_filas_matriz() and pregunta.filas_matriz.count() < 1:
                return False
            try:
                pregunta.clean()
            except ValidationError:
                return False
        return True

    def asegurar_enlace_publico(self) -> None:
        """Genera token público si es encuesta de empleador y aún no tiene."""
        if not self.es_para_empleador:
            return
        if self.enlace_publico_token:
            return
        import uuid

        self.enlace_publico_token = uuid.uuid4()
        self.save(update_fields=['enlace_publico_token', 'actualizado_en'])

    def _cumple_audiencia_perfil(self, perfil: dict) -> bool:
        nivel = perfil.get('nivel_academico') or ''
        escuela = perfil.get('escuela') or ''
        tipo_posgrado = perfil.get('tipo_posgrado') or ''
        programa_posgrado = perfil.get('programa_posgrado') or ''

        if self.nivel == self.NIVEL_PREGRADO:
            carreras = self.carreras_pregrado or []
            if not carreras:
                return True
            if nivel != Egresado.NIVEL_ACADEMICO_PREGRADO:
                return False
            escuela_egresado = normalizar_escuela(escuela)
            carreras_norm = {normalizar_escuela(c) for c in carreras}
            return bool(escuela_egresado) and escuela_egresado in carreras_norm

        if self.nivel == self.NIVEL_POSGRADO:
            programas = self.programas_posgrado or []
            if not programas and not self.tipo_posgrado:
                return True
            # En trayectorias mal clasificadas el nombre del programa suele estar en escuela.
            nombre_programa = (programa_posgrado or escuela or '').strip()
            nombre_norm = normalizar_escuela(nombre_programa)
            if programas:
                programas_norm = {normalizar_escuela(p) for p in programas}
                if nombre_norm and nombre_norm in programas_norm:
                    if (
                        self.tipo_posgrado
                        and tipo_posgrado
                        and tipo_posgrado != self.tipo_posgrado
                    ):
                        return False
                    return True
            if nivel != Egresado.NIVEL_ACADEMICO_POSGRADO:
                return False
            if self.tipo_posgrado and tipo_posgrado and tipo_posgrado != self.tipo_posgrado:
                return False
            if self.tipo_posgrado and not tipo_posgrado:
                # Sin tipo en perfil: solo acepta si no hay lista de programas
                # o ya se validó por nombre arriba.
                if programas:
                    return False
            if not programas:
                return True
            return False

        return True

    def _cumple_alcance_perfil(self, perfil: dict) -> bool:
        if self.alcance == self.ALCANCE_TODOS:
            return True
        if self.alcance != self.ALCANCE_ESCUELA:
            return False
        escuela_encuesta = normalizar_escuela(self.escuela)
        escuela_egresado = normalizar_escuela(perfil.get('escuela') or '')
        return bool(escuela_encuesta) and escuela_encuesta == escuela_egresado

    def _cumple_audiencia_encuesta(self, egresado: 'Egresado') -> bool:
        return any(
            self._cumple_audiencia_perfil(perfil)
            for perfil in egresado.perfiles_academicos()
        )

    def _cumple_alcance_publicacion(self, egresado: 'Egresado') -> bool:
        return any(
            self._cumple_alcance_perfil(perfil)
            for perfil in egresado.perfiles_academicos()
        )

    def visible_para_egresado(self, egresado: 'Egresado') -> bool:
        if not self.es_para_egresado:
            return False
        if self.estado != self.ESTADO_PUBLICADA:
            return False
        perfiles = egresado.perfiles_academicos()
        return any(
            self._cumple_audiencia_perfil(perfil) and self._cumple_alcance_perfil(perfil)
            for perfil in perfiles
        )

    @property
    def audiencia_display(self) -> str:
        if self.nivel == self.NIVEL_PREGRADO:
            carreras = self.carreras_pregrado or []
            if not carreras:
                return 'Pregrado: sin carreras definidas'
            if len(carreras) == 1:
                return f'Pregrado: {carreras[0]}'
            return f'Pregrado: {len(carreras)} carreras'

        from .posgrado_catalogo import TIPO_POSGRADO_CHOICES

        tipo_labels = dict(TIPO_POSGRADO_CHOICES)
        tipo_label = tipo_labels.get(self.tipo_posgrado, self.tipo_posgrado or '—')
        programas = self.programas_posgrado or []
        if not programas:
            return f'Posgrado: {tipo_label}'
        if len(programas) == 1:
            return f'Posgrado: {tipo_label} — {programas[0]}'
        return f'Posgrado: {tipo_label} — {len(programas)} programas'

    @property
    def alcance_display(self) -> str:
        partes = [self.audiencia_display]
        if self.alcance == self.ALCANCE_ESCUELA and self.escuela:
            partes.append(f'Publicación: {self.escuela}')
        elif self.alcance == self.ALCANCE_TODOS:
            partes.append('Publicación: todos')
        return ' · '.join(partes)


class Pregunta(models.Model):
    TIPO_SELECCION_UNICA = 'seleccion_unica'
    TIPO_SELECCION_MULTIPLE = 'seleccion_multiple'
    TIPO_SELECCION_MULTIPLE_CURSOS = 'seleccion_multiple_cursos'
    TIPO_TEXTO_LARGO = 'texto_largo'
    TIPO_TEXTO_CORTO = 'texto_corto'
    TIPO_ENTERO = 'entero'
    TIPO_DECIMAL = 'decimal'
    TIPO_MATRIZ_SELECCION = 'matriz_seleccion'
    TIPO_CHOICES = [
        (TIPO_SELECCION_UNICA, 'Selección única (lista desplegable)'),
        (TIPO_SELECCION_MULTIPLE, 'Selección múltiple'),
        (
            TIPO_SELECCION_MULTIPLE_CURSOS,
            'Selección múltiple (cursos del alumno)',
        ),
        (TIPO_MATRIZ_SELECCION, 'Matriz de selección (escala por fila)'),
        (TIPO_TEXTO_LARGO, 'Texto amplio'),
        (TIPO_TEXTO_CORTO, 'Texto limitado'),
        (TIPO_ENTERO, 'Número entero'),
        (TIPO_DECIMAL, 'Número decimal'),
    ]
    TIPOS_SELECCION = {TIPO_SELECCION_UNICA, TIPO_SELECCION_MULTIPLE}
    TIPOS_CON_OPCIONES = TIPOS_SELECCION | {TIPO_MATRIZ_SELECCION}
    TIPOS_VALIDADOR = {TIPO_TEXTO_CORTO, TIPO_ENTERO}
    TIPO_CHOICES_EMPLEADOR = [
        (tipo, etiqueta)
        for tipo, etiqueta in TIPO_CHOICES
        if tipo != 'seleccion_multiple_cursos'
    ]

    encuesta = models.ForeignKey(
        Encuesta,
        on_delete=models.CASCADE,
        related_name='preguntas',
        verbose_name='Encuesta',
    )
    orden = models.PositiveSmallIntegerField('Orden', default=1)
    titulo = models.TextField('Pregunta')
    tipo = models.CharField('Tipo de respuesta', max_length=30, choices=TIPO_CHOICES)
    texto_maximo = models.PositiveSmallIntegerField(
        'Máximo de caracteres',
        default=255,
        blank=True,
        null=True,
    )
    obligatoria = models.BooleanField('Obligatoria', default=True)
    es_validador = models.BooleanField(
        'Usar como validador único',
        default=False,
        help_text=(
            'Si está activo, el valor de esta pregunta (p. ej. DNI) no puede repetirse '
            'en otra respuesta de la misma encuesta.'
        ),
    )
    alcance = models.CharField(
        'Alcance',
        max_length=20,
        choices=Encuesta.ALCANCE_CHOICES,
        default=Encuesta.ALCANCE_TODOS,
    )
    escuela = models.CharField('Escuela', max_length=180, blank=True)

    class Meta:
        verbose_name = 'Pregunta'
        verbose_name_plural = 'Preguntas'
        ordering = ['orden', 'pk']

    def __str__(self) -> str:
        return self.titulo

    def requiere_opciones(self) -> bool:
        return self.tipo in self.TIPOS_CON_OPCIONES

    def requiere_filas_matriz(self) -> bool:
        return self.tipo == self.TIPO_MATRIZ_SELECCION

    def visible_para_egresado(self, egresado: 'Egresado') -> bool:
        if self.alcance == Encuesta.ALCANCE_TODOS:
            return True
        if self.alcance != Encuesta.ALCANCE_ESCUELA:
            return False
        escuela_pregunta = normalizar_escuela(self.escuela)
        if not escuela_pregunta:
            return False
        escuelas = {
            normalizar_escuela(perfil.get('escuela') or '')
            for perfil in egresado.perfiles_academicos()
        }
        return escuela_pregunta in escuelas

    @property
    def alcance_display(self) -> str:
        if self.alcance == Encuesta.ALCANCE_ESCUELA and self.escuela:
            return f'Escuela: {self.escuela}'
        return 'Todas las escuelas'

    def clean(self) -> None:
        super().clean()
        if self.tipo == self.TIPO_TEXTO_CORTO:
            if not self.texto_maximo or self.texto_maximo < 1:
                raise ValidationError(
                    {'texto_maximo': 'Indique un máximo de caracteres mayor a cero.'}
                )
        if self.es_validador:
            if self.tipo not in self.TIPOS_VALIDADOR:
                raise ValidationError(
                    {
                        'es_validador': (
                            'El validador solo puede usarse en preguntas de texto corto o número entero.'
                        )
                    }
                )
            if not self.obligatoria:
                raise ValidationError(
                    {'obligatoria': 'La pregunta validadora debe ser obligatoria.'}
                )
            if self.encuesta_id:
                qs = self.encuesta.preguntas.filter(es_validador=True)
                if self.pk:
                    qs = qs.exclude(pk=self.pk)
                if qs.exists():
                    raise ValidationError(
                        {'es_validador': 'Ya existe una pregunta validadora en esta encuesta.'}
                    )
        if self.alcance == Encuesta.ALCANCE_ESCUELA and not (self.escuela or '').strip():
            raise ValidationError({'escuela': 'Seleccione la escuela para esta pregunta.'})
        if self.alcance == Encuesta.ALCANCE_TODOS:
            self.escuela = ''

    def save(self, *args, **kwargs) -> None:
        if self.tipo != self.TIPO_TEXTO_CORTO:
            self.texto_maximo = None
        elif self.texto_maximo is None:
            self.texto_maximo = 255
        if self.tipo not in self.TIPOS_VALIDADOR:
            self.es_validador = False
        super().save(*args, **kwargs)
        if not self.requiere_opciones():
            self.opciones.all().delete()
        if not self.requiere_filas_matriz():
            self.filas_matriz.all().delete()


class OpcionPregunta(models.Model):
    pregunta = models.ForeignKey(
        Pregunta,
        on_delete=models.CASCADE,
        related_name='opciones',
        verbose_name='Pregunta',
    )
    texto = models.TextField('Opción')
    orden = models.PositiveSmallIntegerField('Orden', default=1)

    class Meta:
        verbose_name = 'Opción'
        verbose_name_plural = 'Opciones'
        ordering = ['orden', 'pk']

    def __str__(self) -> str:
        return self.texto

    def save(self, *args, **kwargs) -> None:
        if self.orden is None:
            self.orden = 1
        super().save(*args, **kwargs)


class FilaMatrizPregunta(models.Model):
    pregunta = models.ForeignKey(
        Pregunta,
        on_delete=models.CASCADE,
        related_name='filas_matriz',
        verbose_name='Pregunta',
    )
    texto = models.TextField('Ítem')
    orden = models.PositiveSmallIntegerField('Orden', default=1)

    class Meta:
        verbose_name = 'Fila de matriz'
        verbose_name_plural = 'Filas de matriz'
        ordering = ['orden', 'pk']

    def __str__(self) -> str:
        return self.texto

    def save(self, *args, **kwargs) -> None:
        if self.orden is None:
            self.orden = 1
        super().save(*args, **kwargs)


class ReglaVisibilidadPregunta(models.Model):
    encuesta = models.ForeignKey(
        Encuesta,
        on_delete=models.CASCADE,
        related_name='reglas_visibilidad',
        verbose_name='Encuesta',
    )
    pregunta_disparadora = models.ForeignKey(
        Pregunta,
        on_delete=models.CASCADE,
        related_name='reglas_como_disparador',
        verbose_name='Pregunta disparadora',
    )
    opcion = models.ForeignKey(
        OpcionPregunta,
        on_delete=models.CASCADE,
        related_name='reglas_visibilidad',
        verbose_name='Opción',
    )
    preguntas_visibles = models.ManyToManyField(
        Pregunta,
        related_name='visible_por_reglas',
        verbose_name='Preguntas a mostrar',
        blank=True,
    )

    class Meta:
        verbose_name = 'Regla de visibilidad'
        verbose_name_plural = 'Reglas de visibilidad'
        constraints = [
            models.UniqueConstraint(
                fields=['pregunta_disparadora', 'opcion'],
                name='uniq_regla_visibilidad_disparador_opcion',
            ),
        ]

    def __str__(self) -> str:
        return f'{self.pregunta_disparadora} → {self.opcion.texto}'

    def clean(self) -> None:
        super().clean()
        if not self.pregunta_disparadora_id:
            return
        if self.pregunta_disparadora.tipo != Pregunta.TIPO_SELECCION_UNICA:
            raise ValidationError(
                {'pregunta_disparadora': 'Solo preguntas de selección única pueden ser disparadoras.'}
            )
        if self.opcion_id and self.opcion.pregunta_id != self.pregunta_disparadora_id:
            raise ValidationError({'opcion': 'La opción no pertenece a la pregunta disparadora.'})
        if self.encuesta_id and self.pregunta_disparadora.encuesta_id != self.encuesta_id:
            raise ValidationError({'pregunta_disparadora': 'La pregunta no pertenece a esta encuesta.'})
        if self.pk:
            orden_disparador = self.pregunta_disparadora.orden
            for pregunta in self.preguntas_visibles.all():
                if pregunta.encuesta_id != self.encuesta_id:
                    raise ValidationError(
                        {'preguntas_visibles': f'«{pregunta.titulo}» no pertenece a esta encuesta.'}
                    )
                if pregunta.orden <= orden_disparador:
                    raise ValidationError(
                        {
                            'preguntas_visibles': (
                                f'«{pregunta.titulo}» debe estar después de la pregunta disparadora.'
                            )
                        }
                    )
                if pregunta.pk == self.pregunta_disparadora_id:
                    raise ValidationError(
                        {'preguntas_visibles': 'No puede mostrar la pregunta disparadora.'}
                    )


class RespuestaEncuesta(models.Model):
    encuesta = models.ForeignKey(
        Encuesta,
        on_delete=models.CASCADE,
        related_name='respuestas',
        verbose_name='Encuesta',
    )
    egresado = models.ForeignKey(
        Egresado,
        on_delete=models.CASCADE,
        related_name='respuestas_encuestas',
        verbose_name='Egresado',
        null=True,
        blank=True,
    )
    # Reservado para V2: empleador evalúa a un egresado concreto.
    egresado_evaluado = models.ForeignKey(
        Egresado,
        on_delete=models.SET_NULL,
        related_name='evaluaciones_empleador',
        verbose_name='Egresado evaluado',
        null=True,
        blank=True,
    )
    valor_validador = models.CharField(
        'Valor validador',
        max_length=64,
        blank=True,
        null=True,
        db_index=True,
        help_text='Valor normalizado de la pregunta validadora (p. ej. DNI).',
    )
    completada_en = models.DateTimeField('Completada en', auto_now_add=True)
    actualizada_en = models.DateTimeField('Actualizada en', null=True, blank=True)

    class Meta:
        verbose_name = 'Respuesta de encuesta'
        verbose_name_plural = 'Respuestas de encuestas'
        constraints = [
            models.UniqueConstraint(
                fields=['encuesta', 'egresado'],
                name='uniq_respuesta_encuesta_egresado',
            ),
            models.UniqueConstraint(
                fields=['encuesta', 'valor_validador'],
                name='uniq_respuesta_encuesta_validador',
            ),
        ]

    def __str__(self) -> str:
        if self.egresado_id:
            return f'{self.egresado} — {self.encuesta}'
        if self.valor_validador:
            return f'{self.valor_validador} — {self.encuesta}'
        return f'Respuesta #{self.pk} — {self.encuesta}'

    def clean(self) -> None:
        super().clean()
        if self.encuesta_id and self.encuesta.es_para_egresado and not self.egresado_id:
            raise ValidationError({'egresado': 'La respuesta de egresado requiere un egresado.'})
        if self.encuesta_id and self.encuesta.es_para_empleador and not self.valor_validador:
            raise ValidationError(
                {'valor_validador': 'La respuesta de empleador requiere valor validador.'}
            )


class PublicacionBolsaLaboral(models.Model):
    ESTADO_BORRADOR = 'borrador'
    ESTADO_PUBLICADA = 'publicada'
    ESTADO_CHOICES = [
        (ESTADO_BORRADOR, 'Borrador'),
        (ESTADO_PUBLICADA, 'Publicada'),
    ]

    titulo = models.CharField('Título', max_length=200)
    imagen = models.ImageField('Imagen', upload_to='bolsa_laboral/%Y/%m/')
    descripcion = models.TextField('Descripción')
    enlace_contacto = models.URLField('Enlace de contacto')
    estado = models.CharField(
        'Estado',
        max_length=20,
        choices=ESTADO_CHOICES,
        default=ESTADO_BORRADOR,
    )
    creado_por = models.ForeignKey(
        Gestor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='publicaciones_bolsa_laboral',
        verbose_name='Creado por',
    )
    creado_en = models.DateTimeField('Creado en', auto_now_add=True)
    actualizado_en = models.DateTimeField('Actualizado en', auto_now=True)

    class Meta:
        verbose_name = 'Publicación de bolsa laboral'
        verbose_name_plural = 'Publicaciones de bolsa laboral'
        ordering = ['-actualizado_en']

    def __str__(self) -> str:
        return self.titulo


class ObligacionReenvioEncuesta(models.Model):
    ORIGEN_CRITERIO = 'criterio'
    ORIGEN_MANUAL = 'manual'
    ORIGEN_CHOICES = [
        (ORIGEN_CRITERIO, 'Por criterios'),
        (ORIGEN_MANUAL, 'Selección manual'),
    ]

    encuesta = models.ForeignKey(
        Encuesta,
        on_delete=models.CASCADE,
        related_name='obligaciones_reenvio',
        verbose_name='Encuesta',
    )
    egresado = models.ForeignKey(
        Egresado,
        on_delete=models.CASCADE,
        related_name='obligaciones_reenvio',
        verbose_name='Egresado',
    )
    origen = models.CharField('Origen', max_length=20, choices=ORIGEN_CHOICES)
    solicitado_por = models.ForeignKey(
        Gestor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='obligaciones_reenvio_solicitadas',
        verbose_name='Solicitado por',
    )
    solicitada_en = models.DateTimeField('Solicitada en', auto_now_add=True)
    cumplida_en = models.DateTimeField('Cumplida en', null=True, blank=True)
    activa = models.BooleanField('Activa', default=True)

    class Meta:
        verbose_name = 'Obligación de reenvío de encuesta'
        verbose_name_plural = 'Obligaciones de reenvío de encuesta'
        ordering = ['-solicitada_en', '-pk']
        constraints = [
            models.UniqueConstraint(
                fields=['encuesta', 'egresado'],
                condition=models.Q(activa=True, cumplida_en__isnull=True),
                name='uniq_obligacion_reenvio_activa',
            ),
        ]

    def __str__(self) -> str:
        return f'{self.egresado} — {self.encuesta}'


class EventoAuditoriaEncuesta(models.Model):
    TIPO_ENVIO_INICIAL = 'envio_inicial'
    TIPO_EDICION = 'edicion'
    TIPO_REENVIO = 'reenvio'
    TIPO_CHOICES = [
        (TIPO_ENVIO_INICIAL, 'Envío inicial'),
        (TIPO_EDICION, 'Edición'),
        (TIPO_REENVIO, 'Reenvío obligatorio'),
    ]

    tipo = models.CharField('Tipo', max_length=20, choices=TIPO_CHOICES)
    respuesta_encuesta = models.ForeignKey(
        RespuestaEncuesta,
        on_delete=models.CASCADE,
        related_name='eventos_auditoria',
        verbose_name='Respuesta de encuesta',
    )
    encuesta = models.ForeignKey(
        Encuesta,
        on_delete=models.CASCADE,
        related_name='eventos_auditoria',
        verbose_name='Encuesta',
    )
    egresado = models.ForeignKey(
        Egresado,
        on_delete=models.CASCADE,
        related_name='eventos_auditoria_encuesta',
        verbose_name='Egresado',
        null=True,
        blank=True,
    )
    registrado_en = models.DateTimeField('Registrado en', auto_now_add=True)
    snapshot_antes = models.JSONField('Estado anterior', default=dict, blank=True)
    snapshot_despues = models.JSONField('Estado posterior', default=dict, blank=True)
    cambios = models.JSONField('Cambios', default=list, blank=True)

    class Meta:
        verbose_name = 'Evento de auditoría de encuesta'
        verbose_name_plural = 'Eventos de auditoría de encuesta'
        ordering = ['-registrado_en', '-pk']

    def __str__(self) -> str:
        quien = self.egresado or f'respuesta #{self.respuesta_encuesta_id}'
        return f'{self.get_tipo_display()} — {quien} — {self.encuesta}'

    @property
    def total_cambios(self) -> int:
        return len(self.cambios or [])


class RespuestaPregunta(models.Model):
    respuesta_encuesta = models.ForeignKey(
        RespuestaEncuesta,
        on_delete=models.CASCADE,
        related_name='respuestas_preguntas',
        verbose_name='Respuesta de encuesta',
    )
    pregunta = models.ForeignKey(
        Pregunta,
        on_delete=models.CASCADE,
        related_name='respuestas',
        verbose_name='Pregunta',
    )
    valor_texto = models.TextField('Texto', blank=True)
    valor_entero = models.IntegerField('Entero', blank=True, null=True)
    valor_decimal = models.DecimalField(
        'Decimal',
        max_digits=12,
        decimal_places=4,
        blank=True,
        null=True,
    )
    opcion = models.ForeignKey(
        OpcionPregunta,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='respuestas_seleccion',
        verbose_name='Opción seleccionada',
    )

    class Meta:
        verbose_name = 'Respuesta a pregunta'
        verbose_name_plural = 'Respuestas a preguntas'
        constraints = [
            models.UniqueConstraint(
                fields=['respuesta_encuesta', 'pregunta'],
                name='uniq_respuesta_pregunta',
            ),
        ]


class RespuestaPreguntaOpcion(models.Model):
    respuesta_pregunta = models.ForeignKey(
        RespuestaPregunta,
        on_delete=models.CASCADE,
        related_name='opciones_seleccionadas',
    )
    opcion = models.ForeignKey(
        OpcionPregunta,
        on_delete=models.CASCADE,
        related_name='respuestas_multiples',
    )

    class Meta:
        verbose_name = 'Opción seleccionada (múltiple)'
        verbose_name_plural = 'Opciones seleccionadas (múltiple)'
        constraints = [
            models.UniqueConstraint(
                fields=['respuesta_pregunta', 'opcion'],
                name='uniq_respuesta_pregunta_opcion',
            ),
        ]


class RespuestaPreguntaCurso(models.Model):
    respuesta_pregunta = models.ForeignKey(
        RespuestaPregunta,
        on_delete=models.CASCADE,
        related_name='cursos_seleccionados',
    )
    clave = models.CharField('Clave del curso', max_length=64)
    etiqueta = models.CharField('Curso', max_length=350)
    es_ninguno = models.BooleanField('Es ninguno', default=False)

    class Meta:
        verbose_name = 'Curso seleccionado'
        verbose_name_plural = 'Cursos seleccionados'
        constraints = [
            models.UniqueConstraint(
                fields=['respuesta_pregunta', 'clave'],
                name='uniq_respuesta_pregunta_curso',
            ),
        ]

    def __str__(self) -> str:
        return self.etiqueta


class RespuestaMatriz(models.Model):
    respuesta_encuesta = models.ForeignKey(
        RespuestaEncuesta,
        on_delete=models.CASCADE,
        related_name='respuestas_matriz',
        verbose_name='Respuesta de encuesta',
    )
    fila = models.ForeignKey(
        FilaMatrizPregunta,
        on_delete=models.CASCADE,
        related_name='respuestas',
        verbose_name='Fila',
    )
    opcion = models.ForeignKey(
        OpcionPregunta,
        on_delete=models.CASCADE,
        related_name='respuestas_matriz_celda',
        verbose_name='Columna seleccionada',
    )

    class Meta:
        verbose_name = 'Respuesta de matriz'
        verbose_name_plural = 'Respuestas de matriz'
        constraints = [
            models.UniqueConstraint(
                fields=['respuesta_encuesta', 'fila'],
                name='uniq_respuesta_matriz_fila',
            ),
        ]


class IndicadorInstitucional(models.Model):
    """Indicador configurable (encuesta y/o SQL) para tableros UNHEVAL."""

    TIPO_PORCENTAJE_ENCUESTA = 'porcentaje_encuesta'
    TIPO_TIEMPO_EGRESO_TITULO = 'tiempo_egreso_titulo'
    TIPO_PCT_TITULO_2_ANIOS = 'pct_titulo_en_2_anios'
    TIPO_CHOICES = [
        (TIPO_PORCENTAJE_ENCUESTA, 'Porcentaje desde encuesta'),
        (TIPO_TIEMPO_EGRESO_TITULO, 'Tiempo promedio egreso → título (SQL)'),
        (TIPO_PCT_TITULO_2_ANIOS, '% titulado en ≤ 2 años post-egreso (SQL)'),
    ]

    codigo = models.CharField('Código', max_length=40, blank=True, db_index=True)
    nombre = models.CharField('Nombre', max_length=220)
    descripcion = models.TextField('Descripción', blank=True)
    tipo = models.CharField('Tipo', max_length=40, choices=TIPO_CHOICES)
    activo = models.BooleanField('Activo', default=True)
    excluir_no_aplica = models.BooleanField(
        'Excluir «No aplica» del denominador',
        default=True,
        help_text='Solo aplica a indicadores de porcentaje desde encuesta.',
    )
    opciones_positivas = models.ManyToManyField(
        OpcionPregunta,
        blank=True,
        related_name='indicadores_positivos',
        verbose_name='Opciones positivas',
    )
    creado_por = models.ForeignKey(
        Gestor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='indicadores_creados',
        verbose_name='Creado por',
    )
    creado_en = models.DateTimeField('Creado en', auto_now_add=True)
    actualizado_en = models.DateTimeField('Actualizado en', auto_now=True)

    class Meta:
        verbose_name = 'Indicador institucional'
        verbose_name_plural = 'Indicadores institucionales'
        ordering = ['codigo', 'nombre', 'pk']

    def __str__(self) -> str:
        if self.codigo:
            return f'{self.codigo} — {self.nombre}'
        return self.nombre

    @property
    def es_encuesta(self) -> bool:
        return self.tipo == self.TIPO_PORCENTAJE_ENCUESTA

    @property
    def es_sql(self) -> bool:
        return self.tipo in (
            self.TIPO_TIEMPO_EGRESO_TITULO,
            self.TIPO_PCT_TITULO_2_ANIOS,
        )


class IndicadorFuenteEncuesta(models.Model):
    indicador = models.ForeignKey(
        IndicadorInstitucional,
        on_delete=models.CASCADE,
        related_name='fuentes',
        verbose_name='Indicador',
    )
    encuesta = models.ForeignKey(
        Encuesta,
        on_delete=models.CASCADE,
        related_name='fuentes_indicador',
        verbose_name='Encuesta',
    )
    pregunta = models.ForeignKey(
        Pregunta,
        on_delete=models.CASCADE,
        related_name='fuentes_indicador',
        verbose_name='Pregunta',
    )
    filas_matriz = models.ManyToManyField(
        FilaMatrizPregunta,
        blank=True,
        related_name='fuentes_indicador',
        verbose_name='Filas de matriz',
        help_text='Vacío = todas las filas de la pregunta matriz.',
    )

    class Meta:
        verbose_name = 'Fuente de encuesta'
        verbose_name_plural = 'Fuentes de encuesta'
        constraints = [
            models.UniqueConstraint(
                fields=['indicador', 'pregunta'],
                name='uniq_indicador_fuente_pregunta',
            ),
        ]

    def __str__(self) -> str:
        return f'{self.encuesta_id}:{self.pregunta_id}'

    def clean(self) -> None:
        super().clean()
        if self.pregunta_id and self.encuesta_id and self.pregunta.encuesta_id != self.encuesta_id:
            raise ValidationError({'pregunta': 'La pregunta no pertenece a la encuesta seleccionada.'})


class TableroIndicadores(models.Model):
    nombre = models.CharField('Nombre', max_length=200)
    descripcion = models.TextField('Descripción', blank=True)
    activo = models.BooleanField('Activo', default=True)
    creado_por = models.ForeignKey(
        Gestor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='tableros_creados',
        verbose_name='Creado por',
    )
    creado_en = models.DateTimeField('Creado en', auto_now_add=True)
    actualizado_en = models.DateTimeField('Actualizado en', auto_now=True)
    indicadores = models.ManyToManyField(
        IndicadorInstitucional,
        through='TableroIndicadorItem',
        related_name='tableros',
        blank=True,
        verbose_name='Indicadores',
    )

    class Meta:
        verbose_name = 'Tablero de indicadores'
        verbose_name_plural = 'Tableros de indicadores'
        ordering = ['nombre', 'pk']

    def __str__(self) -> str:
        return self.nombre


class TableroIndicadorItem(models.Model):
    tablero = models.ForeignKey(
        TableroIndicadores,
        on_delete=models.CASCADE,
        related_name='items',
    )
    indicador = models.ForeignKey(
        IndicadorInstitucional,
        on_delete=models.CASCADE,
        related_name='items_tablero',
    )
    orden = models.PositiveSmallIntegerField('Orden', default=1)

    class Meta:
        verbose_name = 'Ítem de tablero'
        verbose_name_plural = 'Ítems de tablero'
        ordering = ['orden', 'pk']
        constraints = [
            models.UniqueConstraint(
                fields=['tablero', 'indicador'],
                name='uniq_tablero_indicador',
            ),
        ]

    def __str__(self) -> str:
        return f'{self.tablero_id}:{self.indicador_id}'
