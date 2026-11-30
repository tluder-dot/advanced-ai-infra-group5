/* Cloud panel (session 7): where each box runs (each service's /health says "where") and what it
   costs (cost_eur_per_hour), with a meter that adds up while you watch. Lights up as soon as one
   service runs somewhere other than the laptop. */
"use strict";
(function () {
  const S = {spent: 0, last: performance.now()};

  function render() {
    if (!Room.status || Room.mode("cloud") === "off") return;
    const placed = {laptop: [], cloud: []};
    let perHour = 0;
    for (const s of Room.status.services) {
      if (!s.configured) continue;
      const where = (s.health && s.health.where) || "laptop";
      (where === "laptop" ? placed.laptop : placed.cloud).push([s, where]);
      perHour += (s.state === "up" && s.health && s.health.cost_eur_per_hour) || 0;
    }
    for (const side of ["laptop", "cloud"]) {
      const box = S[side];
      box.textContent = "";
      for (const [s, where] of placed[side]) {
        const chip = el("div", "box st-" + s.state);
        chip.appendChild(el("i", "dot"));
        chip.appendChild(el("b", "", s.name));
        if (side === "cloud") chip.appendChild(el("small", "", where));
        box.appendChild(chip);
      }
      if (!placed[side].length) box.appendChild(el("div", "empty", side === "cloud" ? "nothing deployed yet" : "\u2013"));
    }
    S.rate = perHour;
    S.rateEl.textContent = perHour.toFixed(2) + " \u20ac / hour";
  }

  function tick(now) {
    S.spent += (S.rate || 0) * (now - S.last) / 3600000;
    S.last = now;
    if (S.spentEl) S.spentEl.textContent = S.spent.toFixed(4) + " \u20ac";
    requestAnimationFrame(tick);
  }

  Room.panel("cloud", {
    init(live) {
      const cols = el("div", "cloud-cols");
      for (const [side, title] of [["laptop", "Your laptop"], ["cloud", "Google Cloud"]]) {
        const c = el("div", "cloud-col c-" + side);
        c.appendChild(el("h4", "", title));
        S[side] = el("div", "boxes");
        c.appendChild(S[side]);
        cols.appendChild(c);
      }
      live.appendChild(cols);
      const meter = el("div", "meter");
      S.rateEl = el("b", "", "0.00 \u20ac / hour");
      S.spentEl = el("span", "", "0.0000 \u20ac");
      meter.appendChild(el("small", "", "running cost"));
      meter.appendChild(S.rateEl);
      meter.appendChild(el("small", "", "spent since you opened this page"));
      meter.appendChild(S.spentEl);
      live.appendChild(meter);
      Room.on("status", render);
      requestAnimationFrame(tick);
    },
    mode() { render(); },
  });
})();
