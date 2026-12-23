/* Legacy to Lakehouse: cutover readiness board. Reads data/<dataset>.json written by `python -m lakehouse`. */
(function () {
  "use strict";
  var app = document.getElementById("app");
  var REPO = document.body.getAttribute("data-repo");
  var ICONS = {
    cutover: '<path d="M2.5 8.5l3 3 8-8"/><path d="M13.5 9v4.5h-11v-11H9"/>',
    loads: '<circle cx="8" cy="8" r="5.8"/><path d="M8 4.8V8l2.2 1.6"/>',
    recalls: '<path d="M10.2 2.4a3.2 3.2 0 0 0-3.9 4.1L2.4 10.4a1.4 1.4 0 0 0 2 2l3.9-3.9a3.2 3.2 0 0 0 4.1-3.9l-1.9 1.9-1.6-.5-.5-1.6z"/>',
    valuation: '<path d="M2.5 13.5h11"/><path d="M4 13V8.5M8 13V3.5M12 13V6.5"/>',
    pipeline: '<path d="M8 2.2l5.8 3L8 8.2 2.2 5.2z"/><path d="M2.2 8L8 11l5.8-3"/><path d="M2.2 10.8L8 13.8l5.8-3"/>'
  };
  var DATASETS = {
    funds: {
      label: "Fund operations", source: "Fund operations DB", schema: "funds", view: "valuation",
      foot: "Larkspur Funds is fictional and all data is synthetic. The 8 bad prices were planted to test the checks.",
      fix: "Get a vendor or fair-value price for the 5 bonds and correct the 3 future dates in the legacy system. The next nightly load picks them up.",
      history: { name: "Rating history", tour: "Rating changes kept as SCD Type 2", help: "credit rating and status", key: "security_id", cols: [["credit_rating", "Rating"], ["status", "Status"]], label: "Security" },
      about: ["Larkspur Funds, its funds, issuers and clients are fictional and every row is synthetic. The table shapes follow a typical fund operations setup: security master, vendor prices, positions, trades and client accounts.",
        "business days of prices, trades and account changes were simulated after the initial full load. 8 bad price rows were planted on purpose: 5 zero prices and 3 keyed with next year's date.",
        "The lakehouse values each position at the newest valid price and flags it as stale when that price is older than the valuation date. The legacy report uses the latest-dated price, bad rows included."]
    },
    recalls: {
      label: "Vehicle recalls", source: "Recall operations DB", schema: "l2l", view: "recalls",
      foot: "Recalls are real NHTSA data. Dealers, owners and repairs are synthetic.",
      fix: "Fix these rows in the legacy system, or agree a rule change with the data owner. The next nightly load picks them up.",
      history: { name: "Dealer history", tour: "Dealer history kept as SCD Type 2", help: "dealer region and status", key: "dealer_code", cols: [["region", "Region"], ["status", "Status"]], label: "Dealer" },
      about: ["Recalls and complaints are real NHTSA data for GM vehicles, model years 2021 to 2025. Dealers, owners and repair orders are synthetic and every person is fictional.",
        "nightly loads were simulated after the initial full load. 8 bad repair orders were planted in the legacy data on purpose.",
        "Campaign rankings include recalls with 20 or more vehicles."]
    }
  };
  var ALL_VIEWS = [
    { id: "cutover", name: "Cutover readiness",
      help: "Compare each legacy table with its lakehouse copy. A table is ready for cutover only when no rows are missing, extra or changed. Click any row to see its data contract and what is blocking it." },
    { id: "loads", name: "Nightly loads",
      help: "Each night only rows whose updated_at changed are extracted and merged. Compare a nightly load with a full reload, then review every load below." },
    { id: "valuation", name: "Fund valuation", only: "funds",
      help: "Each fund valued twice: by the legacy report and from the lakehouse gold layer. Open Price exceptions to see the 8 rows behind every difference." },
    { id: "recalls", name: "Recall completion", only: "recalls",
      help: "Recall campaigns and dealers with the lowest share of affected vehicles repaired, built from the gold layer. Switch between campaigns and dealers with the tabs." },
    { id: "pipeline", name: "Pipeline",
      help: "Row counts in every layer of the medallion pipeline, and the changes kept as SCD Type 2 history." }
  ];
  var state = { run: null, data: dataFromUrl(), view: null, fundsTab: "funds", open: {}, opened: false, q: "", status: "all",
                recallsTab: "campaigns", pipelineTab: "layers" };

  state.view = viewFromHash();

  function dataFromUrl() { var d = new URLSearchParams(location.search).get("data"); return DATASETS[d] ? d : "funds"; }
  function ds() { return DATASETS[state.data]; }
  function views() { return ALL_VIEWS.filter(function (v) { return !v.only || v.only === state.data; }); }
  function money(n) { return (n < 0 ? "-$" : "$") + Math.abs(n).toLocaleString("en-US", { maximumFractionDigits: 0 }); }
  function millions(n) { return n >= 1e9 ? "$" + (n / 1e9).toFixed(1) + "B" : "$" + (n / 1e6).toFixed(1) + "M"; }

  function el(tag, attrs, children) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (v === null || v === undefined || v === false) return;
      if (k === "text") n.textContent = v;
      else if (k === "html") n.innerHTML = v;
      else if (k === "class") n.className = v;
      else if (k.indexOf("on") === 0) n.addEventListener(k.slice(2), v);
      else n.setAttribute(k, v === true ? "" : v);
    });
    (children || []).forEach(function (c) {
      if (c === null || c === undefined || c === false) return;
      n.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
    });
    return n;
  }
  function svg(paths, cls) { return el("span", { class: cls || null, "aria-hidden": "true", html: '<svg viewBox="0 0 16 16">' + paths + "</svg>" }).firstChild; }
  function fmt(n) { return n === null || n === undefined ? "-" : Number(n).toLocaleString("en-US"); }
  function pct(x) { return (Math.round(x * 1000) / 10).toFixed(1) + "%"; }
  function bar(fraction, light) {
    return el("div", { class: "bar" + (light ? " light" : ""), role: "img", "aria-label": pct(fraction) },
      [el("span", { style: "width:" + Math.max(0, Math.min(100, fraction * 100)).toFixed(1) + "%" })]);
  }
  function numCell(n) { return el("td", { class: "num" + (n === 0 ? " zero" : ""), text: fmt(n) }); }
  function table(head, rows, numericCols) {
    numericCols = numericCols || [];
    return el("div", { class: "grid-wrap" }, [el("table", { class: "grid" }, [
      el("thead", {}, [el("tr", {}, head.map(function (h, i) {
        return el("th", { class: numericCols.indexOf(i) >= 0 ? "num" : null, text: h, scope: "col" });
      }))]),
      el("tbody", {}, rows)])]);
  }
  function tabs(key, options) {
    return el("div", { class: "tabs", role: "tablist" }, options.map(function (o) {
      return el("button", { type: "button", role: "tab", "aria-selected": state[key] === o[0] ? "true" : "false",
        onclick: function () { state[key] = o[0]; render(); }, text: o[1] });
    }));
  }
  function blockedTables() { return state.run ? state.run.reconciliation.filter(function (r) { return r.status !== "ready"; }) : []; }
  function view() { return views().filter(function (v) { return v.id === state.view; })[0]; }

  /* Routing: side nav driven by the URL hash */
  function viewFromHash() {
    var h = (location.hash || "").replace("#", "");
    return views().some(function (v) { return v.id === h; }) ? h : "cutover";
  }
  function go(id, openKey) {
    if (openKey) state.open[openKey] = true;
    if (location.hash.replace("#", "") !== id) history.pushState(null, "", "#" + id);
    state.view = id;
    render();
    var n = openKey && document.getElementById("row-" + openKey);
    if (n) n.scrollIntoView({ behavior: "smooth", block: "center" });
    else window.scrollTo({ top: 0 });
  }
  window.addEventListener("popstate", function () {
    var d = dataFromUrl();
    if (d !== state.data) { state.data = d; state.view = viewFromHash(); reset(); load(); return; }
    state.view = viewFromHash(); render();
  });
  function reset() { state.run = null; state.open = {}; state.opened = false; state.q = ""; state.status = "all"; }
  function switchData(id) {
    if (id === state.data) return;
    var next = state.view === "valuation" || state.view === "recalls" ? DATASETS[id].view : state.view;
    state.data = id; state.view = next; reset();
    history.pushState(null, "", (id === "funds" ? location.pathname : "?data=" + id) + "#" + next);
    load();
  }
  function renderSwitch() {
    var w = document.getElementById("datasets");
    w.innerHTML = "";
    Object.keys(DATASETS).forEach(function (id) {
      w.appendChild(el("button", { type: "button", "aria-pressed": id === state.data ? "true" : "false", text: DATASETS[id].label,
        onclick: function () { switchData(id); } }));
    });
  }

  function renderNav() {
    renderSwitch();
    var nav = document.getElementById("nav");
    nav.innerHTML = "";
    var nBlocked = blockedTables().length;
    views().forEach(function (v, i) {
      if (i === 1) nav.appendChild(el("div", { class: "rule", role: "presentation" }));
      nav.appendChild(el("a", { href: "#" + v.id, "aria-current": state.view === v.id ? "page" : null,
        onclick: function (e) { e.preventDefault(); go(v.id); } },
        [svg(ICONS[v.id]), v.name, v.id === "cutover" && nBlocked ? el("span", { class: "count", title: nBlocked + " blocked", text: String(nBlocked) }) : null]));
    });
    document.title = "Legacy to Lakehouse · " + view().name;
  }

  /* Overflow menu in the top bar: every secondary action lives here */
  var closeMenu = null;
  document.addEventListener("mousedown", function (e) { if (closeMenu) closeMenu(e); });
  function renderMenu() {
    var wrap = document.getElementById("more");
    wrap.innerHTML = "";
    if (!state.run) return;
    var menu, btn;
    function close(focusBtn) { if (menu) { menu.remove(); menu = null; btn.setAttribute("aria-expanded", "false"); if (focusBtn) btn.focus(); } }
    function item(label, fn) {
      return el("button", { type: "button", role: "menuitem", tabindex: "-1", text: label, onclick: function () { close(false); fn(); } });
    }
    function open() {
      var b = blockedTables()[0];
      var items = [el("div", { class: "group", text: "Guided tour" })];
      if (b) items.push(item("Why " + b.table + " is blocked", function () { state.q = ""; state.status = "all"; go("cutover", b.table); }));
      items.push(item("Nightly load vs. full reload", function () { go("loads"); }));
      if (state.data === "funds") {
        items.push(item("Funds the legacy report misvalues", function () { state.fundsTab = "funds"; go("valuation"); }));
        items.push(item("The 8 price rows behind it", function () { state.fundsTab = "exceptions"; go("valuation"); }));
      } else items.push(item("Recalls with the fewest repairs done", function () { state.recallsTab = "campaigns"; go("recalls"); }));
      items.push(item(ds().history.tour, function () { state.pipelineTab = "history"; go("pipeline"); }));
      items.push(el("div", { class: "sep" }));
      items.push(item("About this data", about));
      items.push(item("Reload latest run", load));
      items.push(el("a", { role: "menuitem", tabindex: "-1", href: REPO, target: "_blank", rel: "noopener", text: "Source code on GitHub ↗" }));
      menu = el("div", { class: "menu", role: "menu", "aria-label": "More actions",
        onkeydown: function (e) {
          var list = Array.prototype.slice.call(menu.querySelectorAll('[role="menuitem"]'));
          var i = list.indexOf(document.activeElement);
          if (e.key === "ArrowDown") { e.preventDefault(); list[(i + 1) % list.length].focus(); }
          else if (e.key === "ArrowUp") { e.preventDefault(); list[(i - 1 + list.length) % list.length].focus(); }
          else if (e.key === "Escape") { e.preventDefault(); close(true); }
          else if (e.key === "Tab") close(false);
        } }, items);
      wrap.appendChild(menu);
      btn.setAttribute("aria-expanded", "true");
      menu.querySelector('[role="menuitem"]').focus();
    }
    btn = el("button", { type: "button", class: "dots", "aria-label": "More actions", "aria-haspopup": "menu", "aria-expanded": "false",
      text: "···", onclick: function () { menu ? close(false) : open(); } });
    wrap.appendChild(btn);
    closeMenu = function (e) { if (menu && !wrap.contains(e.target)) close(false); };
  }

  function about() {
    var d = document.getElementById("about");
    var s = state.run.summary;
    d.innerHTML = "";
    d.appendChild(el("button", { type: "button", class: "x", "aria-label": "Close", text: "✕", onclick: function () { d.close(); } }));
    d.appendChild(el("h2", { id: "aboutTitle", text: "About this data" }));
    [
      ds().about[0],
      s.nights + " " + ds().about[1],
      "Legacy SQLite database → nightly watermark extract to the landing zone → PySpark bronze, silver and gold → reconciliation against a key-and-hash snapshot of the legacy system. Spark " + state.run.spark_version + ".",
      "Bronze holds raw text exactly as landed and is access-restricted because it holds raw PII. Silver is typed, validated, deduplicated and merged, with PII hashed, bad rows quarantined and history kept as SCD Type 2. Gold holds the business tables.",
      "Rows processed is what drives cloud compute cost at scale; at this demo's size, Spark's fixed work per table means a nightly load is not faster than a full reload.",
      ds().about[2]
    ].forEach(function (t) { d.appendChild(el("p", { text: t })); });
    d.showModal();
  }

  function exportCsv() {
    var head = ["table", "source", "legacy_rows", "lakehouse_rows", "missing", "extra", "changed", "status"];
    var lines = [head.join(",")].concat(state.run.reconciliation.map(function (r) {
      return [r.table, '"' + state.run.contracts[r.table].source.replace(/"/g, '""') + '"', r.legacy_rows, r.lakehouse_rows,
        r.missing, r.extra, r.changed, r.status].join(",");
    }));
    var a = el("a", { href: URL.createObjectURL(new Blob([lines.join("\n") + "\n"], { type: "text/csv" })),
      download: "cutover-readiness-" + state.data + "-" + String(state.run.generated_at).slice(0, 10) + ".csv" });
    document.body.appendChild(a); a.click(); a.remove();
  }

  function kpis() {
    var s = state.run.summary;
    function kpi(label, value, of) {
      return el("div", { class: "kpi" }, [el("div", { class: "label", text: label }), value, of ? el("div", { class: "of", text: of }) : null]);
    }
    return el("section", { class: "kpis", "aria-label": "Migration status" }, [
      kpi("Tables ready for cutover", el("div", { class: "value" + (s.tables_ready < s.tables ? " alert" : "") }, [String(s.tables_ready), el("small", { text: " / " + s.tables })]),
          s.tables_ready < s.tables ? (s.tables - s.tables_ready) + " blocked" : "All tables match"),
      kpi("Legacy rows matched", el("div", { class: "value", text: (Math.floor(s.rows_matched / s.rows_legacy * 10000) / 100).toFixed(2) + "%" }),
          fmt(s.rows_matched) + " of " + fmt(s.rows_legacy)),
      kpi("Rows per nightly load", el("div", { class: "value", text: fmt(s.nightly_rows_avg) }), s.rows_saved_pct + "% fewer than a full reload"),
      state.data === "funds"
        ? kpi("Legacy valuation error", el("div", { class: "value", text: millions(s.value_misstated) }), "Across " + s.funds_misvalued + " of " + s.funds + " funds")
        : kpi("PII columns hashed", el("div", { class: "value", text: String(s.pii_columns_hashed) }), "Before the silver layer")
    ]);
  }

  function cutover() {
    var contracts = state.run.contracts;
    var q = state.q.trim().toLowerCase();
    var rec = state.run.reconciliation.filter(function (r) {
      var okStatus = state.status === "all" || (state.status === "blocked") === (r.status !== "ready");
      var okText = !q || r.table.toLowerCase().indexOf(q) >= 0 || contracts[r.table].source.toLowerCase().indexOf(q) >= 0;
      return okStatus && okText;
    });
    var rows = [];
    rec.forEach(function (r) {
      var open = !!state.open[r.table];
      var toggle = function () { state.open[r.table] = !open; render(); };
      var blocked = r.status !== "ready";
      rows.push(el("tr", { id: "row-" + r.table, class: "row click" + (open ? " is-open" : ""), onclick: toggle }, [
        el("td", { class: "key" }, [r.table, el("div", { class: "sub", text: contracts[r.table].source })]),
        numCell(r.legacy_rows), numCell(r.lakehouse_rows), numCell(r.missing), numCell(r.extra), numCell(r.changed),
        el("td", {}, [el("span", { class: "status " + (blocked ? "blocked" : "ok"), text: blocked ? "Blocked" : "Ready" })]),
        el("td", { style: "text-align:right;width:40px" }, [el("button", { type: "button", class: "chev", "aria-expanded": open ? "true" : "false",
          "aria-label": (open ? "Hide details for " : "Show details for ") + r.table,
          onclick: function (e) { e.stopPropagation(); toggle(); } }, [svg('<path d="M6 3.5L10.5 8 6 12.5"/>')])])
      ]));
      if (open) rows.push(el("tr", { class: "detail" }, [el("td", { colspan: "8" }, [detail(r, contracts[r.table])])]));
    });
    var toolbar = el("div", { class: "toolbar" }, [
      el("label", { class: "search" }, [svg('<circle cx="7" cy="7" r="4.5"/><path d="M10.5 10.5L14 14"/>'),
        el("input", { id: "filter", type: "text", placeholder: "Filter tables", "aria-label": "Filter tables", value: state.q,
          oninput: function (e) { state.q = e.target.value; render(); } })]),
      (function () {
        var s = el("select", { id: "statusFilter", "aria-label": "Status", onchange: function (e) { state.status = e.target.value; render(); } },
          [["all", "Status: All"], ["blocked", "Blocked"], ["ready", "Ready"]].map(function (o) {
            return el("option", { value: o[0], text: o[1], selected: state.status === o[0] });
          }));
        return s;
      })(),
      el("div", { class: "grow" }),
      el("button", { type: "button", class: "btn", text: "Export sign-off CSV", onclick: exportCsv })
    ]);
    var body = rows.length
      ? table(["Table", "Legacy rows", "Lakehouse rows", "Missing", "Extra", "Changed", "Status", ""], rows, [1, 2, 3, 4, 5])
      : el("div", { class: "empty" }, ["No tables match these filters. ",
          el("button", { type: "button", class: "link", text: "Clear filters", onclick: function () { state.q = ""; state.status = "all"; render(); } })]);
    return el("section", { "aria-label": "Tables" }, [kpis(), toolbar, body]);
  }

  function detail(r, c) {
    var left;
    if (r.status !== "ready") {
      var reasons = [];
      if (r.missing) reasons.push(fmt(r.missing) + " legacy rows are not in the lakehouse" +
        (r.quarantine_reasons.length ? ". They were quarantined for breaking: " + r.quarantine_reasons.map(function (q) { return q.rule + " (" + q.rows + ")"; }).join(", ") + "." : "."));
      if (r.extra) reasons.push(fmt(r.extra) + " lakehouse rows no longer exist in the legacy system.");
      if (r.changed) reasons.push(fmt(r.changed) + " rows have different values in the two systems.");
      var sql = "SELECT * FROM workspace." + ds().schema + "_silver.quarantine WHERE table_name = '" + r.table + "'";
      var facts = [el("dt", { text: "Blocked by" }), el("dd", {}, reasons.map(function (t) { return el("div", { text: t }); }))];
      Object.keys(r.samples).forEach(function (k) {
        facts.push(el("dt", { text: "Example " + k }), el("dd", {}, [el("code", { text: r.samples[k].join(", ") })]));
      });
      facts.push(el("dt", { text: "Next step" }), el("dd", { text: ds().fix }));
      var copyBtn = el("button", { type: "button", class: "copy", text: "Copy", onclick: function (e) {
        e.stopPropagation();
        var done = function () { copyBtn.textContent = "Copied"; setTimeout(function () { copyBtn.textContent = "Copy"; }, 1400); };
        if (navigator.clipboard) navigator.clipboard.writeText(sql).then(done, function () {}); } });
      facts.push(el("dt", { text: "Inspect" }), el("dd", {}, [el("div", { class: "query" }, [el("pre", { text: sql }), copyBtn])]));
      left = el("dl", { class: "facts" }, facts);
    } else {
      left = el("dl", { class: "facts" }, [el("dt", { text: "Reconciled" }),
        el("dd", { text: "Every legacy key is in the lakehouse with the same row hash." })]);
    }
    var contract = el("dl", { class: "facts" }, [
      el("dt", { text: "Primary key" }), el("dd", {}, [el("code", { text: c.primary_key.join(", ") })]),
      el("dt", { text: "Incremental by" }), el("dd", {}, [el("code", { text: c.watermark }), el("div", { class: "sub", text: "Last value " + (r.watermark || "-") })]),
      el("dt", { text: "PII hashed" }), el("dd", { text: c.pii.length ? c.pii.join(", ") + " (SHA-256)" : "None" }),
      c.scd2.length ? el("dt", { text: "SCD Type 2" }) : null, c.scd2.length ? el("dd", { text: c.scd2.join(", ") }) : null,
      el("dt", { text: "Quality rules" }), el("dd", { text: c.expectations.length ? c.expectations.join(", ") : "None" })
    ]);
    return el("div", { class: "detail-grid", onclick: function (e) { e.stopPropagation(); } }, [left, contract]);
  }

  function loads() {
    var s = state.run.summary;
    var maxRows = Math.max(s.full_reload_rows, s.nightly_rows_avg);
    var compare = el("div", { class: "compare", role: "group", "aria-label": "Nightly load compared with a full reload" }, [
      el("div", { class: "grp", text: "Rows processed" }),
      el("span", { text: "Nightly incremental" }), bar(s.nightly_rows_avg / maxRows), el("span", { class: "num", text: fmt(s.nightly_rows_avg) }),
      el("span", { text: "Full reload" }), bar(s.full_reload_rows / maxRows, true), el("span", { class: "num", text: fmt(s.full_reload_rows) })
    ]);
    var rows = state.run.batches.map(function (b) {
      var sum = function (k) { return b.tables.reduce(function (a, t) { return a + (t[k] || 0); }, 0); };
      return el("tr", { class: "row" }, [
        el("td", { class: "key", text: b.batch_id === 0 ? "Initial" : "Night " + b.batch_id }),
        el("td", { text: b.mode === "full" ? "Full" : "Incremental" }),
        numCell(b.rows_processed), numCell(sum("inserted")), numCell(sum("updated")), numCell(sum("deleted")), numCell(sum("quarantined")),
        el("td", { class: "num", text: b.load_seconds.toFixed(1) }),
        el("td", { class: "num", text: b.reconcile_seconds.toFixed(1) })
      ]);
    });
    return el("section", { "aria-label": "Nightly loads" }, [compare,
      el("p", { class: "aside note", text: "Rows processed is what drives cost at scale. At this size it does not save time: a full reload took " + s.full_reload_seconds.toFixed(1) + " seconds, because Spark's fixed work per table outweighs the rows saved." }),
      table(["Load", "Type", "Rows landed", "Inserted", "Updated", "Deleted", "Quarantined", "Load (s)", "Reconcile (s)"], rows, [2, 3, 4, 5, 6, 7, 8])]);
  }

  function recalls() {
    var g = state.run.gold;
    var s = state.run.summary;
    var body;
    if (state.recallsTab === "campaigns") {
      var rows = g.lowest_completion_campaigns.map(function (c) {
        return el("tr", { class: "row" }, [
          el("td", { class: "key" }, [c.campaign_number, el("div", { class: "sub", text: "Reported " + c.reported })]),
          el("td", {}, [c.component_group, c.park_it ? el("div", { style: "margin-top:4px" }, [el("span", { class: "status blocked", style: "font-size:12px", text: "Park it" })]) : null]),
          el("td", { style: "max-width:420px" }, [el("span", { class: "sub", text: c.summary + (c.summary.length >= 240 ? "…" : "") })]),
          numCell(c.vehicles_affected), numCell(c.vehicles_repaired),
          el("td", { style: "min-width:120px" }, [bar(c.completion_rate), el("div", { class: "pct", text: pct(c.completion_rate) })])
        ]);
      });
      body = rows.length ? table(["Campaign", "Component", "Defect", "Vehicles", "Repaired", "Completion"], rows, [3, 4]) : el("p", { class: "empty", text: "No recall campaigns in this run." });
    } else {
      var drows = g.lowest_completion_dealers.map(function (d) {
        return el("tr", { class: "row" }, [
          el("td", { class: "key", text: d.dealer_code }),
          el("td", {}, [d.dealer_name || "", el("div", { class: "sub", text: ((d.city || "") + " " + (d.state || "")).trim() })]),
          el("td", { text: d.region || "" }),
          el("td", {}, [el("span", { class: "status" + (d.status === "active" ? " ok" : ""), text: d.status.charAt(0).toUpperCase() + d.status.slice(1) })]),
          numCell(d.open_recall_repairs_needed),
          el("td", { style: "min-width:120px" }, [bar(d.completion_rate), el("div", { class: "pct", text: pct(d.completion_rate) })])
        ]);
      });
      body = drows.length ? table(["Dealer", "Name and location", "Region", "Status", "Recall repairs", "Completion"], drows, [4]) : el("p", { class: "empty", text: "No dealers in this run." });
    }
    return el("section", { "aria-label": "Recall completion" }, [
      tabs("recallsTab", [["campaigns", "Campaigns"], ["dealers", "Dealers"]]),
      el("div", { class: "toolbar" }, [el("span", { class: "aside", text: fmt(s.recall_repairs_done) + " of " + fmt(s.recall_vehicles) + " recall repairs done" })]),
      body]);
  }

  function valuation() {
    var g = state.run.gold;
    var s = state.run.summary;
    var body;
    if (state.fundsTab === "funds") {
      body = table(["Fund", "Positions", "On a stale price", "Legacy report", "Lakehouse", "Difference"], g.funds.map(function (f) {
        var off = Math.abs(f.difference) >= 1;
        return el("tr", { class: "row" }, [
          el("td", { class: "key" }, [f.fund_name, el("div", { class: "sub", text: f.fund_code })]),
          numCell(f.positions), numCell(f.stale_positions),
          el("td", { class: "num", text: money(f.legacy_value) }), el("td", { class: "num", text: money(f.market_value) }),
          el("td", { class: "num" + (off ? " off" : " zero"), text: off ? "+" + money(f.difference) : "0" })
        ]);
      }), [1, 2, 3, 4, 5]);
    } else {
      body = table(["Security", "Rule broken", "Legacy price", "Lakehouse price", "Held by", "Value difference"], g.price_exceptions.map(function (x) {
        return el("tr", { class: "row" }, [
          el("td", { class: "key" }, [x.security_id, el("div", { class: "sub", text: x.issuer_name + ", " + x.asset_class.toLowerCase() })]),
          el("td", {}, [el("code", { text: x.failed_rules })]),
          el("td", { class: "num" }, [Number(x.bad_price).toFixed(2), el("div", { class: "sub", text: "dated " + x.bad_price_date })]),
          el("td", { class: "num" }, [Number(x.used_price).toFixed(2), el("div", { class: "sub", text: "dated " + x.used_price_date })]),
          el("td", { text: x.funds || "-" }),
          el("td", { class: "num off", text: x.value_difference === null ? "-" : "+" + money(x.value_difference) })
        ]);
      }), [2, 3, 5]);
    }
    return el("section", { "aria-label": "Fund valuation" }, [
      tabs("fundsTab", [["funds", "Funds"], ["exceptions", "Price exceptions"]]),
      el("div", { class: "toolbar" }, [el("span", { class: "aside", text: state.fundsTab === "funds"
        ? "The legacy report understates " + s.funds_misvalued + " of " + s.funds + " funds by " + millions(s.value_misstated) + " in total, on " + millions(s.total_market_value) + " of assets."
        : "Five bonds are carried at zero and three prices are dated next year. The lakehouse uses the last valid price and flags it if stale." })]),
      body]);
  }

  function pipeline() {
    var L = state.run.layers;
    var body;
    if (state.pipelineTab === "layers") {
      var names = ["bronze", "silver", "gold"];
      body = el("div", { class: "flow" }, names.map(function (layer, i) {
        return el("div", { class: "layer" }, [
          el("h2", {}, [layer, i < names.length - 1 ? el("span", { class: "to", "aria-hidden": "true", text: "→" }) : null]),
          el("table", {}, [el("tbody", {}, Object.keys(L[layer]).map(function (t) {
            return el("tr", {}, [el("td", { text: t }), el("td", { class: "num", text: fmt(L[layer][t]) })]);
          }))])]);
      }));
    } else {
      var H = ds().history;
      var cap = function (t) { t = String(t); return t.charAt(0).toUpperCase() + t.slice(1); };
      var hist = state.run.history.map(function (h) {
        return el("tr", { class: "row" }, [el("td", { class: "key", text: h[H.key] })].concat(
          H.cols.map(function (c) { return el("td", { text: cap(h[c[0]]) }); }),
          [el("td", { class: "mono", style: "font-size:12px", text: String(h.valid_from).slice(0, 16) }),
           el("td", { class: "mono", style: "font-size:12px", text: h.valid_to ? String(h.valid_to).slice(0, 16) : "-" }),
           el("td", {}, [el("span", { class: "status" + (h.is_current ? " ok" : ""), text: h.is_current ? "Current" : "History" })])]));
      });
      body = hist.length ? table([H.label].concat(H.cols.map(function (c) { return c[1]; }), ["Valid from", "Valid to", "Version"]), hist)
        : el("p", { class: "empty", text: "No changes to track yet." });
    }
    return el("section", { "aria-label": "Pipeline" }, [tabs("pipelineTab", [["layers", "Layers"], ["history", ds().history.name]]), body]);
  }

  function render() {
    renderNav();
    if (!state.run) return;
    var focusId = document.activeElement && document.activeElement.id;
    var caret = focusId === "filter" ? document.activeElement.selectionStart : null;
    var y = window.scrollY;
    app.innerHTML = "";
    var v = view();
    app.appendChild(el("h1", { class: "page-title", text: v.name }));
    app.appendChild(el("p", { class: "instructions", text: v.help }));
    app.appendChild({ cutover: cutover, loads: loads, recalls: recalls, valuation: valuation, pipeline: pipeline }[state.view]());
    app.appendChild(el("p", { class: "foot", text: ds().foot }));
    window.scrollTo(0, y);
    if (focusId) {
      var f = document.getElementById(focusId);
      if (f) { f.focus(); if (caret !== null) f.setSelectionRange(caret, caret); }
    }
  }

  function load() {
    renderNav();
    app.innerHTML = "";
    app.appendChild(el("p", { class: "state loading", text: "Loading the latest pipeline run…" }));
    var wanted = state.data;
    var file = "data/" + wanted + ".json";
    document.getElementById("workspace").textContent = ds().source + " → Databricks lakehouse";
    fetch(file, { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error("The server answered " + r.status + " for " + file + "."); return r.json(); })
      .then(function (run) {
        if (wanted !== state.data) return;
        if (!run || !run.reconciliation || !run.summary) throw new Error(file + " is not a Legacy to Lakehouse pipeline run.");
        state.run = run;
        if (!state.opened) {
          var b = blockedTables()[0];
          if (b) state.open[b.table] = true;
          state.opened = true;
        }
        document.getElementById("scannedLabel").textContent = "Last run " + new Date(run.generated_at).toLocaleString("en-US",
          { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
        renderMenu();
        render();
      })
      .catch(function (e) {
        if (wanted !== state.data) return;
        app.innerHTML = "";
        app.appendChild(el("section", { class: "state error", role: "alert" }, [
          el("h1", { text: "The pipeline run could not be loaded." }),
          el("p", { text: navigator.onLine === false ? "You are offline. Reconnect and try again." :
            e.message + " If you opened index.html from disk, run: python -m http.server -d site 8000" }),
          el("button", { type: "button", class: "btn", onclick: load, text: "Try again" })]));
      });
  }
  function online() { document.getElementById("offline").hidden = navigator.onLine !== false; }
  window.addEventListener("online", online);
  window.addEventListener("offline", online);
  online();
  load();
})();
