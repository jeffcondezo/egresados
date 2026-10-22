(function () {
    var catalogoEl = document.getElementById('indicadores-catalogo');
    var form = document.getElementById('form-indicadores');
    if (!catalogoEl || !form) return;

    var catalogo = {};
    try {
        catalogo = JSON.parse(catalogoEl.textContent || '{}');
    } catch (e) {
        catalogo = {};
    }

    var selFacultad = document.getElementById('id_facultad');
    var selPrograma = document.getElementById('id_programa');
    var iniciales = window.INDICADORES_FILTROS || {};

    function nivelSeleccionado() {
        var checked = form.querySelector('input[name="nivel"]:checked');
        return checked ? checked.value : '';
    }

    function facultadesDeNivel(nivel) {
        var mapa = catalogo[nivel] || {};
        return Object.keys(mapa).sort(function (a, b) {
            return a.localeCompare(b, 'es');
        });
    }

    function programasDeFacultad(nivel, facultad) {
        var mapa = catalogo[nivel] || {};
        if (!facultad) {
            var todos = [];
            Object.keys(mapa).forEach(function (fac) {
                (mapa[fac] || []).forEach(function (p) {
                    todos.push(p);
                });
            });
            return todos;
        }
        return mapa[facultad] || [];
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
    }

    function refreshFacultades(keepPrograma) {
        var nivel = nivelSeleccionado();
        var facs = facultadesDeNivel(nivel);
        var selectedFac = keepPrograma ? (selFacultad.value || iniciales.facultad || '') : (iniciales.facultad || '');
        fillSelect(selFacultad, facs, '-- Todas --', selectedFac);
        selFacultad.disabled = !nivel;
        refreshProgramas(keepPrograma);
    }

    function refreshProgramas(keepSelected) {
        var nivel = nivelSeleccionado();
        var facultad = selFacultad.value;
        var programas = programasDeFacultad(nivel, facultad);
        var selectedProg = keepSelected ? (selPrograma.value || iniciales.programa || '') : '';
        fillSelect(selPrograma, programas, '-- Todos --', selectedProg);
        selPrograma.disabled = !nivel;
    }

    form.querySelectorAll('input[name="nivel"]').forEach(function (radio) {
        radio.addEventListener('change', function () {
            iniciales.facultad = '';
            iniciales.programa = '';
            refreshFacultades(false);
        });
    });

    selFacultad.addEventListener('change', function () {
        iniciales.programa = '';
        refreshProgramas(false);
    });

    refreshFacultades(true);

    var buscar = document.getElementById('id_buscar_tabla');
    var tabla = document.getElementById('tabla-indicadores');
    if (buscar && tabla) {
        buscar.addEventListener('input', function () {
            var q = (buscar.value || '').toLowerCase().trim();
            tabla.querySelectorAll('tbody tr').forEach(function (tr) {
                var text = (tr.textContent || '').toLowerCase();
                tr.style.display = !q || text.indexOf(q) !== -1 ? '' : 'none';
            });
        });
    }
})();
