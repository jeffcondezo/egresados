(function () {
    var metaEl = document.getElementById('reporte-meta-data');
    if (!metaEl) return;

    var meta = null;
    try {
        meta = JSON.parse(metaEl.textContent);
    } catch (e) {
        return;
    }

    var form = document.getElementById('reporte-filtros-form');
    if (!form) return;

    var selectPregunta = document.getElementById('id_pregunta_filtro');
    var controlsWrap = document.getElementById('pregunta-filtro-controls');
    var inputTipo = document.getElementById('id_tipo_filtro');
    var inputOpcion = document.getElementById('id_opcion_filtro');
    var inputContiene = document.getElementById('id_contiene_filtro');
    var inputFila = document.getElementById('id_fila_filtro');
    var inputMatrizOpcion = document.getElementById('id_matriz_opcion_filtro');

    var charts = {};

    function qs(params) {
        var u = new URL(window.location.href);
        Object.keys(params).forEach(function (k) {
            if (params[k] === '' || params[k] === null || typeof params[k] === 'undefined') {
                u.searchParams.delete(k);
            } else {
                u.searchParams.set(k, params[k]);
            }
        });
        return u.searchParams.toString();
    }

    function getPreguntaById(id) {
        id = parseInt(id, 10);
        return (meta.preguntas || []).find(function (p) { return p.id === id; }) || null;
    }

    function clearControls() {
        if (!controlsWrap) return;
        controlsWrap.innerHTML = '';
        inputTipo.value = '';
        inputOpcion.value = '';
        inputContiene.value = '';
        inputFila.value = '';
        inputMatrizOpcion.value = '';
    }

    function makeField(labelText, node) {
        var wrap = document.createElement('div');
        wrap.className = 'egresado-form__field egresado-form__field--wide';
        var label = document.createElement('label');
        label.className = 'egresado-form__label';
        label.textContent = labelText;
        wrap.appendChild(label);
        wrap.appendChild(node);
        return wrap;
    }

    function buildControlsForPregunta(pregunta) {
        clearControls();
        if (!pregunta || !controlsWrap) return;

        if (pregunta.tipo === 'seleccion_unica') {
            inputTipo.value = 'unica';
            var sel = document.createElement('select');
            sel.className = 'egresado-form__select';
            sel.innerHTML = '<option value=\"\">— Seleccione una opción —</option>';
            (pregunta.opciones || []).forEach(function (o) {
                var opt = document.createElement('option');
                opt.value = String(o.id);
                opt.textContent = o.texto;
                sel.appendChild(opt);
            });
            sel.value = inputOpcion.value || '';
            sel.addEventListener('change', function () {
                inputOpcion.value = sel.value;
            });
            controlsWrap.appendChild(makeField('Opción', sel));
        } else if (pregunta.tipo === 'seleccion_multiple') {
            inputTipo.value = 'multiple';
            var selm = document.createElement('select');
            selm.className = 'egresado-form__select';
            selm.innerHTML = '<option value=\"\">— Seleccione una opción —</option>';
            (pregunta.opciones || []).forEach(function (o) {
                var optm = document.createElement('option');
                optm.value = String(o.id);
                optm.textContent = o.texto;
                selm.appendChild(optm);
            });
            selm.addEventListener('change', function () { inputOpcion.value = selm.value; });
            controlsWrap.appendChild(makeField('Opción incluida', selm));
        } else if (pregunta.tipo === 'texto_largo' || pregunta.tipo === 'texto_corto') {
            inputTipo.value = 'texto';
            var inp = document.createElement('input');
            inp.className = 'egresado-form__input';
            inp.type = 'text';
            inp.placeholder = 'Texto que contenga…';
            inp.addEventListener('input', function () { inputContiene.value = inp.value; });
            controlsWrap.appendChild(makeField('Contiene', inp));
        } else if (pregunta.tipo === 'matriz_seleccion') {
            inputTipo.value = 'matriz';
            var filaSel = document.createElement('select');
            filaSel.className = 'egresado-form__select';
            filaSel.innerHTML = '<option value=\"\">— Seleccione una fila —</option>';
            (pregunta.filas || []).forEach(function (f) {
                var optf = document.createElement('option');
                optf.value = String(f.id);
                optf.textContent = f.texto;
                filaSel.appendChild(optf);
            });
            filaSel.addEventListener('change', function () { inputFila.value = filaSel.value; });

            var colSel = document.createElement('select');
            colSel.className = 'egresado-form__select';
            colSel.innerHTML = '<option value=\"\">— Seleccione una columna —</option>';
            (pregunta.opciones || []).forEach(function (o) {
                var optc = document.createElement('option');
                optc.value = String(o.id);
                optc.textContent = o.texto;
                colSel.appendChild(optc);
            });
            colSel.addEventListener('change', function () { inputMatrizOpcion.value = colSel.value; });

            controlsWrap.appendChild(makeField('Fila', filaSel));
            controlsWrap.appendChild(makeField('Columna', colSel));
        } else {
            // numéricos sin filtro específico por ahora
            clearControls();
        }
    }

    function fetchDataAndRender() {
        var dataUrl = form.getAttribute('action') || (window.location.pathname + 'data/');
        // si estamos en /reporte/, el endpoint es /reporte/data/
        if (!dataUrl.endsWith('/data/')) {
            dataUrl = window.location.pathname.replace(/\/$/, '') + '/data/';
        }
        var query = new URLSearchParams(new FormData(form));
        fetch(dataUrl + '?' + query.toString(), { headers: { 'Accept': 'application/json' } })
            .then(function (r) { return r.json(); })
            .then(function (payload) {
                renderAll(payload.items || []);
            })
            .catch(function () { /* no-op */ });
    }

    function renderAll(items) {
        items.forEach(function (it) {
            var wrap = document.querySelector('[data-reporte-pregunta-id=\"' + it.pregunta_id + '\"]');
            if (!wrap) return;
            if (it.tipo === 'seleccion_unica' || it.tipo === 'seleccion_multiple') {
                renderBarChart(wrap, it);
            }
            if (it.tipo === 'matriz_seleccion') {
                renderHeatmap(wrap, it);
            }
        });
    }

    function renderBarChart(wrap, it) {
        var canvas = wrap.querySelector('canvas[data-reporte-chart=\"bar\"]');
        if (!canvas || !window.Chart) return;
        var labels = (it.opciones || []).map(function (o) { return o.texto; });
        var data = (it.opciones || []).map(function (o) { return o.count; });
        var ctx = canvas.getContext('2d');
        if (charts[it.pregunta_id]) {
            charts[it.pregunta_id].destroy();
        }
        charts[it.pregunta_id] = new window.Chart(ctx, {
            type: 'bar',
            data: {
                labels: labels,
                datasets: [{ label: 'Respuestas', data: data }]
            },
            options: {
                responsive: true,
                plugins: { legend: { display: false } },
                scales: { y: { beginAtZero: true, ticks: { precision: 0 } } }
            }
        });
    }

    function renderHeatmap(wrap, it) {
        var hm = wrap.querySelector('[data-reporte-heatmap]');
        if (!hm) return;
        var filas = it.matriz_filas || [];
        var max = 0;
        filas.forEach(function (f) {
            (f.columnas || []).forEach(function (c) { max = Math.max(max, c.count || 0); });
        });
        var html = '<div class=\"egresado-table-wrap\"><table class=\"egresado-table reporte-heatmap-table\"><thead><tr><th>Fila</th><th>Columna</th><th>Respuestas</th></tr></thead><tbody>';
        filas.forEach(function (f) {
            (f.columnas || []).forEach(function (c) {
                var ratio = max ? (c.count / max) : 0;
                var shade = Math.round(255 - (ratio * 120));
                html += '<tr>';
                html += '<td>' + escapeHtml(f.fila_texto) + '</td>';
                html += '<td>' + escapeHtml(c.texto) + '</td>';
                html += '<td><span class=\"reporte-heatmap-cell\" style=\"background: rgb(' + shade + ', ' + (shade + 30) + ', 255)\">' + (c.count || 0) + '</span></td>';
                html += '</tr>';
            });
        });
        html += '</tbody></table></div>';
        hm.innerHTML = html;
    }

    function escapeHtml(s) {
        return String(s || '').replace(/[&<>\"]+/g, function (c) {
            return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '\"': '&quot;' })[c] || c;
        });
    }

    if (selectPregunta) {
        selectPregunta.addEventListener('change', function () {
            var p = selectPregunta.value ? getPreguntaById(selectPregunta.value) : null;
            buildControlsForPregunta(p);
        });
        // init
        if (selectPregunta.value) {
            buildControlsForPregunta(getPreguntaById(selectPregunta.value));
        } else {
            clearControls();
        }
    }

    // Intercept submit to avoid full reload
    form.addEventListener('submit', function (e) {
        e.preventDefault();
        // update URL (so Excel link works with same query)
        var newUrl = window.location.pathname + '?' + new URLSearchParams(new FormData(form)).toString();
        window.history.replaceState({}, '', newUrl);
        fetchDataAndRender();
    });

    // initial charts render from SSR data using DOM tables
    fetchDataAndRender();
})();

