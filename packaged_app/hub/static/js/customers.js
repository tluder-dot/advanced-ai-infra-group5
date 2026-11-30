/* Customers panel (session 1): what YOUR churn service says about Popote's customers.
   - 4 numbers from churn's /metrics: lookups per minute, median, p95, share from the cache;
   - the latency strip: every recent lookup is a dot on a log scale (1 ms ... 3 s): cache hits sit around
     a millisecond, the reads behind the cache further right (lab 1: the legacy system, about one second;
     lab 2 on: the database, a few milliseconds), so the profile store shows at a glance;
   - the live feed (churn's /metrics "recent": your load tests appear here too);
   - "watch new orders": when someone orders in the simulation, the room looks the customer up;
   - look up any customer by id or name. */
"use strict";
(function () {
  const S = {queue: [], seenOrders: new Set(), auto: true, busy: false};
  const SEG_LABEL = {new: "new", loyal: "loyal", regular: "regular", at_risk: "at risk", lost: "lost"};
  const LOG_MIN = Math.log10(0.5), LOG_MAX = Math.log10(4000);
  /* What sits behind the cache: lab 1 has the legacy system (about 1 s: its label on the right, over its
     dots), lab 2 on the database (source "db", a few ms: its label over 5 ms, where its dots land). */
  function behindCache() {
    const svcs = (Room.config && Room.config.services) || [];
    const legacy = svcs.some(s => s.name === "legacy" && s.configured);
    return legacy ? {cls: "legacy", label: "legacy system"} : {cls: "db", label: "database", at: 5};
  }

  function kpi(label) {
    const k = el("div", "kpi");
    k.appendChild(el("b", "", "\u2013"));
    k.appendChild(el("span", "", label));
    return k;
  }

  function buildStrip(box) {
    const root = svg("svg", {viewBox: "0 0 400 64", class: "strip", preserveAspectRatio: "none"}, box);
    S.stripDots = svg("g", {}, root);
    const axis = el("div", "strip-axis");
    for (const [ms, label] of [[1, "1 ms"], [10, "10 ms"], [100, "100 ms"], [1000, "1 s"]]) {
      const t = el("span", "", label);
      t.style.left = xOf(ms) / 4 + "%";
      axis.appendChild(t);
    }
    box.appendChild(axis);
    const zones = el("div", "strip-zones");
    zones.appendChild(el("span", "z-cache", "cache"));
    const behind = behindCache();
    const z = el("span", "z-" + behind.cls, behind.label);
    if (behind.at) { z.classList.add("z-at"); z.style.left = `calc(${xOf(behind.at) / 4}% - 10px)`; }
    zones.appendChild(z);
    box.appendChild(zones);
  }
  function xOf(ms) {
    const v = (Math.log10(Math.max(0.5, Math.min(4000, ms))) - LOG_MIN) / (LOG_MAX - LOG_MIN);
    return 8 + v * 384;
  }

  function riskBar(r) {
    const b = el("div", "risk");
    const f = el("i");
    f.style.width = Math.round(r * 100) + "%";
    f.className = r >= 0.6 ? "hi" : r >= 0.3 ? "mid" : "lo";
    b.appendChild(f);
    return b;
  }

  function row(item) {
    const c = Room.customer(item.customer_id) || {name: item.customer_id, district: ""};
    const r = el("div", "crow");
    r.appendChild(el("span", "avatar", initials(c.name)));
    const who = el("div", "who");
    const top = el("div", "who-top");
    top.appendChild(el("b", "", c.name));
    top.appendChild(el("small", "", `${item.customer_id} \u00b7 ${c.district}`));
    who.appendChild(top);
    const line = el("div", "who-line");
    line.appendChild(el("span", "seg seg-" + item.segment, SEG_LABEL[item.segment] || item.segment));
    line.appendChild(riskBar(item.churn_risk || 0));
    line.appendChild(el("small", "pct", Math.round((item.churn_risk || 0) * 100) + "%"));
    who.appendChild(line);
    r.appendChild(who);
    const right = el("div", "right");
    right.appendChild(el("span", "ms", fmtMs(item.ms)));
    right.appendChild(el("span", "src src-" + item.source, item.source));
    r.appendChild(right);
    r.addEventListener("click", () => lookup(item.customer_id));
    return r;
  }

  function render() {
    const churn = Room.services.churn;
    if (!churn || !churn.metrics || Room.mode("customers") !== "live") return;
    const m = churn.metrics;
    const [k1, k2, k3, k4] = S.kpis;
    k1.querySelector("b").textContent = m.requests_last_window ?? "\u2013";
    k2.querySelector("b").textContent = fmtMs(m.p50_ms);
    k3.querySelector("b").textContent = fmtMs(m.p95_ms);
    k4.querySelector("b").textContent = m.cache_hit_rate === null || m.cache_hit_rate === undefined
      ? "\u2013" : Math.round(m.cache_hit_rate * 100) + "%";
    k2.classList.toggle("slow", (m.p50_ms || 0) > 200);
    k3.classList.toggle("slow", (m.p95_ms || 0) > 200);
    k4.classList.toggle("good", (m.cache_hit_rate || 0) > 0.8);
    const recent = (m.recent || []).slice().reverse();
    S.feed.textContent = "";
    if (!recent.length) S.feed.appendChild(el("div", "empty", "No lookup yet. Orders in the city trigger one every few seconds."));
    const known = S.known || new Set();
    S.known = new Set(recent.map(item => item.at + item.customer_id + item.ms));
    for (const item of recent.slice(0, 6)) {
      const r = row(item);
      if (known.size && !known.has(item.at + item.customer_id + item.ms)) r.classList.add("fresh");
      S.feed.appendChild(r);
    }
    S.stripDots.textContent = "";
    recent.forEach((item, i) => {
      const y = 22 + ((i * 37) % 32);
      svg("circle", {cx: xOf(item.ms), cy: y, r: i === 0 ? 5.5 : 3.6,
                     class: "sd sd-" + item.source + (i === 0 ? " sd-new" : "")}, S.stripDots);
    });
    const redis = (m.deps || []).find(d => d.name === "redis");
    S.store.textContent = redis ? `profile store: ${redis.ok ? redis.detail : "down"}` : "";
    S.store.className = "store-line " + (redis && redis.ok ? "ok" : "bad");
  }

  async function lookup(id) {
    S.detail.textContent = "";
    S.detail.classList.add("open");
    const c = Room.customer(id);
    S.detail.appendChild(el("div", "d-loading", `Asking churn about ${c ? c.name : id}\u2026`));
    let r;
    try {
      r = await getJSON(`/api/svc/churn/customers/${encodeURIComponent(id)}/risk`);
    } catch (e) {
      S.detail.textContent = "";
      S.detail.appendChild(el("div", "d-err", `churn answered: ${e.message}`));
      return;
    }
    showDetail(r);
  }

  function showDetail(r) {
    const d = S.detail;
    d.textContent = "";
    const close = el("button", "d-close", "\u00d7");
    close.addEventListener("click", () => d.classList.remove("open"));
    d.appendChild(close);
    const head = el("div", "d-head");
    head.appendChild(el("span", "avatar big", initials(r.name)));
    const who = el("div");
    who.appendChild(el("b", "", r.name || r.customer_id));
    who.appendChild(el("small", "", `${r.customer_id} \u00b7 ${r.district || ""} \u00b7 ${r.model || ""}`));
    head.appendChild(who);
    d.appendChild(head);

    const g = el("div", "d-grid");
    const gauge = el("div", "gauge " + (r.churn_risk >= 0.6 ? "hi" : r.churn_risk >= 0.3 ? "mid" : "lo"));
    gauge.style.setProperty("--v", r.churn_risk);
    gauge.appendChild(el("b", "", Math.round(r.churn_risk * 100) + "%"));
    gauge.appendChild(el("span", "", "churn risk"));
    g.appendChild(gauge);
    const side = el("div", "d-side");
    side.appendChild(el("span", "seg seg-" + r.segment, SEG_LABEL[r.segment] || r.segment));
    const act = el("div", "action" + (r.action && r.action !== "none" ? " on" : ""));
    act.appendChild(el("small", "", "marketing will"));
    act.appendChild(el("b", "", r.action && r.action !== "none" ? r.action : "do nothing"));
    side.appendChild(act);
    const t = r.timings_ms || {};
    const tm = el("div", "timing");
    tm.appendChild(el("span", "src src-" + r.profile_source, r.profile_source));
    tm.appendChild(el("b", "", fmtMs(t.total)));
    tm.appendChild(el("small", "", `profile ${fmtMs(t.profile)} \u00b7 model ${fmtMs(t.model)}`));
    side.appendChild(tm);
    g.appendChild(side);
    d.appendChild(g);

    const p = r.profile || {};
    const facts = el("div", "facts");
    const fact = (k, v) => { const f = el("div"); f.appendChild(el("small", "", k)); f.appendChild(el("b", "", v)); facts.appendChild(f); };
    fact("last order", p.last_order_at ? p.last_order_at.replace("T", " ") : "never");
    fact("orders 30 / 90 days", `${p.orders_30d ?? "?"} / ${p.orders_90d ?? "?"}`);
    fact("complaints 90 days", p.complaints_90d ?? "?");
    fact("avg delay last 5", p.avg_delay_last5_min !== undefined ? p.avg_delay_last5_min + " min" : "?");
    const at = t => t.replace("T", " ").slice(0, 16);      // to the minute, like "last order"
    if (p.built_at) fact("from the database at", at(p.built_at));
    else fact("read from legacy at", p.read_from_legacy_at ? at(p.read_from_legacy_at) : "?");
    d.appendChild(facts);
  }

  async function autoLookup() {
    if (S.auto && !S.busy && S.queue.length && Room.mode("customers") === "live") {
      S.busy = true;
      const id = S.queue.shift();
      try { await getJSON(`/api/svc/churn/customers/${id}/risk`); } catch (e) { /* shown by the System panel */ }
      S.busy = false;
    }
    setTimeout(autoLookup, 3000);
  }

  function onSim(snap) {
    for (const o of snap.orders) {
      if (!S.seenOrders.has(o.id)) {
        S.seenOrders.add(o.id);
        if (S.started) S.queue.push(o.customer_id);
      }
    }
    S.started = true;
    S.queue = S.queue.slice(-5);
  }

  Room.panel("customers", {
    init(live) {
      const kp = el("div", "kpis");
      S.kpis = [kpi("per minute"), kpi("median"), kpi("p95"), kpi("from cache")];
      S.kpis.forEach(k => kp.appendChild(k));
      live.appendChild(kp);
      const strip = el("div", "strip-box");
      buildStrip(strip);
      live.appendChild(strip);
      S.feed = el("div", "feed");
      live.appendChild(S.feed);
      const bar = el("form", "lookup");
      const input = el("input");
      input.placeholder = "C-0042 or a name";
      input.setAttribute("list", "customer-list");
      const list = el("datalist");
      list.id = "customer-list";
      for (const c of Object.values(Room.customerIndex)) {
        const o = el("option");
        o.value = c.id;
        o.label = `${c.name} \u00b7 ${c.district}`;
        list.appendChild(o);
      }
      bar.appendChild(input);
      bar.appendChild(list);
      bar.appendChild(el("button", "", "Look up"));
      const auto = el("label", "auto");
      const cb = el("input");
      cb.type = "checkbox";
      cb.checked = true;
      cb.addEventListener("change", () => { S.auto = cb.checked; });
      auto.appendChild(cb);
      auto.appendChild(document.createTextNode("watch new orders"));
      auto.title = "when someone orders in the city, look the customer up (one every 3 s at most)";
      bar.addEventListener("submit", ev => {
        ev.preventDefault();
        const q = input.value.trim();
        if (!q) return;
        const hit = Room.customerIndex[q.toUpperCase()] ||
          Object.values(Room.customerIndex).find(c => c.name.toLowerCase().includes(q.toLowerCase()));
        lookup(hit ? hit.id : q);
      });
      live.appendChild(bar);
      const foot = el("div", "cust-foot");
      S.store = el("div", "store-line");
      foot.appendChild(S.store);
      foot.appendChild(auto);
      live.appendChild(foot);
      S.detail = el("div", "detail");
      live.appendChild(S.detail);
      Room.on("status", render);
      Room.on("sim", onSim);
      autoLookup();
    },
    mode(m) { if (m === "live") render(); },
  });
})();
