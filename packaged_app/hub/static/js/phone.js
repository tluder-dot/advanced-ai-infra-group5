/* Phone panel (sessions 3 and 4): one customer's phone. It follows a customer whose order is on the
   way and slides in the push notifications YOUR notify service sends them.
   PUSH, like a real app: the phone keeps ONE line open (EventSource on /api/svc/notify/stream, which the
   hub relays from notify's GET /stream) and each message arrives in it at once. When the line opens it
   asks once for what came before (GET /notifications?since=...), so nothing is lost across a reconnect.
   In preview, the simulation pushes the same way (/api/sim/notifications/stream).
   Fallback only: if the line cannot open (a notify with no /stream), the phone asks every second
   (polling, GET /notifications) and tries the line again every 20 s.
   Before session 3 the phone is locked: no notifications yet. */
"use strict";
(function () {
  const S = {since: 0, seen: new Set(), cid: null, doneAt: null, es: null, key: null, pollTimer: null, retryTimer: null};
  const STEPS = [["preparing", "packing"], ["waiting", "ready"], ["on_the_way", "on the way"], ["delivered", "delivered"]];

  function build(live, sec) {
    S.sec = sec;
    const phone = el("div", "phone");
    phone.appendChild(el("div", "notch"));
    const screen = el("div", "screen");
    const bar = el("div", "statusbar");
    S.time = el("span", "", "--:--");
    bar.appendChild(S.time);
    bar.appendChild(el("span", "", "5G \u2022\u2022\u2022"));
    screen.appendChild(bar);
    S.banners = el("div", "banners");
    screen.appendChild(S.banners);
    S.lock = el("div", "lock");
    S.lockClock = el("b", "", "--:--");
    S.lock.appendChild(S.lockClock);
    S.lockDay = el("span", "", "");
    S.lock.appendChild(S.lockDay);
    S.lockCard = el("div", "lock-card");
    S.lock.appendChild(S.lockCard);
    screen.appendChild(S.lock);
    S.app = el("div", "app");
    screen.appendChild(S.app);
    phone.appendChild(screen);
    live.appendChild(phone);
    const next = el("button", "phone-next", "follow another customer");
    next.addEventListener("click", () => follow(null, true));
    live.appendChild(next);
  }

  function follow(snap, force) {
    snap = snap || Room.sim;
    if (!snap) return;
    const mine = S.cid && snap.orders.find(o => o.customer_id === S.cid);
    if (!force && mine && !(mine.state === "delivered" && Date.now() - (S.doneAt || Date.now()) > 9000)) {
      if (mine.state === "delivered" && !S.doneAt) S.doneAt = Date.now();
      return;
    }
    const riding = snap.orders.filter(o => o.state === "on_the_way" && o.customer_id !== S.cid && o.eta_min > 4);
    const pick = riding.sort((a, b) => b.eta_min - a.eta_min)[0] || snap.orders.find(o => o.customer_id !== S.cid);
    if (!pick) return;
    S.cid = pick.customer_id;
    Room.followed = S.cid;
    S.doneAt = null;
    reset();
    Room.emit("followed", S.cid);
    connect();
  }

  function renderApp(snap) {
    const on = ["live", "preview"].includes(Room.mode("phone"));
    S.lock.style.display = on ? "none" : "";
    S.app.style.display = on ? "" : "none";
    S.banners.style.display = on ? "" : "none";
    S.time.textContent = snap.clock;
    S.lockClock.textContent = snap.clock;
    S.lockDay.textContent = snap.day;
    if (!on) {
      const state = S.sec.dataset.state;
      S.lockCard.textContent = "";
      S.lockCard.appendChild(el("b", "", "Popote notifications"));
      S.lockCard.appendChild(el("span", "", state === "down" ? "notify is not answering"
        : state === "starting" ? "waiting for notify\u2026" : "not built yet"));
      S.lockCard.appendChild(el("span", "chip chip-session", sessionLabel(3)));
      return;
    }
    const o = snap.orders.find(x => x.customer_id === S.cid);
    const c = Room.customer(S.cid) || {name: "", district: ""};
    S.app.textContent = "";
    const top = el("div", "app-top");
    top.appendChild(el("span", "app-brand", "popote"));
    top.appendChild(el("span", "avatar", initials(c.name)));
    S.app.appendChild(top);
    S.app.appendChild(el("h4", "", `Hi ${c.name.split(" ")[0]}`));
    S.app.appendChild(el("small", "app-sub", `${c.district} \u00b7 ${S.cid}`));
    if (!o) { S.app.appendChild(el("div", "app-empty", "No order on its way.")); return; }
    const card = el("div", "order-card");
    const eta = el("div", "eta-big");
    eta.appendChild(el("b", "", o.state === "delivered" ? "\u2713" : Math.ceil(o.eta_min)));
    eta.appendChild(el("span", "", o.state === "delivered" ? "delivered" : "min"));
    card.appendChild(eta);
    card.appendChild(el("small", "", `order ${o.id} \u00b7 placed ${o.placed}`));
    const steps = el("div", "steps");
    const at = STEPS.findIndex(s => s[0] === o.state);
    STEPS.forEach(([, label], i) => steps.appendChild(el("span", i <= at ? "on" : "", label)));
    card.appendChild(steps);
    S.app.appendChild(card);
  }

  function urls(m) {
    const q = `customer_id=${encodeURIComponent(S.cid)}`;
    return m === "live" ? {stream: `/api/svc/notify/stream?${q}`, list: `/api/svc/notify/notifications?${q}`}
                         : {stream: `/api/sim/notifications/stream?${q}`, list: `/api/sim/notifications?${q}`};
  }

  function show(list, animate) {
    const fresh = list.filter(n => !S.seen.has(n.id));
    for (const n of fresh.slice(animate ? -6 : -3)) banner(n, animate);
    for (const n of fresh) { S.seen.add(n.id); S.since = Math.max(S.since, n.id); }
  }

  async function ask(key, animate) {      // one GET: what came since the last message we have
    try {
      const r = await getJSON(`${urls(Room.mode("phone")).list}&since=${S.since}`);
      if (key === S.key) show(r.notifications || [], animate);
    } catch (e) { /* the System panel shows it */ }
  }

  function stop() {
    if (S.es) { S.es.close(); S.es = null; }
    clearTimeout(S.pollTimer); clearTimeout(S.retryTimer);
    S.pollTimer = S.retryTimer = null;
  }

  function connect() {
    stop();
    const m = Room.mode("phone");
    if (!S.cid || !(m === "live" || m === "preview")) { S.key = null; return; }
    const key = S.key = `${m}:${S.cid}:${Date.now()}`;
    const es = S.es = new EventSource(urls(m).stream);
    es.onopen = () => ask(key, S.since > 0);          // catch up once, then wait for the push
    es.onmessage = ev => {
      if (key !== S.key) return;
      try { show([JSON.parse(ev.data)], true); } catch (e) { /* not a message */ }
    };
    es.onerror = () => {
      // CONNECTING: the line dropped, the browser reopens it by itself (onopen catches up).
      // CLOSED: the line could not open (404: this notify has no /stream; 502/503: notify is down).
      if (key !== S.key || es.readyState !== EventSource.CLOSED) return;
      S.es = null;
      fallback(key);
    };
  }

  function fallback(key) {               // polling, only while the push line is not available
    const tick = async () => {
      if (key !== S.key) return;
      await ask(key, S.since > 0);
      if (key === S.key) S.pollTimer = setTimeout(tick, 1000);
    };
    tick();
    S.retryTimer = setTimeout(() => { if (key === S.key) connect(); }, 20000);
  }

  function reset() {
    S.since = 0;
    S.seen = new Set();
    if (S.banners) S.banners.textContent = "";
  }

  function banner(n, animate) {
    const b = el("div", "banner" + (animate ? " slide" : ""));
    const h = el("div", "b-head");
    h.appendChild(el("i", "b-icon"));
    h.appendChild(el("span", "", "POPOTE"));
    h.appendChild(el("small", "", n.at || "now"));
    b.appendChild(h);
    b.appendChild(el("b", "", n.title));
    b.appendChild(el("p", "", n.body));
    S.banners.prepend(b);
    while (S.banners.children.length > 3) S.banners.lastChild.remove();
  }

  Room.panel("phone", {
    init(live, sec) {
      build(live, sec);
      Room.on("sim", snap => { follow(snap); renderApp(snap); });
    },
    mode() { reset(); connect(); },
  });
})();
