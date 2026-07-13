(function () {
    document.querySelectorAll('[data-cursos-pregunta]').forEach(function (grupo) {
        const opciones = Array.from(grupo.querySelectorAll('[data-curso-opcion]'));
        const ninguno = grupo.querySelector('[data-curso-ninguno]');
        if (!ninguno) return;

        opciones.forEach(function (opcion) {
            opcion.addEventListener('change', function () {
                if (opcion === ninguno && opcion.checked) {
                    opciones.forEach(function (otra) {
                        if (otra !== ninguno) otra.checked = false;
                    });
                } else if (opcion.checked) {
                    ninguno.checked = false;
                }
            });
        });
    });
})();
