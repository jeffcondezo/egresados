(function () {
    var catalogoEl = document.getElementById('catalogo-encuestas-indicador');
    var form = document.getElementById('form-indicador-institucional');
    if (!catalogoEl || !form) return;

    var catalogo = [];
    try {
        catalogo = JSON.parse(catalogoEl.textContent || '[]');
    } catch (e) {
        catalogo = [];
    }

    var tipoSelect = form.querySelector('#id_tipo');
    var bloqueFuentes = document.getElementById('bloque-fuentes-encuesta');
    var bloqueOpts = document.getElementById('bloque-opciones-positivas');
    var campoNa = document.getElementById('campo-excluir-na');
    var optsBox = document.getElementById('opciones-positivas-box');

    function encuestaById(id) {
        id = String(id);
        for (var i = 0; i < catalogo.length; i++) {
            if (String(catalogo[i].id) === id) return catalogo[i];
        }
        return null;
    }

    function fillPreguntas(select, encuestaId, selected) {
        select.innerHTML = '';
        var opt0 = document.createElement('option');
        opt0.value = '';
        opt0.textContent = '— Seleccione —';
        select.appendChild(opt0);
        var enc = encuestaById(encuestaId);
        if (!enc) return;
        (enc.preguntas || []).forEach(function (p) {
            var opt = document.createElement('option');
            opt.value = p.id;
            opt.textContent = '#' + (p.orden || '') + ' ' + p.titulo;
            if (String(selected) === String(p.id)) opt.selected = true;
            select.appendChild(opt);
        });
    }

    function fillFilas(container, preguntaId, encuestaId) {
        var name =
            container.getAttribute('data-name') ||
            (container.querySelector('input[type=checkbox]') &&
                container.querySelector('input[type=checkbox]').name) ||
            'filas_matriz';
        var labelTitle = container.querySelector('.egresado-form__label');
        container.innerHTML = '';
        if (labelTitle) container.appendChild(labelTitle);
        else {
            var lbl = document.createElement('label');
            lbl.className = 'egresado-form__label';
            lbl.textContent = 'Filas de matriz (opcional)';
            container.appendChild(lbl);
        }
        var enc = encuestaById(encuestaId);
        if (!enc) {
            container.style.display = 'none';
            return;
        }
        var pregunta = null;
        (enc.preguntas || []).forEach(function (p) {
            if (String(p.id) === String(preguntaId)) pregunta = p;
        });
        if (!pregunta || !pregunta.filas || !pregunta.filas.length) {
            container.style.display = 'none';
            return;
        }
        container.style.display = '';
        container.setAttribute('data-name', name);
        pregunta.filas.forEach(function (fila) {
            var label = document.createElement('label');
            label.style.display = 'block';
            var cb = document.createElement('input');
            cb.type = 'checkbox';
            cb.name = name;
            cb.value = fila.id;
            label.appendChild(cb);
            label.appendChild(document.createTextNode(' ' + fila.texto));
            container.appendChild(label);
        });
    }

    function refreshOpcionesPositivas() {
        if (!optsBox) return;
        var selectedBefore = {};
        optsBox.querySelectorAll('input[type=checkbox]:checked').forEach(function (cb) {
            selectedBefore[cb.value] = true;
        });
        var preguntaIds = [];
        form.querySelectorAll('[data-fuente-form] select[name$="-pregunta"]').forEach(function (sel) {
            if (sel.value) preguntaIds.push(String(sel.value));
        });
        var opciones = [];
        var vistos = {};
        catalogo.forEach(function (enc) {
            (enc.preguntas || []).forEach(function (p) {
                if (preguntaIds.indexOf(String(p.id)) === -1) return;
                (p.opciones || []).forEach(function (o) {
                    if (vistos[o.id]) return;
                    vistos[o.id] = true;
                    opciones.push({ id: o.id, texto: o.texto, pregunta: p.titulo });
                });
            });
        });
        optsBox.innerHTML = '';
        if (!opciones.length) {
            optsBox.textContent = 'Seleccione preguntas con opciones para marcar las positivas.';
            return;
        }
        var ul = document.createElement('ul');
        ul.style.listStyle = 'none';
        ul.style.padding = '0';
        opciones.forEach(function (o) {
            var li = document.createElement('li');
            var label = document.createElement('label');
            var cb = document.createElement('input');
            cb.type = 'checkbox';
            cb.name = 'opciones_positivas';
            cb.value = o.id;
            if (selectedBefore[String(o.id)]) cb.checked = true;
            label.appendChild(cb);
            label.appendChild(document.createTextNode(' ' + o.texto + ' (' + o.pregunta.slice(0, 60) + ')'));
            li.appendChild(label);
            ul.appendChild(li);
        });
        optsBox.appendChild(ul);
    }

    function wireFuente(row) {
        var selEnc = row.querySelector('select[name$="-encuesta"]');
        var selPreg = row.querySelector('select[name$="-pregunta"]');
        var filasWrap = row.querySelector('.filas-matriz-wrap');
        if (!selEnc || !selPreg) return;
        selEnc.addEventListener('change', function () {
            fillPreguntas(selPreg, selEnc.value, '');
            if (filasWrap) {
                var box = filasWrap.querySelector('ul, div') || filasWrap;
                fillFilas(filasWrap, '', selEnc.value);
            }
            refreshOpcionesPositivas();
        });
        selPreg.addEventListener('change', function () {
            if (filasWrap) fillFilas(filasWrap, selPreg.value, selEnc.value);
            refreshOpcionesPositivas();
        });
        if (selEnc.value) fillPreguntas(selPreg, selEnc.value, selPreg.value);
    }

    function toggleTipo() {
        var esEncuesta = !tipoSelect || tipoSelect.value === 'porcentaje_encuesta';
        if (bloqueFuentes) bloqueFuentes.style.display = esEncuesta ? '' : 'none';
        if (bloqueOpts) bloqueOpts.style.display = esEncuesta ? '' : 'none';
        if (campoNa) campoNa.style.display = esEncuesta ? '' : 'none';
    }

    form.querySelectorAll('[data-fuente-form]').forEach(wireFuente);
    if (tipoSelect) tipoSelect.addEventListener('change', toggleTipo);
    toggleTipo();
    refreshOpcionesPositivas();
})();
