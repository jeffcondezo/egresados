(function () {
    var root = document.querySelector('.encuesta-respuesta-form')
        || document.querySelector('.encuesta-visibilidad-root');
    if (!root) return;

    var elReglas = document.getElementById('reglas-visibilidad-data');
    if (!elReglas) return;

    var reglas = [];
    try {
        reglas = JSON.parse(elReglas.textContent);
    } catch (e) {
        return;
    }

    var tarjetas = root.querySelectorAll('[data-pregunta-id]');
    var tarjetaPorId = {};
    tarjetas.forEach(function (el) {
        tarjetaPorId[el.getAttribute('data-pregunta-id')] = el;
    });

    function limpiarCampos(tarjeta) {
        tarjeta.querySelectorAll('select, input, textarea').forEach(function (campo) {
            if (campo.type === 'checkbox' || campo.type === 'radio') {
                campo.checked = false;
            } else if (campo.tagName === 'SELECT') {
                campo.selectedIndex = 0;
            } else {
                campo.value = '';
            }
        });
    }

    function preguntasCondicionales() {
        var condicionales = {};
        reglas.forEach(function (regla) {
            regla.preguntas_visibles_ids.forEach(function (id) {
                condicionales[String(id)] = true;
            });
        });
        return condicionales;
    }

    function evaluarVisibles() {
        var visibles = {};
        reglas.forEach(function (regla) {
            var select = root.querySelector(
                'select[name="pregunta_' + regla.pregunta_disparadora_id + '"]'
            );
            if (!select || !select.value) return;
            if (parseInt(select.value, 10) === regla.opcion_id) {
                regla.preguntas_visibles_ids.forEach(function (id) {
                    visibles[String(id)] = true;
                });
            }
        });
        return visibles;
    }

    function aplicarVisibilidad() {
        var condicionales = preguntasCondicionales();
        var visibles = evaluarVisibles();
        Object.keys(tarjetaPorId).forEach(function (id) {
            var tarjeta = tarjetaPorId[id];
            var debeOcultar = !!condicionales[id] && !visibles[id];
            if (debeOcultar) {
                if (!tarjeta.classList.contains('encuesta-respuesta-card--oculta')) {
                    limpiarCampos(tarjeta);
                }
                tarjeta.classList.add('encuesta-respuesta-card--oculta');
                tarjeta.setAttribute('hidden', 'hidden');
            } else {
                tarjeta.classList.remove('encuesta-respuesta-card--oculta');
                tarjeta.removeAttribute('hidden');
            }
        });
    }

    root.querySelectorAll('select.encuesta-disparador-select').forEach(function (select) {
        select.addEventListener('change', aplicarVisibilidad);
    });

    aplicarVisibilidad();
})();
