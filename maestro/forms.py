from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.forms import inlineformset_factory

from .escuelas_catalogo import choices_carreras_pregrado, choices_escuelas_formulario, escuela_es_valida, resolver_nombre_escuela
from .models import (
    ConfiguracionLoginEgresado,
    Egresado,
    EgresadoTrayectoria,
    Encuesta,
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
    TableroIndicadorItem,
    TableroIndicadores,
)
from .posgrado_catalogo import (
    TIPO_POSGRADO_CHOICES,
    choices_programas_por_tipo,
    programa_es_valido,
    resolver_nombre_programa,
)

_FORM_INPUT = 'egresado-form__input'
_FORM_SELECT = 'egresado-form__select'
_FORM_TEXTAREA = 'egresado-form__textarea'

_AUTH_INPUT = 'auth-input'
_PASSWORD_MIN_LENGTH = 8


class _EgresadoPasswordMixin:
    def clean_password1(self) -> str:
        password1 = self.cleaned_data.get('password1', '')
        if len(password1) < _PASSWORD_MIN_LENGTH:
            raise forms.ValidationError(
                f'La contraseña debe tener al menos {_PASSWORD_MIN_LENGTH} caracteres.'
            )
        return password1

    def clean(self) -> dict:
        cleaned = super().clean()
        password1 = cleaned.get('password1')
        password2 = cleaned.get('password2')
        if password1 and password2 and password1 != password2:
            self.add_error('password2', 'Las contraseñas no coinciden.')
        return cleaned


class EgresadoActivacionApellidoForm(forms.Form):
    apellido_paterno = forms.CharField(
        label='Apellido paterno',
        max_length=120,
        widget=forms.TextInput(
            attrs={
                'class': _AUTH_INPUT,
                'autocomplete': 'off',
                'autofocus': True,
                'placeholder': 'Como figura en su registro',
            }
        ),
    )


class EgresadoActivacionPasswordForm(_EgresadoPasswordMixin, forms.Form):
    password1 = forms.CharField(
        label='Contraseña',
        widget=forms.PasswordInput(
            attrs={
                'class': _AUTH_INPUT,
                'autocomplete': 'new-password',
                'autofocus': True,
                'placeholder': f'Mínimo {_PASSWORD_MIN_LENGTH} caracteres',
            }
        ),
    )
    password2 = forms.CharField(
        label='Confirmar contraseña',
        widget=forms.PasswordInput(
            attrs={
                'class': _AUTH_INPUT,
                'autocomplete': 'new-password',
            }
        ),
    )


class EgresadoActivacionForm(EgresadoActivacionApellidoForm, EgresadoActivacionPasswordForm):
    """Formulario combinado (legado); el flujo actual usa dos pasos separados."""


class EgresadoIngresoPasswordForm(forms.Form):
    password = forms.CharField(
        label='Contraseña',
        widget=forms.PasswordInput(
            attrs={
                'class': _AUTH_INPUT,
                'autocomplete': 'current-password',
                'autofocus': True,
            }
        ),
    )


class GestorEgresadoResetPasswordForm(_EgresadoPasswordMixin, forms.Form):
    password1 = forms.CharField(
        label='Nueva contraseña',
        widget=forms.PasswordInput(
            attrs={
                'class': _FORM_INPUT,
                'autocomplete': 'new-password',
                'placeholder': f'Mínimo {_PASSWORD_MIN_LENGTH} caracteres',
            }
        ),
    )
    password2 = forms.CharField(
        label='Confirmar contraseña',
        widget=forms.PasswordInput(
            attrs={
                'class': _FORM_INPUT,
                'autocomplete': 'new-password',
            }
        ),
    )


class EgresadoCambiarPasswordForm(_EgresadoPasswordMixin, forms.Form):
    """Cambio de contraseña desde el perfil del egresado (requiere la actual)."""

    password_actual = forms.CharField(
        label='Contraseña actual',
        widget=forms.PasswordInput(
            attrs={
                'class': _FORM_INPUT,
                'autocomplete': 'current-password',
                'autofocus': True,
            }
        ),
    )
    password1 = forms.CharField(
        label='Nueva contraseña',
        widget=forms.PasswordInput(
            attrs={
                'class': _FORM_INPUT,
                'autocomplete': 'new-password',
                'placeholder': f'Mínimo {_PASSWORD_MIN_LENGTH} caracteres',
            }
        ),
    )
    password2 = forms.CharField(
        label='Confirmar nueva contraseña',
        widget=forms.PasswordInput(
            attrs={
                'class': _FORM_INPUT,
                'autocomplete': 'new-password',
            }
        ),
    )

    def __init__(self, egresado: Egresado, *args, **kwargs):
        self.egresado = egresado
        super().__init__(*args, **kwargs)

    def clean_password_actual(self) -> str:
        actual = self.cleaned_data.get('password_actual') or ''
        if not self.egresado.check_password(actual):
            raise forms.ValidationError('La contraseña actual no es correcta.')
        return actual


class GestorEgresadoCrearForm(_EgresadoPasswordMixin, forms.ModelForm):
    """Alta manual de egresado en el portal (sin consulta a SQL Server)."""

    password1 = forms.CharField(
        label='Contraseña inicial',
        required=False,
        widget=forms.PasswordInput(
            attrs={
                'class': _FORM_INPUT,
                'autocomplete': 'new-password',
                'placeholder': f'Opcional · mínimo {_PASSWORD_MIN_LENGTH} caracteres',
            }
        ),
        help_text=(
            'Si la deja vacía, el egresado activará la cuenta con su apellido paterno '
            'en el primer ingreso.'
        ),
    )
    password2 = forms.CharField(
        label='Confirmar contraseña',
        required=False,
        widget=forms.PasswordInput(
            attrs={
                'class': _FORM_INPUT,
                'autocomplete': 'new-password',
            }
        ),
    )

    class Meta:
        model = Egresado
        fields = [
            'dni',
            'apellido_paterno',
            'apellido_materno',
            'nombres',
            'correo',
            'celular',
            'codigo',
            'facultad',
            'escuela',
            'nivel_academico',
            'tipo_posgrado',
            'programa_posgrado',
            'anio_ingreso',
            'anio_egreso',
        ]
        widgets = {
            'dni': forms.TextInput(attrs={'class': _FORM_INPUT, 'inputmode': 'numeric'}),
            'apellido_paterno': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'apellido_materno': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'nombres': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'correo': forms.EmailInput(attrs={'class': _FORM_INPUT}),
            'celular': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'codigo': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'facultad': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'escuela': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'nivel_academico': forms.Select(attrs={'class': _FORM_SELECT}),
            'tipo_posgrado': forms.Select(attrs={'class': _FORM_SELECT}),
            'programa_posgrado': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'anio_ingreso': forms.NumberInput(attrs={'class': _FORM_INPUT}),
            'anio_egreso': forms.NumberInput(attrs={'class': _FORM_INPUT}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['tipo_posgrado'].required = False
        self.fields['tipo_posgrado'].choices = [('', '—')] + list(TIPO_POSGRADO_CHOICES)
        self.fields['escuela'].help_text = (
            'Nombre de la escuela o programa; se usa para filtrar encuestas.'
        )

    def clean_dni(self) -> str:
        from .utils import normalize_dni

        dni = normalize_dni(self.cleaned_data.get('dni', ''))
        if not dni:
            raise forms.ValidationError('Ingrese un DNI válido.')
        if Egresado.objects.filter(dni=dni).exists():
            raise forms.ValidationError('Ya existe un egresado con ese DNI.')
        return dni

    def clean_password1(self) -> str:
        password1 = self.cleaned_data.get('password1', '') or ''
        if not password1:
            return ''
        return super().clean_password1()

    def clean(self) -> dict:
        cleaned = super().clean()
        password1 = cleaned.get('password1') or ''
        password2 = cleaned.get('password2') or ''
        if password1 or password2:
            if password1 != password2:
                self.add_error('password2', 'Las contraseñas no coinciden.')
        nivel = cleaned.get('nivel_academico')
        if nivel == Egresado.NIVEL_ACADEMICO_POSGRADO:
            if not (cleaned.get('programa_posgrado') or '').strip():
                self.add_error(
                    'programa_posgrado',
                    'Indique el programa de posgrado.',
                )
        else:
            cleaned['tipo_posgrado'] = ''
            cleaned['programa_posgrado'] = ''
        return cleaned

    def save(self, commit=True):
        egresado = super().save(commit=False)
        password = self.cleaned_data.get('password1') or ''
        if commit:
            egresado.save()
            if password:
                egresado.set_password(password)
        return egresado


class GestorEgresadoEditarForm(forms.ModelForm):
    """Edición completa de egresado desde el portal (correcciones ante errores de origen)."""

    class Meta:
        model = Egresado
        fields = [
            'dni',
            'apellido_paterno',
            'apellido_materno',
            'nombres',
            'fecha_nacimiento',
            'sexo',
            'correo',
            'celular',
            'direccion',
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
            'departamento_nacimiento',
            'provincia_nacimiento',
            'distrito_nacimiento',
        ]
        widgets = {
            'dni': forms.TextInput(attrs={'class': _FORM_INPUT, 'inputmode': 'numeric'}),
            'apellido_paterno': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'apellido_materno': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'nombres': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'fecha_nacimiento': forms.DateInput(attrs={'class': _FORM_INPUT, 'type': 'date'}),
            'sexo': forms.Select(attrs={'class': _FORM_SELECT}),
            'correo': forms.EmailInput(attrs={'class': _FORM_INPUT}),
            'celular': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'direccion': forms.Textarea(attrs={'class': _FORM_TEXTAREA, 'rows': 3}),
            'codigo': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'id_sit_alum': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'situacion_academica': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'tiempo_estudio': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'anio_ingreso': forms.NumberInput(attrs={'class': _FORM_INPUT}),
            'anio_egreso': forms.NumberInput(attrs={'class': _FORM_INPUT}),
            'facultad': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'escuela': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'nivel_academico': forms.Select(attrs={'class': _FORM_SELECT}),
            'tipo_posgrado': forms.Select(attrs={'class': _FORM_SELECT}),
            'programa_posgrado': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'departamento_nacimiento': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'provincia_nacimiento': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'distrito_nacimiento': forms.TextInput(attrs={'class': _FORM_INPUT}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['tipo_posgrado'].required = False
        self.fields['tipo_posgrado'].choices = [('', '—')] + list(TIPO_POSGRADO_CHOICES)

    def clean_dni(self) -> str:
        from .utils import normalize_dni

        dni = normalize_dni(self.cleaned_data.get('dni', ''))
        if not dni:
            raise forms.ValidationError('Ingrese un DNI válido.')
        qs = Egresado.objects.filter(dni=dni)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError('Ya existe un egresado con ese DNI.')
        return dni

    def clean(self) -> dict:
        cleaned = super().clean()
        nivel = cleaned.get('nivel_academico')
        if nivel == Egresado.NIVEL_ACADEMICO_POSGRADO:
            if not (cleaned.get('programa_posgrado') or cleaned.get('escuela') or '').strip():
                self.add_error(
                    'programa_posgrado',
                    'Indique el programa de posgrado o la escuela/programa.',
                )
        return cleaned


class EgresadoTrayectoriaForm(forms.ModelForm):
    class Meta:
        model = EgresadoTrayectoria
        fields = [
            'codigo',
            'id_alumno',
            'id_sit_alum',
            'situacion_academica',
            'anio_ingreso',
            'anio_egreso',
            'tiempo_estudio',
            'facultad',
            'escuela',
            'id_gen',
            'cod_fac',
            'cod_eap',
            'id_niv_acad',
            'nivel_academico',
            'tipo_posgrado',
            'programa_posgrado',
        ]
        widgets = {
            'codigo': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'id_alumno': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'id_sit_alum': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'situacion_academica': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'anio_ingreso': forms.NumberInput(attrs={'class': _FORM_INPUT}),
            'anio_egreso': forms.NumberInput(attrs={'class': _FORM_INPUT}),
            'tiempo_estudio': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'facultad': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'escuela': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'id_gen': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'cod_fac': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'cod_eap': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'id_niv_acad': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'nivel_academico': forms.Select(attrs={'class': _FORM_SELECT}),
            'tipo_posgrado': forms.Select(attrs={'class': _FORM_SELECT}),
            'programa_posgrado': forms.TextInput(attrs={'class': _FORM_INPUT}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['tipo_posgrado'].required = False
        self.fields['tipo_posgrado'].choices = [('', '—')] + list(TIPO_POSGRADO_CHOICES)

    def _tiene_contenido(self, cleaned: dict) -> bool:
        for campo in (
            'codigo',
            'id_alumno',
            'id_sit_alum',
            'situacion_academica',
            'anio_ingreso',
            'anio_egreso',
            'tiempo_estudio',
            'facultad',
            'escuela',
            'id_gen',
            'cod_fac',
            'cod_eap',
            'id_niv_acad',
            'tipo_posgrado',
            'programa_posgrado',
        ):
            valor = cleaned.get(campo)
            if valor not in (None, ''):
                return True
        return False

    def has_changed(self) -> bool:
        if self.instance.pk:
            return super().has_changed()
        # Evita guardar la fila extra vacía del formset.
        if not self.is_bound:
            return False
        datos = {name: self.data.get(self.add_prefix(name)) for name in self.fields}
        return self._tiene_contenido(datos)

    def clean(self) -> dict:
        cleaned = super().clean()
        if cleaned.get('DELETE') or not self._tiene_contenido(cleaned):
            return cleaned
        escuela = (cleaned.get('escuela') or '').strip()
        programa = (cleaned.get('programa_posgrado') or '').strip()
        if not escuela and not programa and not (cleaned.get('codigo') or '').strip():
            self.add_error(
                'escuela',
                'Indique al menos escuela/programa o código.',
            )
        nivel = cleaned.get('nivel_academico')
        if nivel == Egresado.NIVEL_ACADEMICO_POSGRADO and not programa and escuela:
            cleaned['programa_posgrado'] = escuela
        return cleaned


EgresadoTrayectoriaFormSet = inlineformset_factory(
    Egresado,
    EgresadoTrayectoria,
    form=EgresadoTrayectoriaForm,
    extra=1,
    can_delete=True,
)


class UsuarioEscuelaForm(forms.ModelForm):
    """Alta/edición de usuarios escuela (gestores con alcance restringido)."""

    password1 = forms.CharField(
        label='Contraseña',
        required=False,
        widget=forms.PasswordInput(
            attrs={
                'class': _FORM_INPUT,
                'autocomplete': 'new-password',
                'placeholder': f'Mínimo {_PASSWORD_MIN_LENGTH} caracteres',
            }
        ),
    )
    password2 = forms.CharField(
        label='Confirmar contraseña',
        required=False,
        widget=forms.PasswordInput(
            attrs={
                'class': _FORM_INPUT,
                'autocomplete': 'new-password',
            }
        ),
    )
    programas_permitidos = forms.ModelMultipleChoiceField(
        label='Escuelas / programas asignados',
        queryset=None,
        required=True,
        widget=forms.SelectMultiple(
            attrs={
                'class': f'{_FORM_SELECT} encuesta-multiselect',
                'size': 12,
            }
        ),
        help_text='Solo podrá crear encuestas y ver resultados para estos programas.',
    )

    class Meta:
        model = Gestor
        fields = ['username', 'first_name', 'last_name', 'email', 'is_active']
        widgets = {
            'username': forms.TextInput(attrs={'class': _FORM_INPUT, 'autocomplete': 'off'}),
            'first_name': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'last_name': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'email': forms.EmailInput(attrs={'class': _FORM_INPUT}),
            'is_active': forms.CheckboxInput(attrs={'class': 'encuesta-checkbox'}),
        }
        labels = {
            'username': 'Usuario',
            'first_name': 'Nombres',
            'last_name': 'Apellidos',
            'email': 'Correo',
            'is_active': 'Cuenta activa',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['programas_permitidos'].queryset = ProgramaAcademico.objects.filter(
            activo=True,
        ).order_by('nivel', 'tipo_posgrado', 'orden', 'nombre')
        if self.instance.pk:
            self.fields['programas_permitidos'].initial = self.instance.programas_permitidos.all()
            self.fields['password1'].help_text = 'Déjela vacía para no cambiar la contraseña.'
        else:
            self.fields['password1'].required = True
            self.fields['password2'].required = True

    def clean_password1(self) -> str:
        password1 = self.cleaned_data.get('password1', '') or ''
        if not password1:
            if self.instance.pk:
                return ''
            raise forms.ValidationError('Ingrese una contraseña.')
        if len(password1) < _PASSWORD_MIN_LENGTH:
            raise forms.ValidationError(
                f'La contraseña debe tener al menos {_PASSWORD_MIN_LENGTH} caracteres.'
            )
        return password1

    def clean(self) -> dict:
        cleaned = super().clean()
        password1 = cleaned.get('password1') or ''
        password2 = cleaned.get('password2') or ''
        if password1 or password2 or not self.instance.pk:
            if password1 != password2:
                self.add_error('password2', 'Las contraseñas no coinciden.')
        return cleaned

    def save(self, commit=True):
        usuario: Gestor = super().save(commit=False)
        usuario.es_usuario_escuela = True
        usuario.es_administrador = False
        password = self.cleaned_data.get('password1') or ''
        if password:
            usuario.set_password(password)
        if commit:
            usuario.save()
            usuario.programas_permitidos.set(self.cleaned_data['programas_permitidos'])
        return usuario


class GestorAuthenticationForm(AuthenticationForm):
    username = forms.CharField(
        label='Usuario',
        widget=forms.TextInput(
            attrs={
                'class': _AUTH_INPUT,
                'autofocus': True,
                'autocomplete': 'username',
                'autocapitalize': 'none',
            }
        ),
    )
    password = forms.CharField(
        label='Contraseña',
        widget=forms.PasswordInput(
            attrs={'class': _AUTH_INPUT, 'autocomplete': 'current-password'}
        ),
    )


class EgresadoDNForm(forms.Form):
    dni = forms.CharField(
        label='DNI',
        max_length=20,
        widget=forms.TextInput(
            attrs={
                'class': _AUTH_INPUT,
                'autocomplete': 'off',
                'autofocus': True,
                'inputmode': 'numeric',
                'placeholder': 'Ej. 12345678',
            }
        ),
    )


class EgresadoPerfilForm(forms.ModelForm):
    """Solo campos que el egresado puede actualizar desde el portal."""

    class Meta:
        model = Egresado
        fields = [
            'correo',
            'celular',
            'departamento_nacimiento',
            'provincia_nacimiento',
            'distrito_nacimiento',
            'direccion',
        ]
        widgets = {
            'correo': forms.EmailInput(),
            'celular': forms.TextInput(),
            'departamento_nacimiento': forms.TextInput(),
            'provincia_nacimiento': forms.TextInput(),
            'distrito_nacimiento': forms.TextInput(),
            'direccion': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Textarea):
                css_class = 'egresado-form__textarea'
            else:
                css_class = 'egresado-form__input'
            field.widget.attrs['class'] = css_class


class EncuestaForm(forms.ModelForm):
    carreras_pregrado = forms.MultipleChoiceField(
        label='Carreras de pregrado',
        required=False,
        choices=[],
        widget=forms.SelectMultiple(
            attrs={
                'class': f'{_FORM_SELECT} encuesta-multiselect',
                'id': 'id_carreras_pregrado',
                'size': 10,
            }
        ),
    )
    tipo_posgrado = forms.ChoiceField(
        label='Tipo de posgrado',
        required=False,
        choices=TIPO_POSGRADO_CHOICES,
        widget=forms.RadioSelect(attrs={'class': 'encuesta-tipo-posgrado-radio'}),
    )
    programas_posgrado = forms.MultipleChoiceField(
        label='Programas de posgrado',
        required=False,
        choices=[],
        widget=forms.SelectMultiple(
            attrs={
                'class': f'{_FORM_SELECT} encuesta-multiselect',
                'id': 'id_programas_posgrado',
                'size': 8,
            }
        ),
    )

    class Meta:
        model = Encuesta
        fields = ['titulo', 'descripcion', 'nivel', 'permite_edicion_egresado', 'es_obligatoria']
        widgets = {
            'titulo': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'descripcion': forms.Textarea(attrs={'class': _FORM_TEXTAREA, 'rows': 4}),
            'nivel': forms.RadioSelect(attrs={'class': 'encuesta-nivel-radio'}),
            'permite_edicion_egresado': forms.CheckboxInput(attrs={'class': 'encuesta-checkbox'}),
            'es_obligatoria': forms.CheckboxInput(attrs={'class': 'encuesta-checkbox'}),
        }
        labels = {
            'nivel': '¿Para quién es la encuesta?',
            'permite_edicion_egresado': 'Permitir que el egresado edite sus respuestas',
            'es_obligatoria': 'Encuesta obligatoria (requerida para bolsa laboral y constancia)',
        }

    def __init__(self, *args, gestor=None, **kwargs):
        self.gestor = gestor
        super().__init__(*args, **kwargs)
        self.fields['carreras_pregrado'].choices = self._choices_carreras_filtradas()

        tipo = None
        if self.is_bound:
            tipo = self.data.get('tipo_posgrado')
        elif self.instance.pk:
            tipo = self.instance.tipo_posgrado
        if tipo:
            self.fields['programas_posgrado'].choices = self._choices_programas_filtradas(tipo)
        else:
            self.fields['programas_posgrado'].choices = self._choices_programas_filtradas(
                Encuesta.TIPO_POSGRADO_MAESTRIA
            )

        if self.instance.pk:
            self.fields['carreras_pregrado'].initial = self.instance.carreras_pregrado or []
            self.fields['tipo_posgrado'].initial = self.instance.tipo_posgrado or ''
            self.fields['programas_posgrado'].initial = self.instance.programas_posgrado or []

    def _nombres_permitidos(self) -> set[str]:
        from .utils import normalizar_escuela

        if not self.gestor or not getattr(self.gestor, 'acceso_restringido_escuela', False):
            return set()
        return self.gestor.nombres_programas_permitidos()

    def _choices_carreras_filtradas(self):
        from .utils import normalizar_escuela

        choices = choices_carreras_pregrado()
        permitidos = self._nombres_permitidos()
        if not permitidos:
            return choices
        return [
            (valor, etiqueta)
            for valor, etiqueta in choices
            if normalizar_escuela(resolver_nombre_escuela(valor) or valor) in permitidos
        ]

    def _choices_programas_filtradas(self, tipo: str):
        from .utils import normalizar_escuela

        choices = choices_programas_por_tipo(tipo)
        permitidos = self._nombres_permitidos()
        if not permitidos:
            return choices
        return [
            (valor, etiqueta)
            for valor, etiqueta in choices
            if normalizar_escuela(resolver_nombre_programa(tipo, valor) or valor) in permitidos
        ]

    def clean(self):
        cleaned = super().clean()
        nivel = cleaned.get('nivel')
        from .utils import normalizar_escuela

        permitidos = self._nombres_permitidos()

        if nivel == Encuesta.NIVEL_PREGRADO:
            carreras_raw = cleaned.get('carreras_pregrado') or []
            carreras = []
            for valor in carreras_raw:
                nombre = resolver_nombre_escuela(valor) or valor
                if not escuela_es_valida(nombre):
                    self.add_error('carreras_pregrado', f'Carrera no válida: {valor}')
                    continue
                if permitidos and normalizar_escuela(nombre) not in permitidos:
                    self.add_error(
                        'carreras_pregrado',
                        f'No tiene permiso para la carrera: {nombre}',
                    )
                    continue
                carreras.append(nombre)
            if not carreras:
                self.add_error(
                    'carreras_pregrado',
                    'Seleccione al menos una carrera de pregrado.',
                )
            cleaned['carreras_pregrado'] = carreras
            cleaned['tipo_posgrado'] = ''
            cleaned['programas_posgrado'] = []

        elif nivel == Encuesta.NIVEL_POSGRADO:
            tipo = cleaned.get('tipo_posgrado')
            if not tipo:
                self.add_error('tipo_posgrado', 'Seleccione el tipo de posgrado.')
            programas_raw = cleaned.get('programas_posgrado') or []
            programas = []
            for valor in programas_raw:
                nombre = resolver_nombre_programa(tipo, valor) or valor
                if not programa_es_valido(tipo, nombre):
                    self.add_error('programas_posgrado', f'Programa no válido: {valor}')
                    continue
                if permitidos and normalizar_escuela(nombre) not in permitidos:
                    self.add_error(
                        'programas_posgrado',
                        f'No tiene permiso para el programa: {nombre}',
                    )
                    continue
                programas.append(nombre)
            if not programas:
                self.add_error(
                    'programas_posgrado',
                    'Seleccione al menos un programa de posgrado.',
                )
            cleaned['tipo_posgrado'] = tipo or ''
            cleaned['programas_posgrado'] = programas
            cleaned['carreras_pregrado'] = []

        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        if self.cleaned_data:
            instance.carreras_pregrado = self.cleaned_data.get('carreras_pregrado', [])
            instance.tipo_posgrado = self.cleaned_data.get('tipo_posgrado', '')
            instance.programas_posgrado = self.cleaned_data.get('programas_posgrado', [])
        if commit:
            instance.save()
        return instance


class PreguntaForm(forms.ModelForm):
    class Meta:
        model = Pregunta
        fields = ['titulo', 'tipo', 'texto_maximo', 'obligatoria', 'alcance', 'escuela']
        widgets = {
            'titulo': forms.Textarea(attrs={'class': _FORM_TEXTAREA, 'rows': 3}),
            'tipo': forms.Select(attrs={'class': _FORM_SELECT, 'id': 'id_tipo'}),
            'texto_maximo': forms.NumberInput(attrs={'class': _FORM_INPUT, 'min': 1}),
            'obligatoria': forms.CheckboxInput(),
            'alcance': forms.RadioSelect(attrs={'class': 'encuesta-alcance-radio'}),
        }
        labels = {
            'alcance': '¿Para qué escuelas aplica esta pregunta?',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['escuela'] = forms.ChoiceField(
            label='Escuela',
            required=False,
            choices=choices_escuelas_formulario(),
            widget=forms.Select(attrs={'class': _FORM_SELECT, 'id': 'id_pregunta_escuela'}),
        )
        if self.instance.pk and self.instance.escuela:
            self.fields['escuela'].initial = self.instance.escuela
        tipo = None
        if self.is_bound:
            tipo = self.data.get('tipo')
        elif self.instance.pk:
            tipo = self.instance.tipo
        if tipo != Pregunta.TIPO_TEXTO_CORTO:
            self.fields['texto_maximo'].required = False

    def clean(self):
        cleaned = super().clean()
        tipo = cleaned.get('tipo')
        if tipo == Pregunta.TIPO_TEXTO_CORTO:
            maximo = cleaned.get('texto_maximo')
            if not maximo or maximo < 1:
                self.add_error(
                    'texto_maximo',
                    'Indique un máximo de caracteres mayor a cero.',
                )
        else:
            cleaned['texto_maximo'] = None
        alcance = cleaned.get('alcance')
        escuela = (cleaned.get('escuela') or '').strip()
        if alcance == Encuesta.ALCANCE_ESCUELA and not escuela:
            self.add_error('escuela', 'Seleccione la escuela para esta pregunta.')
        elif alcance == Encuesta.ALCANCE_ESCUELA and not escuela_es_valida(escuela):
            self.add_error('escuela', 'Seleccione una escuela válida del catálogo.')
        if alcance == Encuesta.ALCANCE_TODOS:
            cleaned['escuela'] = ''
        return cleaned


class OpcionPreguntaForm(forms.ModelForm):
    class Meta:
        model = OpcionPregunta
        fields = ['texto']
        widgets = {
            'texto': forms.Textarea(
                attrs={
                    'class': f'{_FORM_TEXTAREA} encuesta-opcion-texto',
                    'placeholder': 'Texto de la opción',
                    'rows': 2,
                    'list': 'opciones-sugerencias',
                    'autocomplete': 'off',
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['texto'].required = False

    def clean(self):
        cleaned = super().clean()
        if cleaned and not cleaned.get('DELETE') and not (cleaned.get('texto') or '').strip():
            cleaned['DELETE'] = True
        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        if instance.orden is None:
            instance.orden = 1
        if commit:
            instance.save()
        return instance


class BaseOpcionPreguntaFormSet(forms.BaseInlineFormSet):
    def __init__(self, *args, **kwargs):
        instance = kwargs.get('instance')
        self.extra = 0 if instance and instance.pk else 3
        super().__init__(*args, **kwargs)


OpcionPreguntaFormSet = inlineformset_factory(
    Pregunta,
    OpcionPregunta,
    form=OpcionPreguntaForm,
    formset=BaseOpcionPreguntaFormSet,
    fields=['texto'],
    extra=0,
    can_delete=True,
)


def validar_opciones_formset(formset, tipo_pregunta: str) -> None:
    if tipo_pregunta not in Pregunta.TIPOS_CON_OPCIONES:
        return
    opciones_validas = 0
    for form in formset.forms:
        if not hasattr(form, 'cleaned_data'):
            continue
        if form.cleaned_data.get('DELETE'):
            continue
        texto = (form.cleaned_data.get('texto') or '').strip()
        if texto:
            opciones_validas += 1
    if opciones_validas < 2:
        raise forms.ValidationError(
            'Debe definir al menos 2 columnas de la escala con texto.'
        )


class FilaMatrizPreguntaForm(forms.ModelForm):
    class Meta:
        model = FilaMatrizPregunta
        fields = ['texto']
        widgets = {
            'texto': forms.Textarea(
                attrs={
                    'class': f'{_FORM_TEXTAREA} encuesta-fila-texto',
                    'placeholder': 'Descripción del ítem a calificar',
                    'rows': 2,
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['texto'].required = False

    def clean(self):
        cleaned = super().clean()
        if cleaned and not cleaned.get('DELETE') and not (cleaned.get('texto') or '').strip():
            cleaned['DELETE'] = True
        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        if instance.orden is None:
            instance.orden = 1
        if commit:
            instance.save()
        return instance


class BaseFilaMatrizPreguntaFormSet(forms.BaseInlineFormSet):
    def __init__(self, *args, **kwargs):
        instance = kwargs.get('instance')
        self.extra = 0 if instance and instance.pk else 3
        super().__init__(*args, **kwargs)


FilaMatrizPreguntaFormSet = inlineformset_factory(
    Pregunta,
    FilaMatrizPregunta,
    form=FilaMatrizPreguntaForm,
    formset=BaseFilaMatrizPreguntaFormSet,
    fields=['texto'],
    extra=0,
    can_delete=True,
)


class EncuestaPublicarForm(forms.Form):
    ALCANCE_TODOS = Encuesta.ALCANCE_TODOS
    ALCANCE_ESCUELA = Encuesta.ALCANCE_ESCUELA

    alcance = forms.ChoiceField(
        label='¿A quién se dirige la encuesta?',
        choices=Encuesta.ALCANCE_CHOICES,
        widget=forms.RadioSelect(attrs={'class': 'encuesta-alcance-radio'}),
        initial=ALCANCE_TODOS,
    )
    escuela = forms.ChoiceField(
        label='Escuela',
        required=False,
        widget=forms.Select(attrs={'class': _FORM_SELECT, 'id': 'id_escuela_publicar'}),
    )
    permite_edicion_egresado = forms.BooleanField(
        label='Permitir que el egresado edite sus respuestas después de enviar',
        required=False,
        initial=False,
        widget=forms.CheckboxInput(attrs={'class': 'encuesta-checkbox'}),
    )

    def __init__(self, encuesta=None, *args, **kwargs):
        self.encuesta = encuesta
        super().__init__(*args, **kwargs)
        self.fields['escuela'].choices = choices_escuelas_formulario()
        if encuesta and encuesta.nivel == Encuesta.NIVEL_POSGRADO:
            self.fields['alcance'].initial = self.ALCANCE_TODOS
        if encuesta:
            self.fields['permite_edicion_egresado'].initial = encuesta.permite_edicion_egresado

    def clean(self):
        cleaned = super().clean()
        if self.encuesta and self.encuesta.nivel == Encuesta.NIVEL_POSGRADO:
            cleaned['alcance'] = self.ALCANCE_TODOS
            cleaned['escuela'] = ''
            return cleaned
        alcance = cleaned.get('alcance')
        escuela = (cleaned.get('escuela') or '').strip()
        if alcance == self.ALCANCE_ESCUELA and not escuela:
            self.add_error('escuela', 'Seleccione la escuela para esta encuesta.')
        elif alcance == self.ALCANCE_ESCUELA and not escuela_es_valida(escuela):
            self.add_error('escuela', 'Seleccione una escuela válida del catálogo.')
        if alcance == self.ALCANCE_TODOS:
            cleaned['escuela'] = ''
        return cleaned


class EncuestaEmpleadorForm(forms.ModelForm):
    class Meta:
        model = Encuesta
        fields = ['titulo', 'descripcion']
        widgets = {
            'titulo': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'descripcion': forms.Textarea(attrs={'class': _FORM_TEXTAREA, 'rows': 4}),
        }

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.destino = Encuesta.DESTINO_EMPLEADOR
        instance.es_obligatoria = False
        instance.permite_edicion_egresado = False
        instance.alcance = Encuesta.ALCANCE_TODOS
        instance.escuela = ''
        instance.carreras_pregrado = []
        instance.programas_posgrado = []
        instance.tipo_posgrado = ''
        if commit:
            instance.save()
        return instance


class PreguntaEmpleadorForm(forms.ModelForm):
    class Meta:
        model = Pregunta
        fields = ['titulo', 'tipo', 'texto_maximo', 'obligatoria', 'es_validador']
        widgets = {
            'titulo': forms.Textarea(attrs={'class': _FORM_TEXTAREA, 'rows': 3}),
            'tipo': forms.Select(attrs={'class': _FORM_SELECT, 'id': 'id_tipo'}),
            'texto_maximo': forms.NumberInput(attrs={'class': _FORM_INPUT, 'min': 1}),
            'obligatoria': forms.CheckboxInput(),
            'es_validador': forms.CheckboxInput(attrs={'id': 'id_es_validador'}),
        }
        labels = {
            'es_validador': 'Usar como validador (único por encuesta, p. ej. DNI)',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['tipo'].choices = Pregunta.TIPO_CHOICES_EMPLEADOR
        tipo = None
        if self.is_bound:
            tipo = self.data.get('tipo')
        elif self.instance.pk:
            tipo = self.instance.tipo
        if tipo != Pregunta.TIPO_TEXTO_CORTO:
            self.fields['texto_maximo'].required = False

    def clean(self):
        cleaned = super().clean()
        tipo = cleaned.get('tipo')
        if tipo == Pregunta.TIPO_TEXTO_CORTO:
            maximo = cleaned.get('texto_maximo')
            if not maximo or maximo < 1:
                self.add_error(
                    'texto_maximo',
                    'Indique un máximo de caracteres mayor a cero.',
                )
        else:
            cleaned['texto_maximo'] = None
        if cleaned.get('es_validador'):
            cleaned['obligatoria'] = True
            if tipo not in Pregunta.TIPOS_VALIDADOR:
                self.add_error(
                    'es_validador',
                    'El validador solo puede usarse en texto corto o número entero.',
                )
        cleaned['alcance'] = Encuesta.ALCANCE_TODOS
        cleaned['escuela'] = ''
        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.alcance = Encuesta.ALCANCE_TODOS
        instance.escuela = ''
        if instance.es_validador:
            instance.obligatoria = True
        if commit:
            instance.save()
        return instance


class ReglaVisibilidadForm(forms.Form):
    pregunta_disparadora = forms.ModelChoiceField(
        label='Pregunta disparadora',
        queryset=Pregunta.objects.none(),
        widget=forms.Select(attrs={'class': _FORM_SELECT, 'id': 'id_pregunta_disparadora'}),
    )
    opcion = forms.ModelChoiceField(
        label='Opción que activa la visualización',
        queryset=OpcionPregunta.objects.none(),
        widget=forms.Select(attrs={'class': _FORM_SELECT, 'id': 'id_opcion_disparadora'}),
    )
    preguntas_visibles = forms.ModelMultipleChoiceField(
        label='Preguntas a mostrar',
        queryset=Pregunta.objects.none(),
        widget=forms.CheckboxSelectMultiple(attrs={'class': 'encuesta-reglas-checklist'}),
        required=True,
    )

    def __init__(self, encuesta: Encuesta, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.encuesta = encuesta
        disparadoras = Pregunta.objects.filter(
            encuesta=encuesta,
            tipo=Pregunta.TIPO_SELECCION_UNICA,
        ).order_by('orden', 'pk')
        self.fields['pregunta_disparadora'].queryset = disparadoras
        self.fields['opcion'].queryset = OpcionPregunta.objects.filter(
            pregunta__encuesta=encuesta,
            pregunta__tipo=Pregunta.TIPO_SELECCION_UNICA,
        ).select_related('pregunta').order_by('pregunta__orden', 'orden', 'pk')
        self.fields['preguntas_visibles'].queryset = Pregunta.objects.filter(
            encuesta=encuesta,
        ).order_by('orden', 'pk')

    def clean(self):
        cleaned = super().clean()
        disparadora = cleaned.get('pregunta_disparadora')
        opcion = cleaned.get('opcion')
        visibles = cleaned.get('preguntas_visibles')
        if not disparadora or not opcion:
            return cleaned
        if opcion.pregunta_id != disparadora.pk:
            self.add_error('opcion', 'La opción no pertenece a la pregunta seleccionada.')
            return cleaned
        if ReglaVisibilidadPregunta.objects.filter(
            pregunta_disparadora=disparadora,
            opcion=opcion,
        ).exists():
            self.add_error('opcion', 'Ya existe una regla para esta opción.')
        if visibles:
            for pregunta in visibles:
                if pregunta.pk == disparadora.pk:
                    self.add_error(
                        'preguntas_visibles',
                        'No puede incluir la pregunta disparadora.',
                    )
                    break
                if pregunta.orden <= disparadora.orden:
                    self.add_error(
                        'preguntas_visibles',
                        f'«{pregunta.titulo}» debe estar después de la pregunta disparadora.',
                    )
                    break
        return cleaned


def validar_filas_matriz_formset(formset, tipo_pregunta: str) -> None:
    if tipo_pregunta != Pregunta.TIPO_MATRIZ_SELECCION:
        return
    filas_validas = 0
    for form in formset.forms:
        if not hasattr(form, 'cleaned_data'):
            continue
        if form.cleaned_data.get('DELETE'):
            continue
        texto = (form.cleaned_data.get('texto') or '').strip()
        if texto:
            filas_validas += 1
    if filas_validas < 1:
        raise forms.ValidationError(
            'Debe definir al menos 1 fila (ítem a calificar) con texto.'
        )


class ConfiguracionLoginEgresadoForm(forms.Form):
    situaciones_alumno_permitidas = forms.MultipleChoiceField(
        label='Situaciones de alumno permitidas (Id_Sit_Alum)',
        required=True,
        choices=[],
        widget=forms.CheckboxSelectMultiple(attrs={'class': 'encuesta-reglas-checklist'}),
        help_text='Solo egresados con estas situaciones en SQL Server podrán ingresar si no están registrados localmente.',
    )
    situaciones_manuales = forms.CharField(
        label='Situaciones manuales (si SQL Server no está disponible)',
        required=False,
        widget=forms.TextInput(
            attrs={
                'class': _FORM_INPUT,
                'placeholder': 'Ej: 2, 3, 4, 13, 14',
            }
        ),
        help_text='Separadas por coma. Se usan solo si no hay catálogo desde SQL Server.',
    )
    anio_egreso_desde = forms.IntegerField(
        label='Año de egreso desde (indicadores de cobertura)',
        required=True,
        min_value=1950,
        max_value=2100,
        widget=forms.NumberInput(attrs={'class': _FORM_INPUT}),
        help_text=(
            'En indicadores solo se cuentan alumnos con año de egreso (Anio_Egre) '
            'mayor o igual a este valor.'
        ),
    )

    def __init__(self, *args, situaciones_catalogo=None, **kwargs):
        super().__init__(*args, **kwargs)
        catalogo = situaciones_catalogo or []
        if catalogo:
            self.fields['situaciones_alumno_permitidas'].choices = catalogo
        else:
            del self.fields['situaciones_alumno_permitidas']

    def clean(self):
        cleaned = super().clean()
        if 'situaciones_alumno_permitidas' in self.fields:
            seleccion = cleaned.get('situaciones_alumno_permitidas') or []
            if not seleccion:
                self.add_error(
                    'situaciones_alumno_permitidas',
                    'Seleccione al menos una situación de alumno.',
                )
            else:
                cleaned['situaciones_alumno_permitidas'] = [int(v) for v in seleccion]
            return cleaned

        manual = (cleaned.get('situaciones_manuales') or '').strip()
        if not manual:
            self.add_error(
                'situaciones_manuales',
                'Indique al menos un Id_Sit_Alum.',
            )
            return cleaned
        valores = []
        for parte in manual.split(','):
            texto = parte.strip()
            if not texto:
                continue
            try:
                valores.append(int(texto))
            except ValueError:
                self.add_error('situaciones_manuales', f'Valor no válido: {texto}')
                return cleaned
        if not valores:
            self.add_error('situaciones_manuales', 'Indique al menos un Id_Sit_Alum.')
        else:
            cleaned['situaciones_alumno_permitidas'] = valores
        return cleaned


class PublicacionBolsaLaboralForm(forms.ModelForm):
    class Meta:
        model = PublicacionBolsaLaboral
        fields = ['titulo', 'imagen', 'descripcion', 'enlace_contacto']
        widgets = {
            'titulo': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'imagen': forms.ClearableFileInput(attrs={'class': _FORM_INPUT}),
            'descripcion': forms.Textarea(attrs={'class': _FORM_TEXTAREA, 'rows': 6}),
            'enlace_contacto': forms.URLInput(
                attrs={'class': _FORM_INPUT, 'placeholder': 'https://...'},
            ),
        }


class ReenvioEncuestaCriteriosForm(forms.Form):
    escuela = forms.ChoiceField(
        label='Escuela',
        required=False,
        choices=[],
        widget=forms.Select(attrs={'class': _FORM_SELECT}),
    )
    carreras_pregrado = forms.MultipleChoiceField(
        label='Carreras de pregrado',
        required=False,
        choices=[],
        widget=forms.SelectMultiple(
            attrs={
                'class': f'{_FORM_SELECT} encuesta-multiselect',
                'id': 'id_carreras_pregrado_reenvio',
                'size': 8,
            }
        ),
    )
    tipo_posgrado = forms.ChoiceField(
        label='Tipo de posgrado',
        required=False,
        choices=[('', '—')] + list(TIPO_POSGRADO_CHOICES),
        widget=forms.Select(attrs={'class': _FORM_SELECT}),
    )
    programas_posgrado = forms.MultipleChoiceField(
        label='Programas de posgrado',
        required=False,
        choices=[],
        widget=forms.SelectMultiple(
            attrs={
                'class': f'{_FORM_SELECT} encuesta-multiselect',
                'id': 'id_programas_posgrado_reenvio',
                'size': 8,
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        escuelas = choices_escuelas_formulario()
        self.fields['escuela'].choices = [('', 'Todas')] + escuelas
        self.fields['carreras_pregrado'].choices = choices_carreras_pregrado()
        tipo = self.data.get('tipo_posgrado') or self.initial.get('tipo_posgrado') or ''
        self.fields['programas_posgrado'].choices = choices_programas_por_tipo(tipo)

    def clean(self) -> dict:
        cleaned = super().clean()
        escuela = cleaned.get('escuela') or ''
        carreras = cleaned.get('carreras_pregrado') or []
        tipo_posgrado = cleaned.get('tipo_posgrado') or ''
        programas = cleaned.get('programas_posgrado') or []
        if not escuela and not carreras and not tipo_posgrado and not programas:
            raise forms.ValidationError(
                'Seleccione al menos un criterio para aplicar el reenvío.'
            )
        if tipo_posgrado:
            for programa in programas:
                if not programa_es_valido(tipo_posgrado, programa):
                    self.add_error('programas_posgrado', f'Programa no válido: {programa}')
        return cleaned


class IndicadorInstitucionalForm(forms.ModelForm):
    class Meta:
        model = IndicadorInstitucional
        fields = [
            'codigo',
            'nombre',
            'descripcion',
            'tipo',
            'activo',
            'excluir_no_aplica',
            'opciones_positivas',
        ]
        widgets = {
            'codigo': forms.TextInput(attrs={'class': _FORM_INPUT, 'placeholder': 'ID20'}),
            'nombre': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'descripcion': forms.Textarea(attrs={'class': _FORM_TEXTAREA, 'rows': 3}),
            'tipo': forms.Select(attrs={'class': _FORM_SELECT}),
            'activo': forms.CheckboxInput(),
            'excluir_no_aplica': forms.CheckboxInput(),
            'opciones_positivas': forms.CheckboxSelectMultiple(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['opciones_positivas'].required = False
        self.fields['opciones_positivas'].queryset = OpcionPregunta.objects.none()
        pregunta_ids: list[int] = []
        if self.data and hasattr(self.data, 'items'):
            for key, value in self.data.items():
                if str(key).endswith('-pregunta') and value:
                    try:
                        pregunta_ids.append(int(value))
                    except (TypeError, ValueError):
                        pass
        elif self.instance and self.instance.pk:
            pregunta_ids = list(
                self.instance.fuentes.values_list('pregunta_id', flat=True)
            )
        if pregunta_ids:
            self.fields['opciones_positivas'].queryset = (
                OpcionPregunta.objects.filter(pregunta_id__in=pregunta_ids)
                .select_related('pregunta')
                .order_by('pregunta__orden', 'orden', 'pk')
            )

    def clean(self) -> dict:
        cleaned = super().clean()
        tipo = cleaned.get('tipo')
        if tipo == IndicadorInstitucional.TIPO_PORCENTAJE_ENCUESTA:
            opts = cleaned.get('opciones_positivas')
            # Puede validarse después de guardar fuentes; warning suave aquí.
            if opts is not None and hasattr(opts, 'count') and opts.count() == 0:
                # Permitir guardar borrador sin opciones; el cálculo avisará.
                pass
        return cleaned


class IndicadorFuenteEncuestaForm(forms.ModelForm):
    class Meta:
        model = IndicadorFuenteEncuesta
        fields = ['encuesta', 'pregunta', 'filas_matriz']
        widgets = {
            'encuesta': forms.Select(attrs={'class': _FORM_SELECT}),
            'pregunta': forms.Select(attrs={'class': _FORM_SELECT}),
            'filas_matriz': forms.CheckboxSelectMultiple(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['encuesta'].queryset = Encuesta.objects.all().order_by('-actualizado_en')
        self.fields['pregunta'].queryset = Pregunta.objects.none()
        self.fields['filas_matriz'].queryset = FilaMatrizPregunta.objects.none()
        self.fields['filas_matriz'].required = False

        encuesta_id = None
        pregunta_id = None
        if self.data:
            pref = self.prefix + '-' if self.prefix else ''
            encuesta_id = self.data.get(f'{pref}encuesta')
            pregunta_id = self.data.get(f'{pref}pregunta')
        elif self.instance and self.instance.pk:
            encuesta_id = self.instance.encuesta_id
            pregunta_id = self.instance.pregunta_id

        if encuesta_id:
            self.fields['pregunta'].queryset = Pregunta.objects.filter(
                encuesta_id=encuesta_id
            ).order_by('orden', 'pk')
        if pregunta_id:
            self.fields['filas_matriz'].queryset = FilaMatrizPregunta.objects.filter(
                pregunta_id=pregunta_id
            ).order_by('orden', 'pk')

    def clean(self) -> dict:
        cleaned = super().clean()
        encuesta = cleaned.get('encuesta')
        pregunta = cleaned.get('pregunta')
        if encuesta and pregunta and pregunta.encuesta_id != encuesta.pk:
            self.add_error('pregunta', 'La pregunta no pertenece a la encuesta.')
        return cleaned


IndicadorFuenteFormSet = inlineformset_factory(
    IndicadorInstitucional,
    IndicadorFuenteEncuesta,
    form=IndicadorFuenteEncuestaForm,
    extra=1,
    can_delete=True,
)


class TableroIndicadoresForm(forms.ModelForm):
    class Meta:
        model = TableroIndicadores
        fields = ['nombre', 'descripcion', 'activo']
        widgets = {
            'nombre': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'descripcion': forms.Textarea(attrs={'class': _FORM_TEXTAREA, 'rows': 3}),
            'activo': forms.CheckboxInput(),
        }


class TableroIndicadorItemForm(forms.ModelForm):
    class Meta:
        model = TableroIndicadorItem
        fields = ['indicador', 'orden']
        widgets = {
            'indicador': forms.Select(attrs={'class': _FORM_SELECT}),
            'orden': forms.NumberInput(attrs={'class': _FORM_INPUT, 'min': 1}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['indicador'].queryset = IndicadorInstitucional.objects.filter(
            activo=True
        ).order_by('codigo', 'nombre')


TableroItemFormSet = inlineformset_factory(
    TableroIndicadores,
    TableroIndicadorItem,
    form=TableroIndicadorItemForm,
    extra=1,
    can_delete=True,
)
