/* Orders panel (session 4): the live feed of order events from YOUR orders service
   (GET /events?since=...), the queue depth and the dead letters. In preview: the simulation's events. */
"use strict";
(function () {
  const S = {since: 0, events: []};
  const LABEL = {placed: "placed", queued: "queued", ready: "packed", dispatched: "dispatched", picked_up: "picked up",
                 delivered: "delivered", retry: "retry", dead_letter: "dead letter", duplicate: "duplicate"};

  function render(depth, dead) {
    S.depth.querySelector("b").textContent = depth ?? "\u2013";
    S.dead.querySelector("b").textContent = dead ?? "\u2013";
    S.dead.classList.toggle("warn", (dead || 0) > 0);
    S.feed.textContent = "";
    const shownBefore = S.shown || 0;
    for (const e of S.events.slice(-9).reverse()) {
      const fake = (e.order_id || "").startsWith("T-");   // made by the Traffic panel
      const r = el("div", "erow" + (fake ? " fake" : "") + (shownBefore && e.seq > shownBefore ? " fresh" : ""));
      r.appendChild(el("span", "at", e.at));
      r.appendChild(el("span", "etype t-" + e.type, LABEL[e.type] || e.type));
      const c = Room.customer(e.customer_id);
      r.appendChild(el("b", "", e.order_id));
      r.appendChild(el("span", "edetail", (c ? c.name.split(" ")[0] + " \u00b7 " : "") + (e.detail || "")));
      S.feed.appendChild(r);
    }
    S.shown = S.events.length ? S.events[S.events.length - 1].seq : 0;
  }

  async function poll() {
    const m = Room.mode("orders");
    if (m === "live" || m === "preview") {
      const url = m === "live" ? "/api/svc/orders/events" : "/api/sim/events";
      try {
        const r = await getJSON(`${url}?since=${S.since}&limit=50`);
        S.events = S.events.concat(r.events || []).slice(-60);
        if (S.events.length) S.since = S.events[S.events.length - 1].seq;
        render(r.queue_depth, r.dead_letters);
      } catch (e) { /* shown by the System panel */ }
    }
    setTimeout(poll, 1000);
  }

  Room.panel("orders", {
    init(live) {
      const top = el("div", "kpis small");
      S.depth = el("div", "kpi");
      S.depth.appendChild(el("b", "", "\u2013"));
      S.depth.appendChild(el("span", "", "queue depth"));
      S.dead = el("div", "kpi");
      S.dead.appendChild(el("b", "", "\u2013"));
      S.dead.appendChild(el("span", "", "dead letters"));
      top.appendChild(S.depth);
      top.appendChild(S.dead);
      live.appendChild(top);
      S.feed = el("div", "efeed");
      live.appendChild(S.feed);
      poll();
    },
    mode() { S.since = 0; S.events = []; },
  });
})();
