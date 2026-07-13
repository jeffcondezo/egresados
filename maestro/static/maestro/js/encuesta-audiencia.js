(function () {
    const catalogEl = document.getElementById('programas-posgrado-catalogo');
    const gruposEl = document.getElementById('grupos-pregrado-catalogo');
    if (!catalogEl) return;

    let catalog = {};
    let gruposPregrado = {};
    try {
        catalog = JSON.parse(catalogEl.textContent || '{}');
        if (gruposEl) {
            gruposPregrado = JSON.parse(gruposEl.textContent || '{}');
        }
    } catch (e) {
        return;
    }

    const nivelRadios = document.querySelectorAll('input[name="nivel"]');
    const tipoRadios = document.querySelectorAll('input[name="tipo_posgrado"]');
    const pregradoPanel = document.getElementById('encuesta-pregrado-panel');
    const posgradoPanel = document.getElementById('encuesta-posgrado-panel');
    const programasSelect = document.getElementById('id_programas_posgrado');
    const carrerasSelect = document.getElementById('id_carreras_pregrado');
    const grupoButtons = document.querySelectorAll('.encuesta-grupo-btn');

    function nivelSeleccionado() {
        const checked = document.querySelector('input[name="nivel"]:checked');
        return checked ? checked.value : 'pregrado';
    }

    function tipoSeleccionado() {
        const checked = document.querySelector('input[name="tipo_posgrado"]:checked');
        return checked ? checked.value : '';
    }

    function syncPanels() {
        const esPregrado = nivelSeleccionado() === 'pregrado';
        if (pregradoPanel) {
            pregradoPanel.style.display = esPregrado ? '' : 'none';
        }
        if (posgradoPanel) {
            posgradoPanel.style.display = esPregrado ? 'none' : '';
        }
    }

    function syncProgramas() {
        if (!programasSelect) return;
        const tipo = tipoSeleccionado();
        const opciones = catalog[tipo] || [];
        const seleccionados = new Set(
            Array.from(programasSelect.selectedOptions).map(function (o) { return o.value; })
        );
        programasSelect.innerHTML = '';
        opciones.forEach(function (par) {
            const opt = document.createElement('option');
            opt.value = par[0];
            opt.textContent = par[1];
            if (seleccionados.has(par[0])) {
                opt.selected = true;
            }
            programasSelect.appendChild(opt);
        });
    }

    function seleccionarCarreras(carreras) {
        if (!carrerasSelect) return;
        const objetivo = new Set(carreras);
        Array.from(carrerasSelect.options).forEach(function (opt) {
            opt.selected = objetivo.has(opt.value);
        });
    }

    function agregarCarreras(carreras) {
        if (!carrerasSelect) return;
        const agregar = new Set(carreras);
        Array.from(carrerasSelect.options).forEach(function (opt) {
            if (agregar.has(opt.value)) {
                opt.selected = true;
            }
        });
    }

    function manejarGrupoPregrado(grupo) {
        if (!carrerasSelect) return;
        if (grupo === 'limpiar') {
            seleccionarCarreras([]);
            return;
        }
        if (grupo === 'todas') {
            seleccionarCarreras(
                Array.from(carrerasSelect.options).map(function (opt) { return opt.value; })
            );
            return;
        }
        const carreras = gruposPregrado[grupo] || [];
        agregarCarreras(carreras);
    }

    nivelRadios.forEach(function (r) {
        r.addEventListener('change', syncPanels);
    });
    tipoRadios.forEach(function (r) {
        r.addEventListener('change', syncProgramas);
    });
    grupoButtons.forEach(function (btn) {
        btn.addEventListener('click', function () {
            manejarGrupoPregrado(btn.getAttribute('data-grupo'));
        });
    });

    syncPanels();
    if (nivelSeleccionado() === 'posgrado') {
        syncProgramas();
    }
})();
