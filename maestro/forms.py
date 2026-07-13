from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.forms import inlineformset_factory

from .escuelas_catalogo import choices_carreras_pregrado, choices_escuelas_formulario, escuela_es_valida, resolver_nombre_escuela
from .models import (
    ConfiguracionLoginEgresado,
    Egresado,
    Encuesta,
    FilaMatrizPregunta,
    ObligacionReenvioEncuesta,
    OpcionPregunta,
    Pregunta,
    PublicacionBolsaLaboral,
    ReglaOcultacionPregunta,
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
    class Meta:
        model = Egresado
        fields = [
            'apellido_paterno',
            'apellido_materno',
            'nombres',
            'fecha_nacimiento',
            'correo',
            'celular',
            'sexo',
            'codigo',
            'anio_ingreso',
            'anio_egreso',
            'facultad',
            'escuela',
            'departamento_nacimiento',
            'provincia_nacimiento',
            'distrito_nacimiento',
            'direccion',
        ]
        widgets = {
            'apellido_paterno': forms.TextInput(),
            'apellido_materno': forms.TextInput(),
            'nombres': forms.TextInput(),
            'fecha_nacimiento': forms.DateInput(attrs={'type': 'date'}),
            'correo': forms.EmailInput(),
            'celular': forms.TextInput(),
            'sexo': forms.Select(),
            'codigo': forms.TextInput(),
            'anio_ingreso': forms.NumberInput(),
            'anio_egreso': forms.NumberInput(),
            'facultad': forms.TextInput(),
            'escuela': forms.TextInput(),
            'departamento_nacimiento': forms.TextInput(),
            'provincia_nacimiento': forms.TextInput(),
            'distrito_nacimiento': forms.TextInput(),
            'direccion': forms.Textarea(attrs={'rows': 3}),
        }
        labels = {
            'anio_ingreso': 'Año de ingreso',
            'anio_egreso': 'Año de egreso',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name, field in self.fields.items():
            if isinstance(field.widget, forms.Select):
                css_class = 'egresado-form__select'
            elif isinstance(field.widget, forms.Textarea):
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
        fields = ['titulo', 'descripcion', 'nivel', 'permite_edicion_egresado']
        widgets = {
            'titulo': forms.TextInput(attrs={'class': _FORM_INPUT}),
            'descripcion': forms.Textarea(attrs={'class': _FORM_TEXTAREA, 'rows': 4}),
            'nivel': forms.RadioSelect(attrs={'class': 'encuesta-nivel-radio'}),
            'permite_edicion_egresado': forms.CheckboxInput(attrs={'class': 'encuesta-checkbox'}),
        }
        labels = {
            'nivel': '¿Para quién es la encuesta?',
            'permite_edicion_egresado': 'Permitir que el egresado edite sus respuestas',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['carreras_pregrado'].choices = choices_carreras_pregrado()

        tipo = None
        if self.is_bound:
            tipo = self.data.get('tipo_posgrado')
        elif self.instance.pk:
            tipo = self.instance.tipo_posgrado
        if tipo:
            self.fields['programas_posgrado'].choices = choices_programas_por_tipo(tipo)
        else:
            self.fields['programas_posgrado'].choices = choices_programas_por_tipo(
                Encuesta.TIPO_POSGRADO_MAESTRIA
            )

        if self.instance.pk:
            self.fields['carreras_pregrado'].initial = self.instance.carreras_pregrado or []
            self.fields['tipo_posgrado'].initial = self.instance.tipo_posgrado or ''
            self.fields['programas_posgrado'].initial = self.instance.programas_posgrado or []

    def clean(self):
        cleaned = super().clean()
        nivel = cleaned.get('nivel')

        if nivel == Encuesta.NIVEL_PREGRADO:
            carreras_raw = cleaned.get('carreras_pregrado') or []
            carreras = []
            for valor in carreras_raw:
                nombre = resolver_nombre_escuela(valor) or valor
                if not escuela_es_valida(nombre):
                    self.add_error('carreras_pregrado', f'Carrera no válida: {valor}')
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
            'titulo': forms.TextInput(attrs={'class': _FORM_INPUT}),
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
            'texto': forms.TextInput(
                attrs={
                    'class': f'{_FORM_INPUT} encuesta-opcion-texto',
                    'placeholder': 'Texto de la opción',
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
            'texto': forms.TextInput(
                attrs={
                    'class': f'{_FORM_INPUT} encuesta-fila-texto',
                    'placeholder': 'Descripción del ítem a calificar',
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


class ReglaOcultacionForm(forms.Form):
    pregunta_disparadora = forms.ModelChoiceField(
        label='Pregunta disparadora',
        queryset=Pregunta.objects.none(),
        widget=forms.Select(attrs={'class': _FORM_SELECT, 'id': 'id_pregunta_disparadora'}),
    )
    opcion = forms.ModelChoiceField(
        label='Opción que activa la ocultación',
        queryset=OpcionPregunta.objects.none(),
        widget=forms.Select(attrs={'class': _FORM_SELECT, 'id': 'id_opcion_disparadora'}),
    )
    preguntas_ocultas = forms.ModelMultipleChoiceField(
        label='Preguntas a ocultar',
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
        self.fields['preguntas_ocultas'].queryset = Pregunta.objects.filter(
            encuesta=encuesta,
        ).order_by('orden', 'pk')

    def clean(self):
        cleaned = super().clean()
        disparadora = cleaned.get('pregunta_disparadora')
        opcion = cleaned.get('opcion')
        ocultas = cleaned.get('preguntas_ocultas')
        if not disparadora or not opcion:
            return cleaned
        if opcion.pregunta_id != disparadora.pk:
            self.add_error('opcion', 'La opción no pertenece a la pregunta seleccionada.')
            return cleaned
        if ReglaOcultacionPregunta.objects.filter(
            pregunta_disparadora=disparadora,
            opcion=opcion,
        ).exists():
            self.add_error('opcion', 'Ya existe una regla para esta opción.')
        if ocultas:
            for pregunta in ocultas:
                if pregunta.pk == disparadora.pk:
                    self.add_error(
                        'preguntas_ocultas',
                        'No puede ocultar la pregunta disparadora.',
                    )
                    break
                if pregunta.orden <= disparadora.orden:
                    self.add_error(
                        'preguntas_ocultas',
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
