(function () {
    var catalogoEl = document.getElementById('reporte-catalogo');
    var form = document.getElementById('form-reporte-filtros');
    if (!catalogoEl || !form) return;

    var catalogo = {};
    try {
        catalogo = JSON.parse(catalogoEl.textContent || '{}');
    } catch (e) {
        catalogo = {};
    }

    var selFacultad = document.getElementById('id_facultad');
    var selPrograma = document.getElementById('id_programa');
    var iniciales = window.REPORTE_FILTROS || {};

    function facultades() {
        return Object.keys(catalogo || {}).sort(function (a, b) {
            return a.localeCompare(b, 'es');
        });
    }

    function programasDeFacultad(facultad) {
        if (!facultad) {
            var todos = [];
            Object.keys(catalogo || {}).forEach(function (fac) {
                (catalogo[fac] || []).forEach(function (p) {
                    todos.push(p);
                });
            });
            return todos;
        }
        return catalogo[facultad] || [];
    }

    function fillSelect(select, options, placeholder, selectedValue) {
        select.innerHTML = '';
        var opt0 = document.createElement('option');
        opt0.value = '';
        opt0.textContent = placeholder;
        select.appendChild(opt0);
        options.forEach(function (item) {
            var opt = document.createElement('option');
            if (typeof item === 'string') {
                opt.value = item;
                opt.textContent = item;
            } else {
                opt.value = item.value;
                opt.textContent = item.nombre;
            }
            if (selectedValue && opt.value === selectedValue) {
                opt.selected = true;
            }
            select.appendChild(opt);
        });
        // Si el valor inicial es un nombre (legado) y no un cod|eap, intentar por texto.
        if (selectedValue && select.value !== selectedValue) {
            Array.prototype.forEach.call(select.options, function (opt) {
                if (opt.textContent === selectedValue) {
                    opt.selected = true;
                }
            });
        }
    }

    function refreshProgramas(keepSelected) {
        var facultad = selFacultad.value;
        var programas = programasDeFacultad(facultad);
        var selectedProg = keepSelected ? (selPrograma.value || iniciales.programa || '') : '';
        fillSelect(selPrograma, programas, '-- Todos --', selectedProg);
    }

    function refreshFacultades() {
        var facs = facultades();
        var selectedFac = iniciales.facultad || '';
        fillSelect(selFacultad, facs, '-- Todas --', selectedFac);
        refreshProgramas(true);
    }

    selFacultad.addEventListener('change', function () {
        iniciales.programa = '';
        refreshProgramas(false);
    });

    refreshFacultades();
})();
