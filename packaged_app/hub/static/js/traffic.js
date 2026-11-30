/* Traffic panel: fake orders to stress test the room. Turn it on, pick a rate, push a surge
   (x5, x20 for one minute: a Friday rush, a TV ad) and watch what holds: the Orders panel's queue, the
   System panel's p95, the failures here. The hub makes the orders (traffic.py) and posts them where the
   city's orders go (POST {ORDERS_URL}/orders); this panel only sets the knobs: POST /traffic.
   Counters come with the simulation stream (Room.sim.traffic), twice a second. */
"use strict";
(function () {
  const S = {touched: 0, timer: null};
  const MAX_SLIDER = 600;

  function send(knobs) {
    S.touched = performance.now();
    return postJSON("/traffic", knobs).then(render).catch(e => {
      S.note.textContent = "the hub refused: " + e.message;
    });
  }

  function kpi(label) {
    const k = el("div", "kpi");
    k.appendChild(el("b", "", "\u2013"));
    k.appendChild(el("span", "", label));
    return k;
  }

  function chart(perS) {
    // One bar per second (last minute): sent below, failed stacked on top.
    const W = 300, H = 70, n = 60;
    const root = svg("svg", {viewBox: `0 0 ${W} ${H}`, class: "t-chart", preserveAspectRatio: "none"});
    const rows = perS.slice(-n);
    const top = Math.max(1, ...rows.map(r => r[0]));
    const bw = W / n;
    rows.forEach(([made, sent, failed], i) => {
      const x = (n - rows.length + i) * bw;
      const hs = sent / top * (H - 4), hf = failed / top * (H - 4);
      if (hs) svg("rect", {x: x + 0.5, y: H - hs, width: bw - 1, height: hs, class: "t-bar-ok"}, root);
      if (hf) svg("rect", {x: x + 0.5, y: H - hs - hf, width: bw - 1, height: hf, class: "t-bar-bad"}, root);
    });
    return {root, top};
  }

  function render(t) {
    if (!t || !S.box) return;
    const fresh = performance.now() - S.touched > 1500;   // don't fight the hand on the controls
    if (fresh) {
      S.on.checked = t.on;
      if (document.activeElement !== S.slider) S.slider.value = Math.min(MAX_SLIDER, t.rate_per_min);
    }
    S.rateText.textContent = `${t.rate_per_min} orders a minute`;
    const surging = t.surge > 1;
    S.state.textContent = !t.on ? "off" : surging
      ? `x${t.surge} for ${t.surge_left_s} s more: ${Math.round(t.rate_now_per_min)} a minute`
      : `on: ${Math.round(t.rate_now_per_min)} a minute`;
    for (const b of S.surges) b.classList.toggle("on", t.on && Number(b.dataset.x) === (surging ? t.surge : 1));
    const sec = S.box.closest(".panel");
    sec.dataset.on = t.on ? (surging ? "surge" : "on") : "off";
    sec.querySelector(".pill").textContent = !t.on ? "off" : surging ? `surge x${t.surge}` : "on";

    const set = (k, v, warn) => { k.querySelector("b").textContent = v; k.classList.toggle("warn", !!warn); };
    set(S.k.made, t.made);
    set(S.k.sent, t.sent);
    set(S.k.failed, t.failed, t.failed > 0);
    set(S.k.flying, t.in_flight, t.in_flight > 50);
    set(S.k.p95, fmtMs(t.p95_ms), (t.p95_ms || 0) > 200);

    if (t.per_s) {   // the stream sends [made, sent, failed]; GET /traffic sends objects
      const rows = t.per_s.map(r => Array.isArray(r) ? r : [r.made, r.sent, r.failed]);
      const {root, top} = chart(rows);
      S.chart.textContent = "";
      S.chart.appendChild(root);
      S.chartTop.textContent = `${top} a second`;
    }
    if (t.recent) {
      S.feed.textContent = "";
      for (const o of t.recent.slice(-5).reverse()) {
        const r = el("div", "t-row");
        r.appendChild(el("b", "", o.id));
        r.appendChild(el("span", "", `${o.first_name} \u00b7 ${o.store} \u00b7 ${o.items} items`));
        r.appendChild(el("span", "t-st t-st-" + o.status, o.status));
        r.appendChild(el("span", "t-ms", o.ms === null ? "" : fmtMs(o.ms)));
        S.feed.appendChild(r);
      }
      if (!t.recent.length) S.feed.appendChild(el("div", "empty", "No fake order yet. Turn it on."));
    }
    S.note.textContent = t.target
      ? `Sent to ${t.target} like the city's orders, ids ${t.id_prefix}0001...` +
        (t.last_error && t.failed ? `  Last failure: ${t.last_error}` : "")
      : "No orders service yet (session 4): every fake order is counted as failed, the room goes on.";
    S.note.classList.toggle("warn", !t.target || (t.failed > 0 && !!t.last_error));
  }

  Room.panel("traffic", {
    init(live) {
      live.classList.add("t-live");
      S.box = live;
      const ctl = el("div", "t-ctl");
      const sw = el("label", "switch t-switch");
      S.on = el("input");
      S.on.type = "checkbox";
      S.on.addEventListener("change", () => send({on: S.on.checked}));
      const track = el("span", "track");
      track.appendChild(el("span", "knob"));
      sw.appendChild(S.on);
      sw.appendChild(track);
      S.state = el("span", "t-state", "off");
      sw.appendChild(S.state);
      ctl.appendChild(sw);

      const rate = el("div", "t-rate");
      S.slider = el("input");
      Object.assign(S.slider, {type: "range", min: 0, max: MAX_SLIDER, step: 10, value: 60});
      S.slider.addEventListener("input", () => {
        S.touched = performance.now();
        S.rateText.textContent = `${S.slider.value} orders a minute`;
        clearTimeout(S.timer);
        S.timer = setTimeout(() => send({rate_per_min: Number(S.slider.value)}), 250);
      });
      S.rateText = el("small", "", "60 orders a minute");
      rate.appendChild(S.slider);
      rate.appendChild(S.rateText);
      ctl.appendChild(rate);

      const surge = el("div", "t-surge");
      surge.appendChild(el("small", "", "surge, 60 s"));
      S.surges = [1, 5, 20].map(x => {
        const b = el("button", "chip t-x", "x" + x);
        b.dataset.x = x;
        b.title = x === 1 ? "back to the normal rate" : `${x} times the rate for one minute`;
        b.addEventListener("click", () => send({surge: x}));
        surge.appendChild(b);
        return b;
      });
      ctl.appendChild(surge);
      live.appendChild(ctl);

      const kpis = el("div", "kpis t-kpis");
      S.k = {made: kpi("made"), sent: kpi("sent"), failed: kpi("failed"),
             flying: kpi("in flight"), p95: kpi("p95 latency")};
      for (const k of Object.values(S.k)) kpis.appendChild(k);
      live.appendChild(kpis);

      const ch = el("div", "t-chartbox");
      const head = el("div", "t-chart-head");
      const leg = el("span", "");
      leg.appendChild(el("i", "t-lg-ok"));
      leg.appendChild(document.createTextNode("sent "));
      leg.appendChild(el("i", "t-lg-bad"));
      leg.appendChild(document.createTextNode("failed, per second"));
      head.appendChild(leg);
      S.chartTop = el("span", "", "");
      head.appendChild(S.chartTop);
      ch.appendChild(head);
      S.chart = el("div", "t-chart-wrap");
      ch.appendChild(S.chart);
      live.appendChild(ch);

      S.feed = el("div", "t-feed");
      live.appendChild(S.feed);
      S.note = el("div", "t-note", "");
      live.appendChild(S.note);

      Room.on("sim", snap => render(snap.traffic));
      getJSON("/traffic").then(render).catch(() => {});
    },
  });
})();
