(function () {
    var metaEl = document.getElementById('reporte-meta-data');
    if (!metaEl) return;

    var meta = null;
    try {
        meta = JSON.parse(metaEl.textContent);
    } catch (e) {
        return;
    }

    var form = document.getElementById('form-reporte-filtros') || document.getElementById('reporte-filtros-form');
    if (!form) return;

    var selectPregunta = document.getElementById('id_pregunta_filtro');
    var controlsWrap = document.getElementById('pregunta-filtro-controls');
    var inputTipo = document.getElementById('id_tipo_filtro');
    var inputOpcion = document.getElementById('id_opcion_filtro');
    var inputContiene = document.getElementById('id_contiene_filtro');
    var inputFila = document.getElementById('id_fila_filtro');
    var inputMatrizOpcion = document.getElementById('id_matriz_opcion_filtro');

    var charts = {};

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
            sel.innerHTML = '<option value="">— Todas las opciones —</option>';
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
        } else if (pregunta.tipo === 'seleccion_multiple' || pregunta.tipo === 'seleccion_multiple_cursos') {
            inputTipo.value = 'multiple';
            var selm = document.createElement('select');
            selm.className = 'egresado-form__select';
            selm.innerHTML = '<option value="">— Todas las opciones —</option>';
            (pregunta.opciones || []).forEach(function (o) {
                var optm = document.createElement('option');
                optm.value = String(o.id);
                optm.textContent = o.texto;
                selm.appendChild(optm);
            });
            selm.value = inputOpcion.value || '';
            selm.addEventListener('change', function () { inputOpcion.value = selm.value; });
            controlsWrap.appendChild(makeField('Opción incluida', selm));
        } else if (pregunta.tipo === 'texto_largo' || pregunta.tipo === 'texto_corto') {
            inputTipo.value = 'texto';
            var inp = document.createElement('input');
            inp.className = 'egresado-form__input';
            inp.type = 'text';
            inp.placeholder = 'Texto que contenga…';
            inp.value = inputContiene.value || '';
            inp.addEventListener('input', function () { inputContiene.value = inp.value; });
            controlsWrap.appendChild(makeField('Contiene', inp));
        } else if (pregunta.tipo === 'matriz_seleccion') {
            inputTipo.value = 'matriz';
            var filaSel = document.createElement('select');
            filaSel.className = 'egresado-form__select';
            filaSel.innerHTML = '<option value="">— Seleccione una fila —</option>';
            (pregunta.filas || []).forEach(function (f) {
                var optf = document.createElement('option');
                optf.value = String(f.id);
                optf.textContent = f.texto;
                filaSel.appendChild(optf);
            });
            filaSel.value = inputFila.value || '';
            filaSel.addEventListener('change', function () { inputFila.value = filaSel.value; });

            var colSel = document.createElement('select');
            colSel.className = 'egresado-form__select';
            colSel.innerHTML = '<option value="">— Seleccione una columna —</option>';
            (pregunta.opciones || []).forEach(function (o) {
                var optc = document.createElement('option');
                optc.value = String(o.id);
                optc.textContent = o.texto;
                colSel.appendChild(optc);
            });
            colSel.value = inputMatrizOpcion.value || '';
            colSel.addEventListener('change', function () { inputMatrizOpcion.value = colSel.value; });

            controlsWrap.appendChild(makeField('Fila', filaSel));
            controlsWrap.appendChild(makeField('Columna', colSel));
        } else {
            clearControls();
        }
    }

    function renderBarChart(wrap, preguntaId, labels, data) {
        var canvas = wrap.querySelector('canvas[data-reporte-chart="bar"]');
        if (!canvas || !window.Chart) return;
        var ctx = canvas.getContext('2d');
        if (charts[preguntaId]) {
            charts[preguntaId].destroy();
        }
        // Con muchas categorías: barras horizontales para que se lean los códigos.
        var horizontal = labels.length > 8;
        charts[preguntaId] = new window.Chart(ctx, {
            type: 'bar',
            data: {
                labels: labels,
                datasets: [{ label: 'Respuestas', data: data }]
            },
            options: {
                indexAxis: horizontal ? 'y' : 'x',
                responsive: true,
                maintainAspectRatio: !horizontal,
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        callbacks: {
                            title: function (items) {
                                if (!items || !items.length) return '';
                                return String(items[0].label || '');
                            }
                        }
                    }
                },
                scales: {
                    x: horizontal
                        ? { beginAtZero: true, ticks: { precision: 0 } }
                        : {
                            ticks: {
                                autoSkip: false,
                                maxRotation: 0,
                                minRotation: 0
                            }
                        },
                    y: horizontal
                        ? { ticks: { autoSkip: false } }
                        : { beginAtZero: true, ticks: { precision: 0 } }
                }
            }
        });
    }

    function escapeHtml(s) {
        return String(s || '').replace(/[&<>"]+/g, function (c) {
            return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c] || c;
        });
    }

    function renderHeatmapFromTable(wrap) {
        var hm = wrap.querySelector('[data-reporte-heatmap]');
        var table = wrap.querySelector('table.egresado-table');
        if (!hm || !table) return;
        var rows = table.querySelectorAll('tbody tr');
        var max = 0;
        var data = [];
        rows.forEach(function (tr) {
            var cells = tr.querySelectorAll('td');
            if (cells.length < 3) return;
            var count = parseInt(cells[2].textContent.trim(), 10) || 0;
            max = Math.max(max, count);
            data.push({
                fila: cells[0].textContent.trim(),
                col: cells[1].textContent.trim(),
                count: count
            });
        });
        var html = '<div class="egresado-table-wrap"><table class="egresado-table reporte-heatmap-table"><thead><tr><th>Fila</th><th>Columna</th><th>Respuestas</th></tr></thead><tbody>';
        data.forEach(function (c) {
            var ratio = max ? (c.count / max) : 0;
            var shade = Math.round(255 - (ratio * 120));
            html += '<tr>';
            html += '<td>' + escapeHtml(c.fila) + '</td>';
            html += '<td>' + escapeHtml(c.col) + '</td>';
            html += '<td><span class="reporte-heatmap-cell" style="background: rgb(' + shade + ', ' + (shade + 30) + ', 255)">' + c.count + '</span></td>';
            html += '</tr>';
        });
        html += '</tbody></table></div>';
        hm.innerHTML = html;
    }

    function renderChartsFromDom() {
        document.querySelectorAll('[data-reporte-pregunta-id]').forEach(function (wrap) {
            var preguntaId = wrap.getAttribute('data-reporte-pregunta-id');
            var canvas = wrap.querySelector('canvas[data-reporte-chart="bar"]');
            if (canvas) {
                var labels = [];
                var data = [];
                var table = wrap.querySelector('table[data-reporte-opciones-table]');
                var rows = table
                    ? table.querySelectorAll('tbody tr')
                    : wrap.querySelectorAll('table.egresado-table tbody tr');
                rows.forEach(function (tr, idx) {
                    var codigoCell = tr.querySelector('[data-reporte-codigo]');
                    var countCell = tr.querySelector('[data-reporte-count]');
                    var cells = tr.querySelectorAll('td');
                    if (codigoCell && countCell) {
                        labels.push(codigoCell.textContent.trim());
                        data.push(parseInt(countCell.textContent.trim(), 10) || 0);
                        return;
                    }
                    // Fallback legado (sin columna código)
                    if (cells.length < 2) return;
                    labels.push('O' + (idx + 1));
                    data.push(parseInt(cells[1].textContent.trim(), 10) || 0);
                });
                if (labels.length) {
                    renderBarChart(wrap, preguntaId, labels, data);
                }
            }
            if (wrap.querySelector('[data-reporte-heatmap]')) {
                renderHeatmapFromTable(wrap);
            }
        });
    }

    if (selectPregunta) {
        selectPregunta.addEventListener('change', function () {
            var p = selectPregunta.value ? getPreguntaById(selectPregunta.value) : null;
            buildControlsForPregunta(p);
        });
        if (selectPregunta.value) {
            buildControlsForPregunta(getPreguntaById(selectPregunta.value));
        } else {
            clearControls();
        }
    }

    // Submit normal (GET): recarga la página para que tabla + gráfica usen los mismos filtros.
    // Antes el AJAX solo redibujaba la gráfica y dejaba la tabla desfasada.

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', renderChartsFromDom);
    } else {
        renderChartsFromDom();
    }
})();
