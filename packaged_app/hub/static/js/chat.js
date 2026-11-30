/* Chat panel (session 5): the customer followed by the phone asks YOUR talk service (POST /chat).
   The answer shows which tools the model called and how long it took. In preview: a template. */
"use strict";
(function () {
  const S = {history: []};
  const SUGGEST = ["where is my order?", "an item is missing", "when will it arrive?"];

  function bubble(role, text, meta) {
    const b = el("div", "msg " + role);
    b.appendChild(el("p", "", text));
    if (meta) b.appendChild(el("small", "", meta));
    S.log.appendChild(b);
    S.log.scrollTop = S.log.scrollHeight;
    return b;
  }

  async function send(text) {
    const m = Room.mode("chat");
    if (!text || !(m === "live" || m === "preview") || !Room.followed) return;
    bubble("user", text);
    const wait = bubble("bot typing", "\u2026");
    const url = m === "live" ? "/api/svc/talk/chat" : "/api/preview/chat";
    const start = performance.now();
    try {
      const r = await postJSON(url, {customer_id: Room.followed, message: text, history: S.history.slice(-6)});
      wait.remove();
      const tools = (r.tools_used || []).map(t => t.name).join(", ");
      const ms = (r.timings_ms && r.timings_ms.total) || (performance.now() - start);
      const meta = [fmtMs(ms), tools && "tools: " + tools, r.tokens_per_s && r.tokens_per_s.toFixed(0) + " tok/s",
                    r.model].filter(Boolean).join(" \u00b7 ");
      bubble("bot", r.reply, meta);
      S.history.push({role: "user", content: text}, {role: "assistant", content: r.reply});
    } catch (e) {
      wait.remove();
      bubble("bot err", `talk answered: ${e.message}`);
    }
  }

  function who() {
    const c = Room.customer(Room.followed);
    S.who.textContent = c ? `chatting as ${c.name} (the phone's customer)` : "waiting for a customer\u2026";
  }

  Room.panel("chat", {
    init(live) {
      S.who = el("div", "chat-who", "");
      live.appendChild(S.who);
      S.log = el("div", "chat-log");
      live.appendChild(S.log);
      const chips = el("div", "chips");
      for (const s of SUGGEST) {
        const c = el("button", "chip", s);
        c.addEventListener("click", () => send(s));
        chips.appendChild(c);
      }
      live.appendChild(chips);
      const f = el("form", "chat-form");
      const input = el("input");
      input.placeholder = "Ask Popote\u2026";
      f.appendChild(input);
      f.appendChild(el("button", "", "Send"));
      f.addEventListener("submit", ev => { ev.preventDefault(); send(input.value.trim()); input.value = ""; });
      live.appendChild(f);
      Room.on("followed", () => { S.history = []; S.log.textContent = ""; who(); });
      who();
    },
    mode() { who(); },
  });
})();
