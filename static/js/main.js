document.addEventListener('DOMContentLoaded', () => {
    let currentView = 'stocks';
    window.predictionChart = null; 
    window.performanceChart = null;
    let searchTimeout;

    const elements = {
        nav: { stocks: document.getElementById('nav-stocks') },
        dashboards: { stocks: document.getElementById('stocks-dashboard') },
        modal: document.getElementById('detail-modal'),
        searchForm: document.getElementById('stock-search-form'),
        searchInput: document.getElementById('stock-search-input'),
        updateDataBtn: document.getElementById('update-data-btn'),
        updateMasterBtn: document.getElementById('update-master-btn')
    };
    
    const formatCurrency = (val, dec = 2) => (val === null || val === undefined || isNaN(val) || val === 0) ? '--' : '₹' + Number(val).toLocaleString('en-IN', { minimumFractionDigits: dec, maximumFractionDigits: dec });
    const formatNumber = (val, dec = 2) => (val === null || val === undefined || isNaN(val)) ? '--' : Number(val).toFixed(dec);

    const updateMarketStatus = async () => {
        try {
            const res = await fetch('/api/market-status');
            if (!res.ok) return;
            const data = await res.json();
            const indicator = document.getElementById('market-status-indicator');
            const text = document.getElementById('market-status-text');
            indicator.className = `market-status ${data.status.toLowerCase()}`;
            text.textContent = data.message;
        } catch (e) {}
    };

    const fetchIndices = async () => {
        try {
            const res = await fetch('/api/indices');
            const data = await res.json();
            const updateIndex = (idPrefix, symbol) => {
                const valEl = document.getElementById(`${idPrefix}-value`);
                const chgEl = document.getElementById(`${idPrefix}-change`);
                if (data[symbol]) {
                    const item = data[symbol];
                    valEl.textContent = formatNumber(item.value, 2);
                    chgEl.textContent = `${item.change >= 0 ? '+' : ''}${item.change.toFixed(2)} (${item.change_pct.toFixed(2)}%)`;
                    chgEl.className = `change-badge ${item.change >= 0 ? 'positive' : 'negative'}`;
                }
            };
            updateIndex('nifty', '^NSEI');
            updateIndex('sensex', '^BSESN');
        } catch (e) {}
    };

    const fetchWatchlist = async () => {
        try {
            const res = await fetch('/api/watchlist/');
            const data = await res.json();
            const tbody = document.querySelector('#stocks-watchlist-table tbody');
            tbody.innerHTML = '';
            if (data.length === 0) {
                tbody.innerHTML = '<tr><td colspan="3" style="text-align:center; padding: 40px;">No stocks tracked yet. Use search to start.</td></tr>';
                return;
            }
            data.forEach(item => {
                const row = document.createElement('tr');
                row.innerHTML = `
                    <td><span class="asset-link" data-symbol="${item.symbol}" data-type="STOCK" style="font-weight:700;">${item.symbol}</span></td>
                    <td>${formatCurrency(item.current_price)}</td>
                    <td style="display:flex; gap:10px;">
                        <button class="modern-btn secondary asset-link" data-symbol="${item.symbol}" data-type="STOCK">View Analysis</button>
                        <button class="modern-btn danger-btn delete-item" data-symbol="${item.symbol}"><i class="fa-solid fa-trash"></i></button>
                    </td>
                `;
                tbody.appendChild(row);
            });
        } catch (e) {}
    };

    const handleSearch = async (e) => {
        const query = e.target.value;
        const resultsContainer = e.target.nextElementSibling;
        clearTimeout(searchTimeout);
        if (query.length < 2) {
            resultsContainer.classList.add('hidden');
            return;
        }
        searchTimeout = setTimeout(async () => {
            const res = await fetch(`/api/search/stocks?query=${query}`);
            const data = await res.json();
            resultsContainer.innerHTML = '';
            if (data.length > 0) {
                resultsContainer.classList.remove('hidden');
                data.forEach(item => {
                    const div = document.createElement('div');
                    div.className = 'autocomplete-item';
                    div.innerHTML = `<strong>${item.symbol}</strong><span>${item.name}</span>`;
                    div.addEventListener('click', () => {
                        elements.searchInput.value = item.symbol;
                        resultsContainer.classList.add('hidden');
                    });
                    resultsContainer.appendChild(div);
                });
            } else {
                resultsContainer.classList.add('hidden');
            }
        }, 300);
    };
    
    const openDetailModal = async (symbol, assetType) => {
        elements.modal.classList.remove('hidden');
        document.getElementById('modal-asset-symbol').textContent = symbol;
        try {
            const [detailsRes, chartRes, errorsRes] = await Promise.all([
                fetch(`/api/details/${assetType}/${symbol}`),
                fetch(`/api/predictions/${assetType}/${symbol}`),
                fetch(`/api/performance/prediction-errors/${symbol}`)
            ]);
            if (!detailsRes.ok || !chartRes.ok) {
                throw new Error("Failed to fetch analytics data.");
            }
            const details = await detailsRes.json();
            const chartData = await chartRes.json();

            document.getElementById('modal-current-price').textContent = formatCurrency(details.current_price);
            document.getElementById('modal-prev-close').textContent = formatCurrency(details.prev_close);
            document.getElementById('modal-price-change').innerHTML = `<span class="${details.change >= 0 ? 'positive' : 'negative'}">${formatCurrency(details.change)} (${details.p_change.toFixed(2)}%)</span>`;

            if (details.signals) {
                const s = details.signals;
                document.getElementById('modal-ai-commentary').textContent = s.commentary;
                document.getElementById('modal-optimal-buy').textContent = formatCurrency(s.optimal_buy_price);
                document.getElementById('modal-potential-sell').textContent = formatCurrency(s.potential_sell_price);
                const badge = document.getElementById('signal-display-badge');
                badge.textContent = s.signal;
                badge.className = `signal-badge ${s.signal.toLowerCase()}`;
                const score = s.confidence_score;
                document.getElementById('modal-confidence-score').textContent = `Conf: ${score.toFixed(1)}%`;
                document.getElementById('modal-confidence-bar').style.width = `${score}%`;
            }

            if (details.next_day_forecast) {
                const f = details.next_day_forecast;
                document.getElementById('pred-open').textContent = formatCurrency(f.predicted_open);
                document.getElementById('pred-high').textContent = formatCurrency(f.predicted_high);
                document.getElementById('pred-low').textContent = formatCurrency(f.predicted_low);
                document.getElementById('pred-close').textContent = formatCurrency(f.predicted_close);
            }

            if (details.todays_performance) {
                const p = details.todays_performance;
                document.getElementById('today-pred-open').textContent = formatNumber(p.predicted_open);
                document.getElementById('today-pred-high').textContent = formatNumber(p.predicted_high);
                document.getElementById('today-pred-low').textContent = formatNumber(p.predicted_low);
                document.getElementById('today-pred-close').textContent = formatNumber(p.predicted_close);
                document.getElementById('today-actual-open').textContent = formatNumber(p.actual_open);
                document.getElementById('today-actual-high').textContent = formatNumber(p.actual_high);
                document.getElementById('today-actual-low').textContent = formatNumber(p.actual_low);
                document.getElementById('today-actual-close').textContent = formatNumber(p.actual_close);
                document.getElementById('today-error-pct').textContent = p.overall_error_pct.toFixed(2) + '%';
            }

            if (details.technicals) {
                const t = details.technicals;
                document.getElementById('technicals-grid').innerHTML = `
                    <div class="tech-item"><small>RSI (14)</small><strong>${formatNumber(t.rsi)}</strong></div>
                    <div class="tech-item"><small>ADX (Trend)</small><strong>${formatNumber(t.adx)}</strong></div>
                    <div class="tech-item"><small>ATR (Vol)</small><strong>${formatNumber(t.atr_pct)}%</strong></div>
                    <div class="tech-item"><small>EMA 20</small><strong>${formatCurrency(t.ema_20)}</strong></div>
                    <div class="tech-item"><small>EMA 50</small><strong>${formatCurrency(t.ema_50)}</strong></div>
                `;
            }
            renderCharts(chartData, assetType);
            
            if (errorsRes.ok) {
                const errorHistory = await errorsRes.json();
                renderPerformanceChart(errorHistory);
            }
        } catch (e) {
            document.getElementById('modal-ai-commentary').textContent = "Analytics data not ready. Please run 'Refresh Analytics' and try again.";
        }
    };
    
    const renderCharts = (data, assetType) => {
        const ctx = document.getElementById('prediction-chart').getContext('2d');
        if (window.predictionChart) window.predictionChart.destroy();
        if (!data || !data.historical_data) return;
        const historical = data.historical_data.map(d => ({ x: new Date(d.date), y: d.close }));
        const forecastRaw = data.forecast_data ? data.forecast_data.map(p => ({ x: new Date(p.date), y: p.value })) : [];
        if (historical.length > 0 && forecastRaw.length > 0) {
            forecastRaw.unshift({ x: historical[historical.length-1].x, y: historical[historical.length-1].y });
        }
        window.predictionChart = new Chart(ctx, {
            type: 'line',
            data: {
                datasets: [
                    { label: 'History', data: historical, borderColor: '#2962ff', borderWidth: 3, pointRadius: 0 },
                    { label: 'AI Forecast', data: forecastRaw, borderColor: '#d50000', borderWidth: 2, borderDash: [5, 5], pointRadius: 0 }
                ]
            },
            options: { responsive: true, maintainAspectRatio: false, scales: { x: { type: 'time', grid: { display: false } } } }
        });
    };

    const renderPerformanceChart = (errorData) => {
        const ctx = document.getElementById('performance-chart').getContext('2d');
        if (window.performanceChart) window.performanceChart.destroy();
        window.performanceChart = new Chart(ctx, {
            type: 'line',
            data: {
                labels: errorData.map(d => d.date),
                datasets: [{ label: 'Error %', data: errorData.map(d => d.error_pct), borderColor: '#64748b', fill: true, backgroundColor: 'rgba(100, 116, 139, 0.1)', tension: 0.4 }]
            },
            options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } } }
        });
    };

    elements.searchInput.addEventListener('keyup', handleSearch);
    elements.searchForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const symbol = elements.searchInput.value.toUpperCase();
        if(!symbol) return;
        await fetch(`/api/watchlist/?symbol=${symbol}`, { method: 'POST' });
        elements.searchInput.value = '';
        document.querySelector('.autocomplete-results').classList.add('hidden');
        fetchWatchlist();
    });

    document.body.addEventListener('click', async (e) => {
        const el = e.target.closest('.asset-link');
        const del = e.target.closest('.delete-item');
        if (el) { e.preventDefault(); openDetailModal(el.dataset.symbol, el.dataset.type); }
        if (del) {
            const symbol = del.dataset.symbol;
            if(confirm(`Stop tracking ${symbol}?`)) {
                await fetch(`/api/watchlist/${encodeURIComponent(symbol)}`, { method: 'DELETE' });
                fetchWatchlist();
            }
        }
    });

    document.querySelectorAll('.modal-close-btn').forEach(btn => btn.addEventListener('click', () => elements.modal.classList.add('hidden')));
    elements.nav.stocks.addEventListener('click', () => switchView('stocks'));
    
    const switchView = (view) => {
        currentView = view;
        document.querySelectorAll('.nav-btn').forEach(b => b.classList.remove('active'));
        document.querySelectorAll('.dashboard-view').forEach(v => v.classList.add('hidden'));
        elements.nav[view].classList.add('active');
        elements.dashboards[view].classList.remove('hidden');
    };

    elements.updateDataBtn.addEventListener('click', async () => {
        await fetch('/api/data/update-daily', { method: 'POST' });
        alert("Refresh started. This may take several minutes. You can continue using the app.");
    });

    elements.updateMasterBtn.addEventListener('click', async () => {
        await fetch('/api/data/update-master', { method: 'POST' });
        alert("Master stock list update triggered in background. Please wait a moment for the search to be updated.");
    });

    updateMarketStatus();
    fetchIndices();
    fetchWatchlist();
    setInterval(updateMarketStatus, 60000);
    setInterval(fetchIndices, 30000);
});