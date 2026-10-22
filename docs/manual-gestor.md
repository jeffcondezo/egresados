# Manual de usuario — Portal de gestión (gestores)

**Versión:** 1.0  
**Dirigido a:** Personal gestor y administradores del Sistema de seguimiento de egresados UNHEVAL  
**Última actualización:** julio 2026

---

## Tabla de contenidos

1. [Introducción](#1-introducción)
2. [Requisitos y roles](#2-requisitos-y-roles)
3. [Acceso al sistema](#3-acceso-al-sistema)
4. [Panel principal e inicio](#4-panel-principal-e-inicio)
5. [Consulta de alumnos](#5-consulta-de-alumnos)
6. [Encuestas](#6-encuestas)
   - [Crear una encuesta](#61-crear-una-encuesta)
   - [Agregar y editar preguntas](#62-agregar-y-editar-preguntas)
   - [Lógica condicional](#63-lógica-condicional)
   - [Publicar una encuesta](#64-publicar-una-encuesta)
   - [Despublicar una encuesta](#65-despublicar-una-encuesta)
   - [Edición de respuestas por egresados](#66-edición-de-respuestas-por-egresados)
   - [Reenvío obligatorio](#67-reenvío-obligatorio)
7. [Reportes](#7-reportes)
   - [Por pregunta](#71-por-pregunta)
   - [Completados y pendientes](#72-completados-y-pendientes)
8. [Auditoría de respuestas](#8-auditoría-de-respuestas)
9. [Bolsa laboral](#9-bolsa-laboral)
10. [Usuarios egresados (solo administrador)](#10-usuarios-egresados-solo-administrador)
11. [Usuarios escuela (solo administrador)](#11-usuarios-escuela-solo-administrador)
12. [Configuración (solo administrador)](#12-configuración-solo-administrador)
13. [Escuelas y programas (solo administrador)](#13-escuelas-y-programas-solo-administrador)
14. [Preguntas frecuentes](#14-preguntas-frecuentes)
15. [Soporte](#15-soporte)

---

## 1. Introducción

El **Portal de gestión** del Sistema de seguimiento de egresados UNHEVAL permite al personal autorizado:

- Consultar datos de alumnos y egresados en los registros institucionales (SQL Server).
- Diseñar, publicar y administrar **encuestas** de seguimiento.
- Analizar resultados mediante **reportes** y exportación a Excel.
- Revisar el historial de respuestas en **auditoría**.
- Publicar ofertas en la **bolsa laboral** visible para egresados.
- Gestionar cuentas de egresados y parámetros del sistema (funciones de **administrador**).

Los egresados acceden por un portal separado; este manual describe únicamente el flujo del **gestor**.

> **Documento relacionado:** para el uso del portal de egresados, consulte [manual-egresado.md](manual-egresado.md).

Las capturas de este manual están en `docs/img/gestor/`. Para regenerarlas en un entorno local con el servidor en `http://127.0.0.1:8000/`, ejecute `python docs/capture_gestor_screenshots.py`.

---

## 2. Requisitos y roles

### Requisitos técnicos

- Navegador web actualizado (Chrome, Firefox, Edge o similar).
- Conexión a internet y acceso a la red institucional cuando aplique (consulta SQL Server).
- Credenciales de usuario gestor asignadas por la institución.

### Tipos de usuario

| Rol en pantalla | Permisos |
|-----------------|----------|
| **Gestor activo** | Consulta alumnos, encuestas, reportes, auditoría y bolsa laboral. |
| **Administrador** | Todo lo anterior, más: usuarios egresados, configuración de login, escuelas y programas, y acceso al panel Django `/admin/`. |

Las opciones exclusivas de administrador aparecen en el menú lateral solo si su usuario tiene el flag **es administrador**.

---

## 3. Acceso al sistema

### Inicio de sesión

1. Abra la URL de acceso para gestores: `/acceso/gestores/` (también `/gestores/login/`).
2. Ingrese su **usuario** y **contraseña** institucionales.
3. Haga clic en **Ingresar**.

![Pantalla de inicio de sesión del portal de gestión](img/gestor/01-login.png)

Si las credenciales son incorrectas, verá un mensaje de error en el formulario.

### Enlace para egresados

En la pantalla de login hay un enlace **Ingreso egresados** que redirige al portal de egresados (`/`).

### Cerrar sesión

1. En la esquina superior derecha, haga clic en su nombre de usuario.
2. Seleccione **Cerrar sesión**.

---

## 4. Panel principal e inicio

Tras ingresar verá el **panel de gestión** con menú lateral y área de contenido.

### Menú lateral

| Opción | Descripción |
|--------|-------------|
| **Inicio** | Pantalla de bienvenida con accesos rápidos. |
| **Consulta alumnos** | Búsqueda en SQL Server por DNI o código. |
| **Indicadores** | Cobertura de registro y encuestas obligatorias (pregrado / posgrado). |
| **Encuestas** | Creación y administración de encuestas. |
| **Reportes** | Submenú: Por pregunta, Completados, Pendientes. |
| **Auditoría** | Historial de envíos y ediciones de respuestas. |
| **Bolsa laboral** | Publicaciones de empleo para egresados. |
| **Usuarios egresados** *(admin)* | Cuentas registradas y restablecimiento de contraseñas. |
| **Configuración** *(admin)* | Situaciones académicas permitidas para el login de egresados. |
| **Escuelas y programas** *(admin)* | Sincronización del catálogo académico desde SQL Server. |

### Pantalla de inicio

Muestra tres accesos rápidos:

- **Consulta alumnos** — buscar egresados en registros institucionales.
- **Encuestas** — ir al listado de encuestas.
- **Administración** — enlace al panel Django `/admin/` para tareas avanzadas.

![Panel principal del gestor (Inicio)](img/gestor/02-panel-inicio.png)

---

## 5. Consulta de alumnos

**Ruta:** menú **Consulta alumnos** → `/gestores/alumnos/`

Esta sección consulta datos en **SQL Server** (`dbo.Persona` y `dbo.alumnos_unheval`). **No** muestra respuestas de encuestas.

### Cómo buscar

1. Ingrese **DNI** y/o **código** de alumno (al menos uno).
2. Haga clic en **Buscar**.
3. Use **Limpiar** para vaciar los filtros.

La tabla permanece vacía hasta que realice una búsqueda.

![Consulta de alumnos con filtros y resultados](img/gestor/03-consulta-alumnos.png)

### Información mostrada

Para cada alumno encontrado se muestra, entre otros:

- DNI, código, apellidos y nombres.
- Escuela o programa.
- Situación académica (`Id_Sit_Alum`).
- Si puede ingresar al sistema según la configuración vigente.

### Situaciones que permiten ingreso

En la parte superior se listan las situaciones académicas configuradas como válidas para que un egresado active su cuenta (ver [sección 11](#11-configuración-solo-administrador)).

### Si SQL Server no está disponible

Aparecerá el mensaje *«No se pudo consultar SQL Server en este momento»*. Intente más tarde o contacte al área de sistemas.

---

## 6. Encuestas

**Ruta:** menú **Encuestas** → `/gestores/encuestas/`

![Listado de encuestas del gestor](img/gestor/04-encuestas-lista.png)

### Estados de una encuesta

| Estado | Significado |
|--------|-------------|
| **Borrador** | En edición; no visible para egresados. Puede modificar título, preguntas y reglas. |
| **Publicada** | Visible para egresados según audiencia y alcance. **No puede editar la estructura** (preguntas); solo configuraciones limitadas (edición por egresado, reenvíos). |

### Nivel y audiencia

Al crear o editar una encuesta define:

- **Nivel:** Pregrado o Posgrado.
- **Audiencia (pregrado):** carreras específicas o grupos rápidos (ICACIT, CONEAU, Todas).
- **Audiencia (posgrado):** tipo (maestría, doctorado, segundas especialidades) y programas.

Solo los egresados cuyo perfil coincida con la audiencia verán la encuesta en su portal.

---

### 6.1. Crear una encuesta

1. En el listado de encuestas, haga clic en **Nueva encuesta**.
2. Complete **título** y **descripción** (opcional).
3. Seleccione **nivel** y **audiencia** (carreras o programas).
4. Haga clic en **Crear y continuar**.

Será redirigido al editor de la encuesta en estado **Borrador**.

---

### 6.2. Agregar y editar preguntas

En el editor de encuesta (`Editar encuesta`):

1. Revise o actualice los **datos generales** y pulse **Guardar datos**.
2. En la sección **Preguntas**, haga clic en **Agregar pregunta**.
3. Configure título, tipo, obligatoriedad, opciones (según el tipo) y alcance por escuela si aplica.
4. Guarde la pregunta.

**Tipos de pregunta disponibles:**

| Tipo | Uso |
|------|-----|
| Selección única | Lista desplegable con una opción. |
| Selección múltiple | Varias casillas. |
| Selección múltiple (cursos) | Cursos del historial académico del egresado en SQL Server, filtrados por código, Id_Gen, Cod_Fac y Cod_EAP de la trayectoria del mismo nivel que la encuesta (pregrado o posgrado). |
| Texto corto / largo | Respuesta abierta. |
| Entero / decimal | Valores numéricos. |
| Matriz de selección | Tabla filas × columnas con una opción por fila. |

Desde el listado de preguntas puede **Editar** o **Eliminar** cada una (solo en borrador).

Use **Vista previa** para ver cómo se mostrará la encuesta antes de publicar.

![Editor de encuesta con datos generales y listado de preguntas](img/gestor/06-encuesta-editar.png)

---

### 6.3. Lógica condicional

En el editor, el botón **Lógica condicional** abre las **reglas de visibilidad**: permite mostrar preguntas adicionales según respuestas anteriores.

Ejemplo: si en «¿Trabaja actualmente?» responde «Sí», se muestran las preguntas sobre empleo.

---

### 6.4. Publicar una encuesta

1. Asegúrese de tener **al menos una pregunta**.
2. En el editor, haga clic en **Publicar encuesta**.
3. Defina el **alcance de publicación**:
   - **Todos los egresados** de la audiencia configurada, o
   - **Solo una escuela** (restricción adicional por escuela del perfil del egresado).
4. Opcionalmente marque **Permitir que los egresados editen sus respuestas**.
5. Confirme con **Confirmar y publicar**.

![Pantalla de publicación con alcance y opción de edición](img/gestor/07-encuesta-publicar.png)

> **Importante:** mientras esté publicada **no podrá modificar** el título, las preguntas ni la estructura. Si necesita corregirla, use **Despublicar** (vuelve a borrador) y vuelva a publicarla cuando esté lista.

---

### 6.5. Despublicar una encuesta

1. Abra el **detalle** de una encuesta publicada.
2. Haga clic en **Despublicar** y confirme.

La encuesta vuelve a estado **Borrador**: deja de mostrarse a egresados que aún no la hayan respondido, y puede editar preguntas y estructura de nuevo. Las respuestas ya enviadas se conservan.

---

### 6.6. Edición de respuestas por egresados

Para encuestas **publicadas**, en la vista de detalle de la encuesta hay una sección **Edición de respuestas por egresados**:

- Marque o desmarque *«Permitir que los egresados editen sus respuestas mientras la encuesta esté publicada»*.
- Haga clic en **Guardar configuración**.

También puede definir esta opción al publicar. Si está deshabilitada, el egresado solo podrá ver sus respuestas en modo lectura.

Cada edición queda registrada en **Auditoría**.

![Detalle de encuesta publicada con vista previa de preguntas](img/gestor/05-encuesta-detalle.png)

---

### 6.7. Reenvío obligatorio

Permite solicitar que egresados que **ya completaron** una encuesta la vuelvan a responder (por ejemplo, para actualizar situación laboral).

**Ruta:** detalle de encuesta publicada → **Reenvío obligatorio**

#### Por criterios

1. Filtre por escuela, carreras de pregrado o programas de posgrado.
2. Use **Vista previa** para ver cuántos egresados coinciden.
3. Haga clic en **Aplicar criterios**.

#### Selección manual

Desde **Reportes → Completados** (o el enlace *Selección manual en completados*), marque egresados y aplique reenvío.

#### Obligaciones activas

En la misma pantalla se listan los reenvíos pendientes. Puede **Cancelar** una obligación si ya no aplica.

**Efecto para el egresado:** la encuesta pasa a estado **Reenvío pendiente**; debe volver a responder para estar al día con constancia y bolsa laboral.

![Pantalla de reenvío obligatorio por criterios](img/gestor/17-reenvio.png)

---

## 7. Reportes

**Ruta:** menú **Reportes** → `/gestores/reportes/`

El submenú lateral ofrece tres tipos. Primero elija la encuesta y luego **Abrir reporte**.

### 7.1. Por pregunta

Muestra estadísticas agregadas por cada pregunta: tablas y gráficos según el tipo de respuesta.

**Filtros disponibles:**

- Escuela
- Rango de fechas (desde / hasta)
- Filtro por pregunta y opción específica

**Exportar:** botón **Descargar Excel** genera un archivo con:

- Hoja de resumen por pregunta.
- Hoja **Respuestas** con una fila por egresado (DNI, nombres, escuela y columna por pregunta).

> Para ver las respuestas de **un alumno concreto** en Excel, filtre por la columna DNI en la hoja «Respuestas».

También puede abrir el reporte desde el detalle de una encuesta (**Reporte**).

![Reporte por pregunta con gráficos y filtros](img/gestor/08-reporte-pregunta.png)

---

### 7.2. Completados y pendientes

| Reporte | Contenido |
|---------|-----------|
| **Completados** | Egresados que ya respondieron: DNI, nombre, escuela, fecha de completado. Resumen de avance (%). |
| **Pendientes** | Egresados elegibles que aún no respondieron. |

Ambos permiten filtrar por escuela y fechas, y exportar a **Excel**.

Desde **Completados** puede solicitar **reenvío obligatorio** a egresados seleccionados (encuestas publicadas).

![Reporte de alumnos que completaron la encuesta](img/gestor/09-reporte-completados.png)

---

## 8. Auditoría de respuestas

**Ruta:** menú **Auditoría** → `/gestores/auditoria/`

Registra cada **envío inicial**, **edición** y **reenvío obligatorio** de respuestas, con instantáneas legibles del contenido.

### Filtros

| Campo | Uso |
|-------|-----|
| Encuesta | Limitar a una encuesta |
| DNI egresado | Ver actividad de un egresado |
| Tipo de evento | Envío inicial o Edición |
| Desde / Hasta | Rango de fechas |

### Tabla «Encuestas registradas por [DNI]»

Al filtrar por DNI aparece un resumen de encuestas completadas por ese egresado, con botón **Ver detalle** que abre el último evento de auditoría.

### Tabla «Eventos del sistema»

Lista cronológica de eventos. En cada fila, **Ver detalle** muestra:

- **Envío inicial:** todas las respuestas registradas.
- **Edición:** tabla de cambios (antes / después) y estado final.
- **Reenvío:** estado final tras el reenvío.

![Auditoría filtrada por DNI con encuestas registradas y eventos](img/gestor/10-auditoria.png)

![Detalle de un evento de auditoría con respuestas legibles](img/gestor/11-auditoria-detalle.png)

### Cuándo no aparece «Ver detalle»

El botón requiere un **evento de auditoría** registrado. Respuestas creadas antes de habilitar la auditoría, o cargadas por scripts de demo/importación sin eventos asociados, mostrarán **—** en lugar del botón.

En esos casos use el **Excel del reporte por pregunta** para consultar las respuestas almacenadas.

---

## 9. Bolsa laboral

**Ruta:** menú **Bolsa laboral** → `/gestores/bolsa-laboral/`

Las ofertas publicadas son visibles para egresados **al día en todas sus encuestas** (sin pendientes ni reenvíos).

### Crear una publicación

1. Haga clic en **Nueva publicación**.
2. Complete título, imagen, descripción y enlace de contacto/postulación.
3. Guarde. La publicación queda en estado **Borrador**.

### Publicar, editar o eliminar

| Acción | Cuándo |
|--------|--------|
| **Publicar** | Desde el listado (borrador) o desde el formulario de edición. |
| **Editar** | Modificar contenido en cualquier momento. |
| **Eliminar** | Elimina la publicación (pide confirmación). |

Los egresados ven las ofertas en tarjetas con imagen y pueden abrir el enlace de postulación en una nueva pestaña.

![Listado de publicaciones de bolsa laboral](img/gestor/12-bolsa-lista.png)

![Formulario para crear una nueva oferta laboral](img/gestor/13-bolsa-form.png)

---

## 10. Usuarios egresados (solo administrador)

**Ruta:** menú **Usuarios egresados** → `/gestores/usuarios-egresados/`

Lista las cuentas de egresados registradas en el sistema local (MySQL), con paginación de 20 por página.

### Crear usuario sin SQL Server

1. Haga clic en **Nuevo egresado**.
2. Complete DNI, apellido paterno y los datos académicos que necesite (escuela, facultad, nivel, etc.).
3. Opcionalmente defina una **contraseña inicial**. Si la deja vacía, el egresado activará la cuenta con su apellido paterno en el primer ingreso.
4. Guarde. La cuenta queda disponible de inmediato en el portal de egresados (no requiere integración con SQL Server).

### Búsqueda

Filtre opcionalmente por:

- **DNI** (ej. `90000001`)
- **Código** de alumno
- **Apellido paterno**

### Estados de cuenta

| Estado | Significado |
|--------|-------------|
| **Activo** | El egresado configuró su contraseña. |
| **Pendiente activación** | Registrado pero aún no activó su cuenta. |

### Restablecer contraseña

1. En la fila del egresado, haga clic en **Contraseña** (o desde la edición: **Restablecer contraseña**).
2. Ingrese la nueva contraseña dos veces (mínimo 8 caracteres).
3. Guarde.

El egresado podrá ingresar con esa contraseña en su próximo acceso. Comuníquesela por un canal seguro.

### Editar datos del egresado

1. En el listado, haga clic en **Editar**.
2. Corrija identidad, contacto, datos académicos y **trayectorias** (pregrado/posgrado, escuela o programa).
3. Puede agregar o eliminar trayectorias si el origen (SQL) vino incompleto o incorrecto.
4. Guarde los cambios.

### Completar Id_Gen / códigos SQL

1. En **Usuarios egresados**, haga clic en **Completar Id_Gen / códigos SQL**.
2. Verá los egresados con trayectorias incompletas (falta `Id_Gen`, `Cod_Fac` o `Cod_EAP`) o sin trayectorias.
3. Puede sincronizar **todos los pendientes** o solo los **seleccionados**.
4. El sistema vuelve a consultar SQL Server por DNI, actualiza las trayectorias con las claves SQL y, si ya existe una trayectoria completa para la misma escuela/programa, elimina el duplicado incompleto.

Esto es necesario para que las preguntas de **cursos del alumno** filtren correctamente por facultad/programa.

> Los egresados **no** pueden restablecer su contraseña solos; deben solicitarlo a un administrador.

![Listado de usuarios egresados con opción de restablecer contraseña](img/gestor/14-usuarios-egresados.png)

---

## 11. Usuarios escuela (solo administrador)

**Ruta:** menú **Usuarios escuela** → `/gestores/usuarios-escuela/`

Son cuentas del portal de gestión (usuario y contraseña), similares a un gestor, pero con alcance limitado:

- Solo pueden **ver encuestas y reportes** de las escuelas/programas que el administrador les asigne.
- **No pueden crear, publicar ni despublicar** encuestas.
- No tienen acceso a consulta de alumnos, bolsa laboral, auditoría ni configuración.

### Crear o editar

1. **Nuevo usuario escuela** (o **Editar** en un existente).
2. Defina usuario, nombre, correo y contraseña.
3. Seleccione uno o más **programas / escuelas** del catálogo.
4. Guarde.

El usuario inicia sesión en `/acceso/gestores/` como cualquier gestor.

---

## 12. Configuración (solo administrador)

**Ruta:** menú **Configuración** → `/gestores/configuracion/login-egresado/`

Define qué valores de **situación académica** (`Id_Sit_Alum` en SQL Server) permiten que un egresado active su cuenta al ingresar su DNI por primera vez.

### Procedimiento

1. Revise el catálogo de situaciones cargado desde SQL Server (si está disponible).
2. Marque las situaciones permitidas (por ejemplo: egresado, titulado).
3. Si SQL Server no responde, puede agregar códigos manualmente en el campo de situaciones manuales.
4. Defina el **año de egreso desde** usado en **Indicadores** (solo cuenta alumnos con `Anio_Egre` ≥ ese año).
5. Haga clic en **Guardar configuración**.

Esta configuración afecta el login de egresados, la columna «puede ingresar» en **Consulta alumnos** y el universo de **Indicadores**.

![Configuración de situaciones académicas permitidas para login](img/gestor/15-config-login.png)

---

## 13. Escuelas y programas (solo administrador)

**Ruta:** menú **Escuelas y programas** → `/gestores/configuracion/escuelas/`

Sincroniza el catálogo de programas académicos desde `dbo.Escuela` (SQL Server) hacia la base local MySQL.

### Cuándo sincronizar

- Primera puesta en marcha del sistema.
- Cuando se crean o modifican programas en el sistema académico institucional.
- Si los selectores de carreras/programas en encuestas no muestran opciones actualizadas.

### Procedimiento

1. Revise los conteos actuales (pregrado, maestría, doctorado, segundas especialidades).
2. Haga clic en **Sincronizar desde SQL Server**.
3. Verifique la tabla de catálogo en MySQL al finalizar.

Los formularios del sistema (audiencia de encuestas, reenvíos, etc.) usan solo programas **activos**.

![Sincronización y catálogo de escuelas y programas](img/gestor/16-escuelas-sync.png)

---

## 14. Preguntas frecuentes

### No puedo editar una encuesta publicada

Es el comportamiento esperado. Solo puede cambiar la opción de edición por egresados y gestionar reenvíos. Para cambios estructurales debe crear una nueva encuesta.

### Un egresado no ve una encuesta

Verifique:

1. Que la encuesta esté **publicada**.
2. Que el **nivel** y la **audiencia** coincidan con el perfil del egresado (escuela, carrera, programa de posgrado).
3. Que el **alcance** al publicar no restrinja a otra escuela.

### ¿Cómo veo las respuestas de un egresado específico?

1. **Auditoría** → filtre por DNI → **Ver detalle** (si hay eventos registrados).
2. **Reportes → Por pregunta → Descargar Excel** → busque el DNI en la hoja «Respuestas».

### El botón «Ver detalle» en auditoría muestra «—»

La respuesta existe pero no tiene evento de auditoría (datos antiguos o de carga masiva). Use el Excel del reporte o solicite al egresado que edite/reenvíe la encuesta para generar un nuevo evento.

### Un egresado olvidó su contraseña

Un **administrador** debe ir a **Usuarios egresados**, buscar por DNI y usar **Restablecer contraseña**.

### La consulta de alumnos no devuelve resultados

- Confirme DNI o código correctos.
- Verifique conectividad con SQL Server.
- El alumno podría no existir en las tablas institucionales consultadas.

### ¿Quién puede publicar en bolsa laboral?

Cualquier gestor autenticado. Solo los egresados al día en encuestas verán las ofertas.

### Diferencia entre Consulta alumnos y Usuarios egresados

| Sección | Fuente | Qué muestra |
|---------|--------|-------------|
| Consulta alumnos | SQL Server | Datos académicos institucionales |
| Usuarios egresados | Sistema local | Cuentas que ya ingresaron o activaron en el portal |

Un alumno puede existir en SQL Server sin tener cuenta local, y viceversa.

---

## 15. Soporte

Para incidencias técnicas, acceso a SQL Server o creación de usuarios gestor, contacte al área de sistemas o la oficina responsable del seguimiento de egresados.

**Oficina de seguimiento de egresados — UNHEVAL**

*(Complete aquí los datos de contacto institucionales: correo, teléfono, horario de atención y dirección.)*

---

## Resumen rápido del flujo

```
Login gestor (usuario + contraseña)
    │
    ├─ Consulta alumnos → Buscar en SQL Server por DNI/código
    │
    ├─ Encuestas
    │     ├─ Nueva encuesta → Agregar preguntas → Lógica condicional
    │     ├─ Publicar (alcance + edición egresado)
    │     └─ Reenvío obligatorio (criterios o manual)
    │
    ├─ Reportes
    │     ├─ Por pregunta (gráficos + Excel)
    │     ├─ Completados / Pendientes (+ reenvío manual)
    │     └─ Auditoría → Ver detalle por egresado/evento
    │
    ├─ Bolsa laboral → Crear → Publicar ofertas
    │
    └─ [Admin] Usuarios egresados → Restablecer contraseña
        [Admin] Configuración → Situaciones de login
        [Admin] Escuelas y programas → Sincronizar catálogo
```

---

*Documento generado para el Portal de gestión del Sistema de seguimiento de egresados de la Universidad Nacional Hermilio Valdizán.*
