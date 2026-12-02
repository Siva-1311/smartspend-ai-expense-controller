/* SmartSpend front-end. Plain JS; all user text is inserted with textContent (never innerHTML). */
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const PALETTE = ["#3b6fb6", "#e08a3c", "#2f9e77", "#a56cc1", "#d1495b", "#4aa3c7", "#8a9a3b", "#c2788a", "#6b7bb3", "#b08968", "#7a8794"];
  const state = { month: null, data: null, charts: {} };

  const localISO = (d = new Date()) =>
    `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const TODAY = localISO();
  const THIS_MONTH = TODAY.slice(0, 7);

  // ------------------------------------------------------------ helpers
  function money(n, cur) {
    const v = Math.round(Math.abs(n || 0));
    return (n < 0 && v ? "-" : "") + (cur || "₹") + v.toLocaleString("en-IN");
  }
  const cur = () => (state.data ? state.data.currency : "₹");

  function el(tag, props = {}, ...kids) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v);
    }
    for (const kid of kids.flat()) if (kid != null) node.append(kid);
    return node;
  }
  const clear = (node) => { node.textContent = ""; return node; };

  let toastTimer;
  function toast(message) {
    const t = $("toast");
    t.textContent = message;
    t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => (t.hidden = true), 3500);
  }

  async function api(path, options = {}) {
    const url = new URL(path, location.origin);
    url.searchParams.set("today", TODAY);
    const init = { method: options.method || "GET", headers: {} };
    if (options.json !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.json);
    }
    if (options.form) init.body = options.form;
    const res = await fetch(url, init);
    let body = null;
    try { body = await res.json(); } catch (_) { /* non-JSON (e.g. CSV) */ }
    if (!res.ok) throw new Error((body && body.error) || `Request failed (${res.status})`);
    return body;
  }

  const guard = (fn) => async (...args) => {
    try { await fn(...args); } catch (err) { toast(err.message); }
  };

  // ------------------------------------------------------------- loading
  async function load() {
    state.data = await api(`/api/dashboard?month=${state.month}`);
    render();
    await loadTransactions();
  }

  async function loadTransactions() {
    const { transactions } = await api(`/api/transactions?month=${state.month}`);
    const body = clear($("txnBody"));
    if (!transactions.length) {
      body.append(el("tr", {}, el("td", { colspan: "5", class: "empty", text: "No transactions this month." })));
      return;
    }
    for (const t of transactions) {
      body.append(el("tr", {},
        el("td", { text: t.date }),
        el("td", { text: t.description || "—" }),
        el("td", { text: t.category }),
        el("td", { class: "num" + (t.type === "income" ? " income" : ""), text: (t.type === "income" ? "+" : "") + money(t.amount, cur()) }),
        el("td", {}, el("button", { class: "btn small", type: "button", "aria-label": "Delete transaction", text: "Delete",
          onclick: guard(async () => { await api(`/api/transactions/${t.id}`, { method: "DELETE" }); await load(); }) }))));
    }
  }

  // -------------------------------------------------------------- render
  function render() {
    const d = state.data;
    $("empty").hidden = d.has_data;
    renderKpis(d);
    renderCharts(d);
    renderBudgets(d);
    renderSuggestions(d);
    renderAnomalies(d);
    renderRecurring(d);
    renderPlan(d);
    renderGoals(d);
    fillCategorySelects(d);
  }

  function kpi(label, value, note, noteClass = "") {
    return el("div", { class: "kpi" }, el("div", { class: "label", text: label }),
      el("div", { class: "value", text: value }), el("div", { class: "note " + noteClass, text: note || "" }));
  }

  function renderKpis(d) {
    const s = d.summary, f = d.forecast, c = d.currency;
    const change = s.expense_change_pct;
    const changeNote = change == null ? "no previous month" : `${change > 0 ? "▲" : "▼"} ${Math.abs(change)}% vs last month`;
    const forecastNote = f.is_current
      ? `${f.days_left} days left · ${money(f.daily_average, c)}/day so far`
      : "month closed";
    clear($("kpis")).append(
      kpi("Income", money(s.income, c), ""),
      kpi("Spent", money(s.expense, c), changeNote, change > 0 ? "up" : change < 0 ? "down" : ""),
      kpi("Saved", money(s.saved, c), `${s.savings_rate}% savings rate`, s.saved < 0 ? "up" : ""),
      kpi(f.is_current ? "Projected spend" : "Total spend", money(f.projected, c), forecastNote),
      kpi("Health score", `${d.health.score}/100`, d.health.label),
    );
  }

  function css(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }

  function drawChart(key, canvasId, config) {
    if (typeof Chart === "undefined") {
      const holder = $(canvasId).parentElement;
      clear(holder).append(el("p", { class: "chart-note", text: "Charts need internet access to load Chart.js (see README for offline use)." }));
      return;
    }
    if (state.charts[key]) state.charts[key].destroy();
    state.charts[key] = new Chart($(canvasId), config);
  }

  function renderCharts(d) {
    const c = d.currency;
    const text = css("--muted") || "#667085";
    const grid = css("--line") || "#e4e7ec";
    const base = { responsive: true, maintainAspectRatio: false, animation: false };
    const axes = {
      x: { ticks: { color: text }, grid: { display: false } },
      y: { ticks: { color: text, callback: (v) => money(v, c) }, grid: { color: grid } },
    };

    drawChart("cat", "chCategory", {
      type: "doughnut",
      data: { labels: d.breakdown.map((r) => r.category),
        datasets: [{ data: d.breakdown.map((r) => r.amount), backgroundColor: d.breakdown.map((_, i) => PALETTE[i % PALETTE.length]), borderWidth: 0 }] },
      options: { ...base, cutout: "62%", plugins: {
        legend: { position: "right", labels: { color: text, boxWidth: 12 } },
        tooltip: { callbacks: { label: (ctx) => ` ${ctx.label}: ${money(ctx.parsed, c)} (${d.breakdown[ctx.dataIndex].share}%)` } } } },
    });

    drawChart("trend", "chTrend", {
      type: "bar",
      data: { labels: d.trend.map((r) => r.month),
        datasets: [
          { label: "Income", data: d.trend.map((r) => r.income), backgroundColor: "#2f9e77", borderRadius: 4 },
          { label: "Spending", data: d.trend.map((r) => r.expense), backgroundColor: "#e08a3c", borderRadius: 4 }] },
      options: { ...base, scales: axes, plugins: { legend: { labels: { color: text } },
        tooltip: { callbacks: { label: (ctx) => ` ${ctx.dataset.label}: ${money(ctx.parsed.y, c)}` } } } },
    });

    drawChart("daily", "chDaily", {
      type: "line",
      data: { labels: d.daily.map((r) => r.day),
        datasets: [{ label: "Spending", data: d.daily.map((r) => r.amount), borderColor: "#3b6fb6",
          backgroundColor: "rgba(59,111,182,.15)", fill: true, tension: .3, pointRadius: 2 }] },
      options: { ...base, scales: axes, plugins: { legend: { display: false },
        tooltip: { callbacks: { title: (items) => `Day ${items[0].label}`, label: (ctx) => ` ${money(ctx.parsed.y, c)}` } } } },
    });
  }

  function renderBudgets(d) {
    const box = clear($("budgets"));
    if (!d.budgets.length) {
      box.append(el("p", { class: "empty", text: "No budgets yet. Pick a category below and set a monthly limit." }));
      return;
    }
    for (const b of d.budgets) {
      box.append(el("div", { class: "item" },
        el("div", { class: "top" }, el("span", { text: b.category }),
          el("span", { text: `${money(b.spent, d.currency)} / ${money(b.limit, d.currency)} · ${Math.round(b.pct)}%` })),
        el("div", { class: `bar ${b.status}`, role: "progressbar", "aria-valuenow": Math.round(b.pct), "aria-valuemin": "0", "aria-valuemax": "100",
          "aria-label": `${b.category} budget used` }, el("i", { style: `width:${Math.min(b.pct, 100)}%` }))));
    }
  }

  function renderSuggestions(d) {
    $("potential").textContent = d.potential_monthly_saving > 0 ? `Could save ~${money(d.potential_monthly_saving, d.currency)}/mo` : "";
    const list = clear($("suggestions"));
    if (!d.suggestions.length) { list.append(el("li", { class: "empty", text: "Add some transactions to get suggestions." })); return; }
    for (const s of d.suggestions) {
      list.append(el("li", { class: s.severity }, el("strong", { text: s.title }), el("span", { text: s.detail })));
    }
  }

  function renderAnomalies(d) {
    const list = clear($("anomalies"));
    if (!d.anomalies.length) { list.append(el("li", { class: "empty", text: "Nothing unusual this month." })); return; }
    for (const a of d.anomalies) {
      list.append(el("li", { class: "medium" },
        el("strong", { text: `${a.description || a.category} — ${money(a.amount, d.currency)}` }),
        el("span", { text: `${a.date} · ${a.ratio}× your typical ${a.category} spend of ${money(a.typical, d.currency)}` })));
    }
  }

  function renderRecurring(d) {
    const list = clear($("recurring"));
    if (!d.recurring.length) { list.append(el("li", { class: "empty", text: "No recurring payments detected yet (needs 3+ months of data)." })); return; }
    for (const r of d.recurring.slice(0, 8)) {
      list.append(el("li", { class: r.essential ? "low" : "medium" },
        el("strong", { text: `${r.name} — ${money(r.monthly_cost, d.currency)}/mo` }),
        el("span", { text: `${r.category} · ${money(r.annual_cost, d.currency)}/year${r.essential ? " · essential" : ""}` })));
    }
  }

  function planBar(label, pct, target, amount, c, higherIsBetter) {
    const good = higherIsBetter ? pct >= target : pct <= target;
    return el("div", { class: "item" },
      el("div", { class: "top" }, el("span", { text: label }),
        el("span", { text: `${pct}% (${money(amount, c)}) · target ${higherIsBetter ? "≥" : "≤"}${target}%` })),
      el("div", { class: "bar target-bar " + (good ? "ok" : "warning") },
        el("i", { style: `width:${Math.min(Math.max(pct, 0), 100)}%` }),
        el("span", { class: "marker", style: `left:${target}%` })));
  }

  function renderPlan(d) {
    const p = d.plan, c = d.currency, box = clear($("plan"));
    if (!p.income) {
      box.append(el("p", { class: "empty", text: "Add this month's income to see your 50/30/20 plan." }));
    } else {
      box.append(
        planBar("Needs (rent, groceries, bills, health…)", p.needs_pct, 50, p.needs, c, false),
        planBar("Wants (dining, shopping, fun…)", p.wants_pct, 30, p.wants, c, false),
        planBar("Savings", p.savings_pct, 20, p.savings, c, true),
        el("p", { class: "hint", text: `Recommended monthly saving: ${money(p.recommended_monthly_saving, c)}` }));
    }
    const list = clear($("scenarios"));
    if (!p.scenarios.length) { list.append(el("li", { class: "empty", text: "Scenarios appear once you have flexible spending." })); return; }
    for (const s of p.scenarios) {
      list.append(el("li", {}, el("span", { text: s.label }), el("strong", { text: `+${money(s.monthly, c)}/mo · ${money(s.yearly, c)}/yr` })));
    }
  }

  function renderGoals(d) {
    const box = clear($("goals")), c = d.currency;
    if (!d.plan.goals.length) { box.append(el("p", { class: "empty", text: "No goals yet. Add one below — e.g. emergency fund, bike, trip." })); return; }
    for (const g of d.plan.goals) {
      let note;
      if (g.remaining === 0) note = "🎉 Goal reached!";
      else if (g.months_needed == null) note = "Increase your monthly savings to reach this goal.";
      else note = `About ${g.months_needed} month${g.months_needed === 1 ? "" : "s"} at your current savings pace`;
      if (g.required_monthly != null) {
        note += ` · need ${money(g.required_monthly, c)}/mo for the deadline (${g.on_track ? "on track" : "behind"})`;
      }
      box.append(el("div", { class: "item" },
        el("div", { class: "top" }, el("strong", { text: g.name }),
          el("span", { text: `${money(g.saved_amount, c)} / ${money(g.target_amount, c)} · ${Math.round(g.progress)}%` })),
        el("div", { class: "bar ok", role: "progressbar", "aria-valuenow": Math.round(g.progress), "aria-valuemin": "0", "aria-valuemax": "100",
          "aria-label": `${g.name} progress` }, el("i", { style: `width:${Math.min(g.progress, 100)}%` })),
        el("p", { class: "hint", text: note }),
        el("div", { class: "inline" },
          el("button", { class: "btn small", type: "button", text: "+ Add money", onclick: guard(async () => {
            const raw = prompt(`How much did you add to "${g.name}"?`);
            if (raw === null) return;
            await api(`/api/goals/${g.id}`, { method: "PATCH", json: { add_amount: Number(raw) } });
            await load();
          }) }),
          el("button", { class: "btn small", type: "button", text: "Delete", onclick: guard(async () => {
            if (!confirm(`Delete goal "${g.name}"?`)) return;
            await api(`/api/goals/${g.id}`, { method: "DELETE" });
            await load();
          }) }))));
    }
  }

  function fillCategorySelects(d) {
    const budgetSel = $("budgetCat");
    if (!budgetSel.options.length) {
      for (const c of d.categories) budgetSel.append(el("option", { value: c, text: c }));
    }
    refreshTxCategories();
  }

  function refreshTxCategories() {
    if (!state.data) return;
    const sel = $("txCat"), type = $("txType").value;
    const previous = sel.value;
    clear(sel);
    if (type === "expense") {
      sel.append(el("option", { value: "", text: "✨ Auto-detect" }));
      for (const c of state.data.categories) sel.append(el("option", { value: c, text: c }));
    } else {
      for (const c of state.data.income_categories) sel.append(el("option", { value: c, text: c }));
    }
    if ([...sel.options].some((o) => o.value === previous)) sel.value = previous;
    $("catHint").hidden = type !== "expense";
  }

  // -------------------------------------------------------------- events
  function bind() {
    $("monthPicker").addEventListener("change", guard(async (e) => {
      if (!e.target.value) return;
      state.month = e.target.value;
      await load();
    }));

    $("txType").addEventListener("change", refreshTxCategories);

    let timer;
    $("txDesc").addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(guard(async () => {
        const description = $("txDesc").value.trim();
        if ($("txType").value !== "expense" || !description) { $("catHint").textContent = "Leave on “Auto-detect” and the AI will pick a category."; return; }
        const r = await api("/api/categorize", { method: "POST", json: { description } });
        $("catHint").textContent = r.method === "none"
          ? "Couldn't guess a category yet — you can pick one yourself."
          : `AI suggests: ${r.category} (${Math.round(r.confidence * 100)}% sure)`;
      }), 350);
    });

    $("txnForm").addEventListener("submit", guard(async (e) => {
      e.preventDefault();
      const created = await api("/api/transactions", { method: "POST", json: {
        type: $("txType").value, date: $("txDate").value, amount: $("txAmount").value,
        description: $("txDesc").value, category: $("txCat").value } });
      e.target.reset();
      $("txDate").value = TODAY;
      toast(`Saved under “${created.category}”`);
      state.month = created.date.slice(0, 7);
      $("monthPicker").value = state.month;
      await load();
    }));

    $("budgetForm").addEventListener("submit", guard(async (e) => {
      e.preventDefault();
      await api("/api/budgets", { method: "PUT", json: { category: $("budgetCat").value, monthly_limit: $("budgetLimit").value } });
      $("budgetLimit").value = "";
      await load();
    }));

    $("goalForm").addEventListener("submit", guard(async (e) => {
      e.preventDefault();
      await api("/api/goals", { method: "POST", json: { name: $("goalName").value, target_amount: $("goalTarget").value,
        deadline: $("goalDeadline").value || null } });
      e.target.reset();
      await load();
    }));

    $("chatForm").addEventListener("submit", guard(async (e) => {
      e.preventDefault();
      const input = $("chatInput"), message = input.value.trim();
      if (!message) return;
      const log = $("chatLog");
      log.append(el("div", { class: "msg me", text: message }));
      input.value = "";
      const pending = el("div", { class: "msg bot", text: "Thinking…" });
      log.append(pending);
      log.scrollTop = log.scrollHeight;
      try {
        const r = await api("/api/chat", { method: "POST", json: { message, month: state.month } });
        pending.textContent = r.reply;
        if (r.note) pending.append(el("small", { text: r.note }));
      } catch (err) {
        pending.textContent = "Sorry, I couldn't answer that: " + err.message;
      }
      log.scrollTop = log.scrollHeight;
    }));

    $("btnDemo").addEventListener("click", guard(async () => {
      await api("/api/demo-data", { method: "POST" });
      toast("Demo data loaded");
      await load();
    }));

    $("btnClear").addEventListener("click", guard(async () => {
      if (!confirm("Delete ALL transactions, budgets and goals? This cannot be undone.")) return;
      await api("/api/clear", { method: "POST", json: { confirm: "DELETE" } });
      await load();
    }));

    $("csvFile").addEventListener("change", guard(async (e) => {
      const file = e.target.files[0];
      if (!file) return;
      const form = new FormData();
      form.append("file", file);
      const r = await api("/api/import", { method: "POST", form });
      e.target.value = "";
      toast(`Imported ${r.imported} rows` + (r.skipped ? `, skipped ${r.skipped} (${r.errors[0]})` : ""));
      await load();
    }));
  }

  // ---------------------------------------------------------------- init
  document.addEventListener("DOMContentLoaded", () => {
    state.month = THIS_MONTH;
    $("monthPicker").value = THIS_MONTH;
    $("txDate").value = TODAY;
    $("chatLog").append(el("div", { class: "msg bot", text: "Hi! Ask me how to save more, about your subscriptions, budgets, or your month-end forecast." }));
    bind();
    guard(load)();
  });
})();
