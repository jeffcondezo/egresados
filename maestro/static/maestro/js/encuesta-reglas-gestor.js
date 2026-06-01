(function () {
    var form = document.getElementById('encuesta-reglas-form');
    if (!form) return;

    var selectDisparadora = document.getElementById('id_pregunta_disparadora');
    var selectOpcion = document.getElementById('id_opcion_disparadora');
    var containerOcultas = document.getElementById('preguntas-ocultas-container');
    var opcionesData = {};
    var posterioresData = {};

    var elOpciones = document.getElementById('reglas-opciones-data');
    var elPosteriores = document.getElementById('reglas-posteriores-data');
    if (elOpciones) {
        try { opcionesData = JSON.parse(elOpciones.textContent); } catch (e) { opcionesData = {}; }
    }
    if (elPosteriores) {
        try { posterioresData = JSON.parse(elPosteriores.textContent); } catch (e) { posterioresData = {}; }
    }

    function limpiarSelect(select, placeholder) {
        select.innerHTML = '';
        var opt = document.createElement('option');
        opt.value = '';
        opt.textContent = placeholder;
        select.appendChild(opt);
    }

    function poblarOpciones(preguntaId) {
        if (!selectOpcion) return;
        limpiarSelect(selectOpcion, '— Seleccione una opción —');
        var opciones = opcionesData[preguntaId] || [];
        opciones.forEach(function (o) {
            var opt = document.createElement('option');
            opt.value = String(o.id);
            opt.textContent = o.texto;
            selectOpcion.appendChild(opt);
        });
    }

    function poblarPreguntasOcultas(preguntaId) {
        if (!containerOcultas) return;
        containerOcultas.innerHTML = '';
        var preguntas = posterioresData[preguntaId] || [];
        if (!preguntas.length) {
            containerOcultas.innerHTML = '<p class="egresado-card__text">No hay preguntas posteriores disponibles.</p>';
            return;
        }
        preguntas.forEach(function (p) {
            var label = document.createElement('label');
            label.className = 'encuesta-regla-ocultar-item';
            var input = document.createElement('input');
            input.type = 'checkbox';
            input.name = 'preguntas_ocultas';
            input.value = String(p.id);
            label.appendChild(input);
            label.appendChild(document.createTextNode(' #' + p.orden + ' — ' + p.titulo));
            containerOcultas.appendChild(label);
        });
    }

    function syncForm() {
        var preguntaId = selectDisparadora ? selectDisparadora.value : '';
        if (!preguntaId) {
            if (selectOpcion) limpiarSelect(selectOpcion, '— Seleccione una opción —');
            if (containerOcultas) containerOcultas.innerHTML = '';
            return;
        }
        poblarOpciones(preguntaId);
        poblarPreguntasOcultas(preguntaId);
    }

    if (selectDisparadora) {
        selectDisparadora.addEventListener('change', syncForm);
        syncForm();
    }
})();
