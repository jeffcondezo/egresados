(function () {
    if (!window.Chart) return;

    function parseJson(id) {
        var el = document.getElementById(id);
        if (!el) return null;
        try {
            return JSON.parse(el.textContent || '{}');
        } catch (e) {
            return null;
        }
    }

    function hasData(payload) {
        if (!payload || !payload.valores) return false;
        return payload.valores.some(function (v) {
            return Number(v) > 0;
        });
    }

    var common = {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        resizeDelay: 50,
    };

    var dona = parseJson('ind-inst-dona-data');
    var barras = parseJson('ind-inst-barras-data');

    var donaCanvas = document.getElementById('ind-inst-dona');
    if (donaCanvas && hasData(dona)) {
        new window.Chart(donaCanvas.getContext('2d'), {
            type: 'doughnut',
            data: {
                labels: dona.labels || [],
                datasets: [
                    {
                        data: dona.valores || [],
                        backgroundColor: dona.colores || [],
                        borderWidth: 0,
                    },
                ],
            },
            options: Object.assign({}, common, {
                plugins: {
                    legend: {
                        position: 'bottom',
                        labels: { boxWidth: 12, font: { size: 11 } },
                    },
                },
            }),
        });
    }

    var barrasCanvas = document.getElementById('ind-inst-barras');
    if (barrasCanvas && hasData(barras)) {
        new window.Chart(barrasCanvas.getContext('2d'), {
            type: 'bar',
            data: {
                labels: barras.labels || [],
                datasets: [
                    {
                        label: 'Respuestas',
                        data: barras.valores || [],
                        backgroundColor: barras.colores || '#2563eb',
                        borderRadius: 6,
                        maxBarThickness: 36,
                    },
                ],
            },
            options: Object.assign({}, common, {
                plugins: {
                    legend: { display: false },
                },
                scales: {
                    x: {
                        ticks: {
                            maxRotation: 40,
                            minRotation: 0,
                            autoSkip: true,
                            font: { size: 11 },
                            callback: function (value) {
                                var label = this.getLabelForValue(value) || '';
                                return label.length > 22 ? label.slice(0, 20) + '…' : label;
                            },
                        },
                    },
                    y: {
                        beginAtZero: true,
                        ticks: { precision: 0, font: { size: 11 } },
                    },
                },
            }),
        });
    }
})();
