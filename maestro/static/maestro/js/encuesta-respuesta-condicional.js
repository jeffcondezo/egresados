(function () {
    var form = document.querySelector('.encuesta-respuesta-form');
    if (!form) return;

    var elReglas = document.getElementById('reglas-ocultacion-data');
    if (!elReglas) return;

    var reglas = [];
    try {
        reglas = JSON.parse(elReglas.textContent);
    } catch (e) {
        return;
    }

    var tarjetas = form.querySelectorAll('[data-pregunta-id]');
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

    function evaluarOcultas() {
        var ocultas = {};
        reglas.forEach(function (regla) {
            var select = form.querySelector(
                'select[name="pregunta_' + regla.pregunta_disparadora_id + '"]'
            );
            if (!select || !select.value) return;
            if (parseInt(select.value, 10) === regla.opcion_id) {
                regla.preguntas_ocultas_ids.forEach(function (id) {
                    ocultas[String(id)] = true;
                });
            }
        });
        return ocultas;
    }

    function aplicarVisibilidad() {
        var ocultas = evaluarOcultas();
        Object.keys(tarjetaPorId).forEach(function (id) {
            var tarjeta = tarjetaPorId[id];
            var debeOcultar = !!ocultas[id];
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

    form.querySelectorAll('select.encuesta-disparador-select').forEach(function (select) {
        select.addEventListener('change', aplicarVisibilidad);
    });

    aplicarVisibilidad();
})();
