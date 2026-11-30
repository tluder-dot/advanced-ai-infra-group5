/* Map panel: the city, the river, the 3 dark stores, couriers riding the roads, routes and customers.
   The simulation always moves the couriers (so the map is alive, dimmed, before session 3).
   LIVE (route answers): routes and ETAs come from YOUR route service (GET /eta/{order_id}).
   PREVIEW: routes and ETAs come from the simulation. */
"use strict";
(function () {
  const S = {layers: {}, couriers: {}, routes: {}, pins: {}, labels: {}, eta: {}, city: null,
             fakes: {}, fakeSeen: new Set()};
  const FAKE_PER_FRAME = 6, FAKE_LIFE_MS = 5000;   // a surge makes 200 orders a second: show a sample

  function ringOutline(city) {
    // Walk the ring road (a loop) to get the outline of the city.
    const adj = {};
    for (const [a, b, , kind] of city.edges) if (kind === "ring") {
      (adj[a] = adj[a] || []).push(b);
      (adj[b] = adj[b] || []).push(a);
    }
    const start = Number(Object.keys(adj)[0]);
    const loop = [start];
    let prev = -1, cur = start;
    for (let i = 0; i < 500; i++) {
      const nxt = (adj[cur] || []).find(n => n !== prev);
      if (nxt === undefined || nxt === start) break;
      loop.push(nxt);
      prev = cur;
      cur = nxt;
    }
    return "M" + loop.map(n => city.nodes[n].slice(0, 2).join(",")).join("L") + "Z";
  }

  function drawBase(root, city) {
    const defs = svg("defs", {}, root);
    const glow = svg("filter", {id: "glow", x: "-50%", y: "-50%", width: "200%", height: "200%"}, defs);
    svg("feGaussianBlur", {stdDeviation: 3.2, result: "b"}, glow);
    const merge = svg("feMerge", {}, glow);
    svg("feMergeNode", {in: "b"}, merge);
    svg("feMergeNode", {in: "SourceGraphic"}, merge);
    const grad = svg("radialGradient", {id: "land", cx: "50%", cy: "45%", r: "60%"}, defs);
    svg("stop", {offset: "0%", "stop-color": "#1E2A6E"}, grad);
    svg("stop", {offset: "100%", "stop-color": "#141C52"}, grad);

    const base = svg("g", {class: "base"}, root);
    svg("path", {d: ringOutline(city), class: "land"}, base);
    const river = "M" + city.river.map(p => p.join(",")).join("L");
    svg("path", {d: river, class: "river-bank"}, base);
    svg("path", {d: river, class: "river"}, base);
    svg("path", {d: river, class: "river-flow"}, base);
    const byKind = {street: [], avenue: [], ring: [], bridge: []};
    for (const [a, b, , kind, over] of city.edges) {
      const p = city.nodes[a], q = city.nodes[b];
      byKind[over && kind === "ring" ? "bridge" : kind].push(`M${p[0]},${p[1]}L${q[0]},${q[1]}`);
    }
    for (const k of ["street", "avenue", "ring", "bridge"]) svg("path", {d: byKind[k].join(""), class: "road road-" + k}, base);
    const storeDistricts = new Set(city.stores.map(s => s.district));
    for (const d of city.districts) {   // a district with a store: its name goes a bit higher, above the store
      const t = svg("text", {x: d.x, y: storeDistricts.has(d.name) ? d.y - 34 : d.y, class: "district"}, base);
      t.textContent = d.name.toUpperCase();
    }
    for (const k of ["routes", "pins", "fakes", "stores", "couriers", "labels"]) S.layers[k] = svg("g", {class: k}, root);
    for (const s of city.stores) {
      const g = svg("g", {class: "store", transform: `translate(${s.x},${s.y})`}, S.layers.stores);
      svg("circle", {r: 17, class: "store-halo"}, g);
      svg("path", {d: "M-8,1 L0,-7 L8,1 L8,8 L-8,8 Z", class: "store-house"}, g);
      const t = svg("text", {y: 24, class: "store-name"}, g);
      t.textContent = s.name.replace("Popote ", "");
    }
  }

  function courierEl(k) {
    const g = svg("g", {class: "courier"}, S.layers.couriers);
    svg("circle", {r: 9, class: "c-halo"}, g);
    svg("circle", {r: 4.6, class: "c-dot"}, g);
    return {g, fx: k.x, fy: k.y, tx: k.x, ty: k.y, t0: performance.now()};
  }

  function placeIdle(k, i) {
    // Idle couriers wait around their store, in a small circle, so they don't sit on top of each other.
    const store = S.city.stores.find(s => s.id === k.store);
    const a = (i * 137.5) * Math.PI / 180;
    return [store.x + Math.cos(a) * 26, store.y + Math.sin(a) * 26];
  }

  function onSim(snap) {
    if (!S.city) return;
    const now = performance.now();
    const seen = new Set();
    snap.couriers.forEach((k, i) => {
      seen.add(k.id);
      let c = S.couriers[k.id];
      if (!c) c = S.couriers[k.id] = courierEl(k);
      const [x, y] = k.state === "idle" ? placeIdle(k, i) : [k.x, k.y];
      const p = Math.min(1, (now - c.t0) / 550);
      c.fx = c.fx + (c.tx - c.fx) * p;
      c.fy = c.fy + (c.ty - c.fy) * p;
      c.tx = x; c.ty = y; c.t0 = now;
      c.g.setAttribute("class", "courier is-" + k.state);
      c.order = k.order_id;
    });

    const mode = Room.mode("map");
    const active = new Set();
    for (const o of snap.orders) {
      active.add(o.id);
      // pins: the customer's door
      let pin = S.pins[o.id];
      if (!pin) {
        const [x, y] = S.city.nodes[o.dest];
        pin = S.pins[o.id] = svg("g", {class: "pin", transform: `translate(${x},${y})`}, S.layers.pins);
        svg("circle", {r: 10, class: "pin-ring"}, pin);
        svg("circle", {r: 3.4, class: "pin-dot"}, pin);
      }
      pin.setAttribute("class", "pin is-" + o.state);
      // routes: in preview from the sim, in live mode from YOUR route service
      const eta = S.eta[o.id];
      const path = mode === "live" ? (eta && eta.path) : (mode === "preview" && o.state === "on_the_way" ? o.path : null);
      let r = S.routes[o.id];
      if (path && path.length > 1 && o.state === "on_the_way") {
        const d = "M" + path.map(n => S.city.nodes[n].slice(0, 2).join(",")).join("L");
        if (!r) r = S.routes[o.id] = svg("path", {class: "route"}, S.layers.routes);
        if (r.getAttribute("d") !== d) r.setAttribute("d", d);
      } else if (r) { r.remove(); delete S.routes[o.id]; }
      // ETA label next to the courier
      const minutes = mode === "live" ? (eta && eta.minutes_left) : (mode === "preview" ? o.eta_min : null);
      let lab = S.labels[o.id];
      if (o.state === "on_the_way" && minutes !== null && minutes !== undefined) {
        if (!lab) {
          lab = S.labels[o.id] = svg("g", {class: "eta"}, S.layers.labels);
          svg("rect", {x: 7, y: -19, width: 34, height: 15, rx: 7.5}, lab);
          svg("text", {x: 24, y: -8}, lab);
        }
        lab.querySelector("text").textContent = Math.max(0, Math.ceil(minutes)) + " min";
        lab.dataset.courier = o.courier;
      } else if (lab) { lab.remove(); delete S.labels[o.id]; }
    }
    for (const id of Object.keys(S.pins)) if (!active.has(id)) {
      const pin = S.pins[id];
      pin.setAttribute("class", "pin is-gone");
      setTimeout(() => pin.remove(), 900);
      delete S.pins[id];
      if (S.routes[id]) { S.routes[id].remove(); delete S.routes[id]; }
      if (S.labels[id]) { S.labels[id].remove(); delete S.labels[id]; }
      delete S.eta[id];
    }
    const c = snap.counters;
    S.stat.textContent = `${c.in_delivery} on the way \u00b7 ${c.waiting} being packed \u00b7 ${c.couriers_busy}/${c.couriers_total} couriers out`;
    if (snap.traffic) drawFakes(snap.traffic);
  }

  function drawFakes(t) {
    // Fake orders (the Traffic panel): a violet diamond at the customer's door, gone after 5 s.
    let added = 0;
    for (const o of (t.recent || []).slice().reverse()) {
      const g = S.fakes[o.id];
      if (g) { g.setAttribute("class", "fake is-" + o.status); continue; }
      if (S.fakeSeen.has(o.id) || added >= FAKE_PER_FRAME) { S.fakeSeen.add(o.id); continue; }
      S.fakeSeen.add(o.id);
      added++;
      const [x, y] = S.city.nodes[o.dest];
      const m = svg("g", {class: "fake is-" + o.status, transform: `translate(${x},${y})`}, S.layers.fakes);
      svg("rect", {x: -4, y: -4, width: 8, height: 8, class: "fake-mark"}, m);
      S.fakes[o.id] = m;
      setTimeout(() => { m.remove(); delete S.fakes[o.id]; }, FAKE_LIFE_MS);
    }
    if (S.fakeSeen.size > 400) S.fakeSeen = new Set([...S.fakeSeen].slice(-100));
  }

  function frame(now) {
    for (const id in S.couriers) {
      const c = S.couriers[id];
      const p = Math.min(1, (now - c.t0) / 550);
      const x = c.fx + (c.tx - c.fx) * p, y = c.fy + (c.ty - c.fy) * p;
      c.g.setAttribute("transform", `translate(${x.toFixed(1)},${y.toFixed(1)})`);
      c.x = x; c.y = y;
    }
    for (const id in S.labels) {
      const lab = S.labels[id], c = S.couriers[lab.dataset.courier];
      if (c) lab.setAttribute("transform", `translate(${c.x.toFixed(1)},${c.y.toFixed(1)})`);
    }
    requestAnimationFrame(frame);
  }

  async function pollEta() {
    // LIVE only: ask YOUR route service for the ETA of every order on the way (12 at most per round).
    if (Room.mode("map") === "live" && Room.sim) {
      const riding = Room.sim.orders.filter(o => o.state === "on_the_way").slice(0, 12);
      await Promise.all(riding.map(async o => {
        try { S.eta[o.id] = await getJSON(`/api/svc/route/eta/${o.id}`); } catch (e) { /* the System panel shows it */ }
      }));
    }
    setTimeout(pollEta, 2000);
  }

  Room.panel("map", {
    async init(live) {
      const root = svg("svg", {viewBox: "0 0 1000 700", class: "city", preserveAspectRatio: "xMidYMid meet"}, live);
      S.city = await getJSON("/api/world/city");
      drawBase(root, S.city);
      S.stat = el("div", "map-stat", "");
      live.appendChild(S.stat);
      const legend = el("div", "map-legend");
      for (const [cls, text] of [["lg-ride", "riding to a customer"], ["lg-back", "riding back"],
                                 ["lg-wait", "customer waiting"], ["lg-store", "dark store"], ["lg-fake", "fake order"]]) {
        const it = el("span", "lg " + cls);
        it.appendChild(el("i"));
        it.appendChild(document.createTextNode(text));
        legend.appendChild(it);
      }
      live.appendChild(legend);
      Room.on("sim", onSim);
      requestAnimationFrame(frame);
      pollEta();
    },
    mode() { S.eta = {}; },
  });
})();
