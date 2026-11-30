/* Search panel (session 6): product search by meaning from YOUR find service (GET /search?q=).
   In preview: plain keyword matching, so you can see what it gets wrong. */
"use strict";
(function () {
  const S = {};
  const SUGGEST = ["something for a vegan raclette", "gluten free bread", "milk without lactose",
                   "a spicy dinner", "oat drink"];

  async function search(q) {
    const m = Room.mode("search");
    if (!q || !(m === "live" || m === "preview")) return;
    S.input.value = q;
    const url = m === "live" ? "/api/svc/find/search" : "/api/preview/search";
    S.results.textContent = "";
    S.meta.textContent = "searching\u2026";
    try {
      const r = await getJSON(`${url}?q=${encodeURIComponent(q)}&k=8`);
      S.meta.textContent = `${r.results.length} results \u00b7 ${fmtMs(r.timings_ms && r.timings_ms.total)} \u00b7 ${r.method || ""}`;
      for (const p of r.results) {
        const card = el("div", "prod");
        card.appendChild(el("small", "", p.category || ""));
        card.appendChild(el("b", "", p.name));
        const tags = el("div", "tags");
        for (const t of p.tags || []) tags.appendChild(el("span", "tag t-" + t, t));
        card.appendChild(tags);
        const foot = el("div", "prod-foot");
        foot.appendChild(el("span", "price", (p.price_eur || 0).toFixed(2) + " \u20ac"));
        const sc = el("span", "score");
        const bar = el("i");
        bar.style.width = Math.round(Math.max(0, Math.min(1, p.score || 0)) * 100) + "%";
        sc.appendChild(bar);
        foot.appendChild(sc);
        card.appendChild(foot);
        S.results.appendChild(card);
      }
      if (!r.results.length) S.results.appendChild(el("div", "empty", "Nothing found. A keyword search needs the exact words."));
    } catch (e) {
      S.meta.textContent = `find answered: ${e.message}`;
    }
  }

  Room.panel("search", {
    init(live) {
      const f = el("form", "search-form");
      S.input = el("input");
      S.input.placeholder = "What are you looking for?";
      f.appendChild(S.input);
      f.appendChild(el("button", "", "Search"));
      f.addEventListener("submit", ev => { ev.preventDefault(); search(S.input.value.trim()); });
      live.appendChild(f);
      const chips = el("div", "chips");
      for (const s of SUGGEST) {
        const c = el("button", "chip", s);
        c.type = "button";
        c.addEventListener("click", () => search(s));
        chips.appendChild(c);
      }
      live.appendChild(chips);
      S.meta = el("div", "search-meta", "");
      live.appendChild(S.meta);
      S.results = el("div", "results");
      live.appendChild(S.results);
    },
    mode(m) { if (m !== "off" && !S.input.value) search(SUGGEST[0]); },
  });
})();
