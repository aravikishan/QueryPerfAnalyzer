/* ============================================================
   QueryPerfAnalyzer -- SPA Frontend
   ============================================================ */

(function () {
    "use strict";

    /* ---- State ---- */
    const state = {
        currentView: "analyze",
        historyPage: 1,
        historyPageSize: 20,
        lastResult: null,
    };

    /* ---- DOM refs ---- */
    const $  = (sel) => document.querySelector(sel);
    const $$ = (sel) => document.querySelectorAll(sel);

    const sqlInput      = $("#sql-input");
    const lineNumbers   = $("#line-numbers");
    const resultsPanel  = $("#results-panel");
    const scoreCircle   = $("#score-circle");
    const scoreValue    = $("#score-value");
    const gradeBadge    = $("#grade-badge");
    const assessmentTxt = $("#assessment-text");
    const findingsList  = $("#findings-list");
    const explainOutput = $("#explain-output");
    const tipsList      = $("#tips-list");

    /* ---- Sample queries ---- */
    const SAMPLE_QUERIES = [
        "SELECT * FROM users, orders WHERE users.status = 'active'",
        "SELECT * FROM products WHERE name LIKE '%widget%' OR name LIKE '%gadget%' OR name LIKE '%tool%' OR category = 'electronics'",
        "SELECT * FROM orders WHERE customer_id IN (SELECT id FROM customers WHERE UPPER(region) = 'US') ORDER BY 1",
        "DELETE FROM logs",
        "SELECT DISTINCT * FROM employees e, departments d, salaries s",
        "SELECT id, name FROM large_table",
        "SELECT o.id, c.name FROM orders o JOIN customers c ON o.customer_id = c.id WHERE c.region = 'EU' AND o.total > 100 LIMIT 50",
    ];

    /* ---- Navigation ---- */
    function setupNav() {
        $$(".nav-btn").forEach((btn) => {
            btn.addEventListener("click", () => {
                const view = btn.dataset.view;
                switchView(view);
            });
        });
    }

    function switchView(view) {
        state.currentView = view;
        $$(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
        $$(".view").forEach((v) => v.classList.toggle("hidden", v.id !== "view-" + view));

        if (view === "dashboard") loadDashboard();
        if (view === "history") loadHistory();
    }

    /* ---- Line Numbers ---- */
    function updateLineNumbers() {
        const lines = sqlInput.value.split("\n").length;
        let html = "";
        for (let i = 1; i <= Math.max(lines, 8); i++) {
            html += i + "\n";
        }
        lineNumbers.textContent = html;
    }

    /* ---- API helpers ---- */
    async function apiPost(url, body) {
        const res = await fetch(url, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
        });
        if (!res.ok) {
            const err = await res.json().catch(() => ({ detail: res.statusText }));
            throw new Error(err.detail || "Request failed");
        }
        return res.json();
    }

    async function apiGet(url) {
        const res = await fetch(url);
        if (!res.ok) {
            const err = await res.json().catch(() => ({ detail: res.statusText }));
            throw new Error(err.detail || "Request failed");
        }
        return res.json();
    }

    async function apiDelete(url) {
        const res = await fetch(url, { method: "DELETE" });
        if (!res.ok) throw new Error("Delete failed");
        return res.json();
    }

    /* ---- Analyze ---- */
    async function analyzeQuery() {
        const sql = sqlInput.value.trim();
        if (!sql) return alert("Please enter a SQL query.");

        const btn = $("#btn-analyze");
        btn.disabled = true;
        btn.innerHTML = '<span class="loading-spinner"></span> Analyzing...';

        try {
            const data = await apiPost("/api/analyze", { sql });
            state.lastResult = data;
            renderResults(data);
        } catch (err) {
            alert("Analysis failed: " + err.message);
        } finally {
            btn.disabled = false;
            btn.textContent = "Analyze Query";
        }
    }

    /* ---- Render Results ---- */
    function renderResults(data) {
        resultsPanel.classList.remove("hidden");

        // Score
        scoreValue.textContent = data.score;
        const grade = data.grade.toLowerCase();
        scoreCircle.className = "score-circle grade-" + grade;
        gradeBadge.textContent = data.grade;
        gradeBadge.className = "grade-badge grade-" + grade;
        assessmentTxt.textContent = data.assessment;

        // Findings
        renderFindings(data.findings);

        // Explain
        renderExplain(data.explain_steps);

        // Tips
        renderTips(data.optimization);

        // Show findings tab
        activateTab("findings");
    }

    function renderFindings(findings) {
        if (!findings || findings.length === 0) {
            findingsList.innerHTML = '<div class="empty-state"><p>No issues found. This query looks good!</p></div>';
            return;
        }

        let html = "";
        findings.forEach((f) => {
            const sevClass = "severity-" + f.severity;
            html += '<div class="finding-card ' + sevClass + '">';
            html += '  <div class="finding-header">';
            html += '    <span class="finding-name">' + escHtml(f.pattern_name) + '</span>';
            html += '    <div style="display:flex;gap:0.5rem;align-items:center">';
            html += '      <span class="finding-penalty">-' + f.penalty + ' pts</span>';
            html += '      <span class="finding-severity">' + f.severity + '</span>';
            html += '    </div>';
            html += '  </div>';
            html += '  <p class="finding-desc">' + escHtml(f.description) + '</p>';
            if (f.suggested_fix) {
                html += '  <div class="finding-fix">' + escHtml(f.suggested_fix) + '</div>';
            }
            html += '</div>';
        });
        findingsList.innerHTML = html;
    }

    function renderExplain(steps) {
        if (!steps || steps.length === 0) {
            explainOutput.innerHTML = '<div class="empty-state"><p>No execution plan generated.</p></div>';
            return;
        }

        let html = '<table class="explain-table">';
        html += '<thead><tr>';
        html += '<th>#</th><th>Operation</th><th>Detail</th><th>Est. Rows</th><th>Est. Cost</th>';
        html += '</tr></thead><tbody>';

        steps.forEach((s) => {
            const cost = s.estimated_cost || 0;
            let costClass = "cost-low";
            if (cost > 500) costClass = "cost-high";
            else if (cost > 50) costClass = "cost-medium";

            html += '<tr>';
            html += '<td>' + s.step_order + '</td>';
            html += '<td>' + escHtml(s.operation) + '</td>';
            html += '<td>' + escHtml(s.detail || "") + '</td>';
            html += '<td>' + formatNum(s.estimated_rows) + '</td>';
            html += '<td class="' + costClass + '">' + formatCost(cost) + '</td>';
            html += '</tr>';
        });

        html += '</tbody></table>';
        explainOutput.innerHTML = html;
    }

    function renderTips(optimization) {
        const allTips = (optimization.priority_actions || []);
        if (allTips.length === 0) {
            tipsList.innerHTML = '<div class="empty-state"><p>No optimization tips to show.</p></div>';
            return;
        }

        let html = "";
        allTips.forEach((tip) => {
            html += '<div class="tip-card">';
            html += '  <div class="tip-header">';
            html += '    <span class="tip-title">' + escHtml(tip.title) + '</span>';
            html += '    <span class="tip-impact ' + tip.impact + '">' + tip.impact + ' impact</span>';
            html += '  </div>';
            html += '  <p class="tip-explanation">' + escHtml(tip.explanation) + '</p>';
            if (tip.suggested_rewrite) {
                html += '  <div class="tip-rewrite">' + escHtml(tip.suggested_rewrite) + '</div>';
            }
            if (tip.suggested_index) {
                html += '  <div class="tip-index">' + escHtml(tip.suggested_index) + '</div>';
            }
            html += '</div>';
        });
        tipsList.innerHTML = html;
    }

    /* ---- Tabs ---- */
    function setupTabs() {
        $$(".tab-btn").forEach((btn) => {
            btn.addEventListener("click", () => {
                activateTab(btn.dataset.tab);
            });
        });
    }

    function activateTab(name) {
        $$(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
        $$(".tab-content").forEach((c) => {
            c.classList.toggle("hidden", c.id !== "tab-" + name);
        });
    }

    /* ---- Dashboard ---- */
    async function loadDashboard() {
        try {
            const data = await apiGet("/api/stats");
            renderDashboard(data);
        } catch (err) {
            console.error("Dashboard load failed:", err);
        }
    }

    function renderDashboard(data) {
        // Stats
        setStatValue("#stat-total-queries", data.total_queries);
        setStatValue("#stat-avg-score", data.average_score);
        setStatValue("#stat-total-findings", data.total_findings);
        setStatValue("#stat-total-tips", data.total_tips);

        // Common issues chart
        renderBarChart("#issues-chart", data.common_issues.map((i) => ({
            label: i.pattern,
            value: i.count,
        })));

        // Score distribution
        const distEntries = Object.entries(data.score_distribution || {});
        renderBarChart("#score-dist-chart", distEntries.map(([label, value]) => ({
            label,
            value,
        })));

        // Recent analyses
        renderRecentList(data.recent_analyses || []);
    }

    function setStatValue(selector, value) {
        const el = document.querySelector(selector);
        if (el) {
            el.querySelector(".stat-value").textContent = value;
        }
    }

    function renderBarChart(selector, items) {
        const container = document.querySelector(selector);
        if (!container) return;

        if (items.length === 0) {
            container.innerHTML = '<div class="empty-state"><p>No data yet.</p></div>';
            return;
        }

        const maxVal = Math.max(...items.map((i) => i.value), 1);
        let html = "";
        items.forEach((item) => {
            const pct = Math.round((item.value / maxVal) * 100);
            html += '<div class="bar-row">';
            html += '  <span class="bar-label" title="' + escHtml(item.label) + '">' + escHtml(item.label) + '</span>';
            html += '  <div class="bar-track"><div class="bar-fill" style="width:' + pct + '%"></div></div>';
            html += '  <span class="bar-value">' + item.value + '</span>';
            html += '</div>';
        });
        container.innerHTML = html;
    }

    function renderRecentList(items) {
        const container = $("#recent-list");
        if (!container) return;

        if (items.length === 0) {
            container.innerHTML = '<div class="empty-state"><p>No analyses yet.</p></div>';
            return;
        }

        let html = "";
        items.forEach((item) => {
            const scoreColor = item.score >= 75 ? "text-green" : item.score >= 50 ? "text-yellow" : "text-red";
            html += '<div class="recent-item" data-query-id="' + item.query_id + '">';
            html += '  <div class="recent-meta">';
            html += '    <span class="recent-type">' + (item.query_type || "SQL") + '</span>';
            html += '    <span>' + item.table_count + ' table(s), ' + item.finding_count + ' issue(s)</span>';
            html += '  </div>';
            html += '  <div class="recent-meta">';
            html += '    <span class="recent-score ' + scoreColor + '">' + item.score + '/100</span>';
            html += '    <span class="recent-time">' + formatTime(item.submitted_at) + '</span>';
            html += '  </div>';
            html += '</div>';
        });
        container.innerHTML = html;

        container.querySelectorAll(".recent-item").forEach((el) => {
            el.addEventListener("click", () => {
                loadHistoryDetail(el.dataset.queryId);
            });
        });
    }

    /* ---- History ---- */
    async function loadHistory(page) {
        if (page) state.historyPage = page;
        try {
            const data = await apiGet(
                "/api/history?page=" + state.historyPage + "&page_size=" + state.historyPageSize
            );
            renderHistory(data);
        } catch (err) {
            console.error("History load failed:", err);
        }
    }

    function renderHistory(data) {
        const list = $("#history-list");
        const pagination = $("#pagination");

        if (!data.items || data.items.length === 0) {
            list.innerHTML = '<div class="empty-state"><p>No queries analyzed yet. Go analyze some SQL!</p></div>';
            pagination.innerHTML = "";
            return;
        }

        let html = "";
        data.items.forEach((item) => {
            const scoreColor = item.score >= 75 ? "text-green" : item.score >= 50 ? "text-yellow" : "text-red";
            html += '<div class="history-card" data-query-id="' + item.query_id + '">';
            html += '  <div class="history-top">';
            html += '    <span class="recent-type">' + (item.query_type || "SQL") + '</span>';
            html += '    <span class="recent-score ' + scoreColor + '">Score: ' + item.score + '</span>';
            html += '  </div>';
            html += '  <div class="history-sql">' + escHtml(truncate(item.raw_sql, 200)) + '</div>';
            html += '  <div class="history-stats">';
            html += '    <span>' + item.table_count + ' table(s)</span>';
            html += '    <span>' + item.finding_count + ' issue(s)</span>';
            html += '    <span>' + formatTime(item.submitted_at) + '</span>';
            html += '  </div>';
            html += '</div>';
        });
        list.innerHTML = html;

        // Pagination
        let pagHtml = "";
        pagHtml += '<button class="page-btn" ' + (data.page <= 1 ? "disabled" : "") + ' data-page="' + (data.page - 1) + '">Prev</button>';
        for (let i = 1; i <= data.total_pages; i++) {
            pagHtml += '<button class="page-btn ' + (i === data.page ? "active" : "") + '" data-page="' + i + '">' + i + '</button>';
        }
        pagHtml += '<button class="page-btn" ' + (data.page >= data.total_pages ? "disabled" : "") + ' data-page="' + (data.page + 1) + '">Next</button>';
        pagination.innerHTML = pagHtml;

        // Bind clicks
        list.querySelectorAll(".history-card").forEach((card) => {
            card.addEventListener("click", () => loadHistoryDetail(card.dataset.queryId));
        });
        pagination.querySelectorAll(".page-btn").forEach((btn) => {
            btn.addEventListener("click", () => {
                if (!btn.disabled) loadHistory(parseInt(btn.dataset.page));
            });
        });
    }

    async function loadHistoryDetail(queryId) {
        try {
            const data = await apiGet("/api/history/" + queryId);
            sqlInput.value = data.query.raw_sql || "";
            updateLineNumbers();

            const findings = data.findings.map((f) => ({
                pattern_name: f.pattern_name,
                severity: f.severity,
                penalty: f.penalty,
                description: f.description,
                suggested_fix: null,
            }));
            const totalPenalty = findings.reduce((sum, f) => sum + f.penalty, 0);
            const score = Math.max(0, 100 - totalPenalty);
            const grade = score >= 90 ? "A" : score >= 75 ? "B" : score >= 60 ? "C" : score >= 40 ? "D" : "F";
            const assessment = score >= 90 ? "Excellent" : score >= 75 ? "Good" : score >= 60 ? "Fair" : score >= 40 ? "Poor" : "Critical";

            renderResults({
                score,
                grade,
                assessment,
                findings,
                explain_steps: data.explain_steps || [],
                optimization: {
                    priority_actions: data.tips.map((t) => ({
                        title: t.title,
                        explanation: t.explanation,
                        suggested_rewrite: t.suggested_rewrite,
                        suggested_index: t.suggested_index,
                        impact: t.impact,
                    })),
                },
            });

            switchView("analyze");
        } catch (err) {
            alert("Failed to load details: " + err.message);
        }
    }

    /* ---- Utility ---- */
    function escHtml(str) {
        if (!str) return "";
        const div = document.createElement("div");
        div.textContent = str;
        return div.innerHTML;
    }

    function truncate(str, len) {
        if (!str) return "";
        return str.length > len ? str.substring(0, len) + "..." : str;
    }

    function formatNum(n) {
        if (n === undefined || n === null) return "0";
        if (n >= 1e9) return (n / 1e9).toFixed(1) + "B";
        if (n >= 1e6) return (n / 1e6).toFixed(1) + "M";
        if (n >= 1e3) return (n / 1e3).toFixed(1) + "K";
        return String(n);
    }

    function formatCost(c) {
        if (c >= 10000) return formatNum(c);
        return c.toFixed(1);
    }

    function formatTime(iso) {
        if (!iso) return "";
        try {
            const d = new Date(iso);
            return d.toLocaleDateString() + " " + d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
        } catch (e) {
            return iso;
        }
    }

    /* ---- Init ---- */
    function init() {
        setupNav();
        setupTabs();
        updateLineNumbers();

        sqlInput.addEventListener("input", updateLineNumbers);
        sqlInput.addEventListener("scroll", () => {
            lineNumbers.scrollTop = sqlInput.scrollTop;
        });

        // Handle Tab key in editor
        sqlInput.addEventListener("keydown", (e) => {
            if (e.key === "Tab") {
                e.preventDefault();
                const start = sqlInput.selectionStart;
                const end = sqlInput.selectionEnd;
                sqlInput.value = sqlInput.value.substring(0, start) + "  " + sqlInput.value.substring(end);
                sqlInput.selectionStart = sqlInput.selectionEnd = start + 2;
                updateLineNumbers();
            }
        });

        // Buttons
        $("#btn-analyze").addEventListener("click", analyzeQuery);
        $("#btn-clear").addEventListener("click", () => {
            sqlInput.value = "";
            updateLineNumbers();
            resultsPanel.classList.add("hidden");
        });
        $("#btn-sample").addEventListener("click", () => {
            const idx = Math.floor(Math.random() * SAMPLE_QUERIES.length);
            sqlInput.value = SAMPLE_QUERIES[idx];
            updateLineNumbers();
        });

        // Ctrl+Enter to analyze
        sqlInput.addEventListener("keydown", (e) => {
            if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                e.preventDefault();
                analyzeQuery();
            }
        });
    }

    document.addEventListener("DOMContentLoaded", init);
})();
