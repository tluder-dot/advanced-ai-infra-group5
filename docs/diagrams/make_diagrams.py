"""Draw the two architecture views of docs/ARCHITECTURE.md, as Excalidraw files (editable on excalidraw.com)
and SVG, from ONE description below. Plain Python 3.

    python3 docs/diagrams/make_diagrams.py          # writes docs/system-view.{excalidraw,svg}, docs/detailed-architecture.{...}
    # PNG: render each SVG with Chrome (no other tool needed):
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --screenshot=docs/system-view.png \
        --window-size=1090,600 --hide-scrollbars docs/system-view.svg

Shapes follow the course's grammar (S7): a service = a box with a header stripe; a store = a cylinder; a queue = a
box with stacked messages; outside Popote = dashed. Arrows: solid = pushed or called, label says pulled/pushed.
"""
import json
import random
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent
INK, ACCENT, OURS, STORE, MUTED, PUBLIC = "#14182b", "#2f6fde", "#e8f0ff", "#f3f4f8", "#6b7280", "#c2410c"


# ---------- the two drawings ----------
def system_view():
    B = {
        "city":   dict(x=40, y=60, w=230, h=74, kind="external", title="the city (hub)", sub="live orders, deliveries"),
        "route":  dict(x=40, y=230, w=230, h=74, kind="service", title="route", sub="ETA of an order"),
        "watch":  dict(x=410, y=140, w=250, h=84, kind="ours", title="late watcher", sub="will it be 5+ min late?"),
        "queue":  dict(x=410, y=310, w=250, h=74, kind="queue", title="queue", sub="one job per order and stage"),
        "worker": dict(x=410, y=470, w=250, h=84, kind="ours", title="gesture workers x2", sub="held out? message / voucher"),
        "churn":  dict(x=40, y=470, w=230, h=84, kind="service", title="churn", sub="risk, model version"),
        "db":     dict(x=800, y=462, w=250, h=100, kind="store", title="db (Postgres)", sub="gesture + message together"),
        "relay":  dict(x=800, y=310, w=250, h=74, kind="ours", title="relay", sub="time to live, rate limit, retry"),
        "notify": dict(x=800, y=140, w=250, h=84, kind="service", title="notify", sub="the same key = sent once"),
        "phone":  dict(x=800, y=10, w=250, h=60, kind="external", title="her phone", sub=""),
    }
    A = [("city", "watch", "pulled, every 2 s", "r", "l"), ("route", "watch", "ETA (call)", "r", "l"),
         ("watch", "queue", "an event, once", "b", "t"), ("queue", "worker", "pulled, 10 s lease", "b", "t"),
         ("worker", "churn", "risk (1 s)", "l", "r"), ("worker", "db", "1 transaction", "r", "l"),
         ("db", "relay", "the outbox, pulled", "t", "b"), ("relay", "notify", "message + its key", "t", "b"),
         ("notify", "phone", "stream or push", "t", "b")]
    return "System view: the late-delivery apology", B, A, [], (1090, 600)


def detailed_view():
    C1, C2, C3, C4 = 30, 420, 830, 1200
    B = {
        "browser": dict(x=C4, y=30, w=260, h=60, kind="external", title="a browser (staff)", sub="127.0.0.1 only"),
        "hub":     dict(x=C2, y=170, w=250, h=92, kind="service", title="hub: the city  :8000", sub="snapshot, events, order state", public=True),
        "api":     dict(x=C4, y=170, w=260, h=92, kind="ours", title="apology API  :8007", sub="dashboard, /metrics, drills", note="reads db and queue", public=True),
        "route":   dict(x=C1, y=340, w=230, h=84, kind="service", title="route", sub="GET /eta, map x 1.74 (p90)"),
        "watch":   dict(x=C2, y=340, w=250, h=96, kind="ours", title="apology-watch", sub="every 2 s, median ride >= 5 min", note="memory: worst prediction"),
        "notify":  dict(x=C3, y=340, w=280, h=96, kind="service", title="notify", sub="the same key = sent once", note="memory: messages, keys"),
        "phone":   dict(x=C4, y=352, w=260, h=72, kind="external", title="her phone", sub="stream (app open) or push"),
        "queue":   dict(x=C2, y=520, w=250, h=96, kind="queue", title="queue (Redis #2)", sub="jobs, lease 10 s, retry, dead", note="marks 3 days, AOF, noeviction"),
        "relay":   dict(x=C3, y=520, w=280, h=96, kind="ours", title="apology-relay", sub="time to live, 20 msg/s, retries", note="row lock (SKIP LOCKED)"),
        "churn":   dict(x=C1, y=700, w=230, h=84, kind="service", title="churn", sub="risk + model version"),
        "worker":  dict(x=C2, y=700, w=250, h=96, kind="ours", title="apology-worker x2", sub="sha256: held out? decide", note="no state in memory"),
        "db":      dict(x=C3, y=690, w=280, h=120, kind="store", title="db (Postgres)", sub="history, apology.gestures,", note="outbox, deliveries"),
        "redis":   dict(x=C1, y=860, w=230, h=84, kind="store", title="redis", sub="profiles, 24 h TTL"),
    }
    A = [("browser", "api", "GET :8007", "b", "t"), ("browser", "hub", "GET :8000", "l", "t"),
         ("hub", "api", "/metrics, pulled every 2 s", "r", "l"),
         ("hub", "watch", "pulled every 2 s", "b", "t"), ("route", "watch", "pulled, 1.5 s", "r", "l"),
         ("watch", "queue", "pushed once (atomic)", "b", "t"), ("queue", "worker", "pulled, lease 10 s", "b", "t"),
         ("churn", "worker", "1 s, else unknown", "r", "l"), ("redis", "churn", "cache", "t", "b"),
         ("worker", "db", "1 transaction, key", "r", "l"), ("db", "relay", "pulled, 0.25 s", "t", "b"),
         ("relay", "notify", "pushed, key, retry until TTL", "t", "b"), ("notify", "phone", "pushed", "r", "l")]
    zones = [dict(x=15, y=135, w=1135, h=845, label="PRIVATE: the compose network, every box called by name", at="bottom"),
             dict(x=400, y=148, w=1080, h=132, label="PUBLIC on this laptop (127.0.0.1): only 8000 and 8007", public=True, lx=290)]
    return "Detailed architecture: the late-delivery apology", B, A, zones, (1500, 1000)


# ---------- geometry ----------
def side(b, k):
    return {"l": (b["x"], b["y"] + b["h"] / 2), "r": (b["x"] + b["w"], b["y"] + b["h"] / 2),
            "t": (b["x"] + b["w"] / 2, b["y"]), "b": (b["x"] + b["w"] / 2, b["y"] + b["h"])}[k]


def path(ba, bb, sa, sb):
    """Right-angle path from box ba (side sa) to box bb (side sb); straight when the boxes face each other."""
    (x1, y1), (x2, y2) = side(ba, sa), side(bb, sb)
    if sa in "lr" and sb in "lr":
        if bb["y"] <= y1 <= bb["y"] + bb["h"]:
            return [(x1, y1), (x2, y1)]
        mx = (x1 + x2) / 2
        return [(x1, y1), (mx, y1), (mx, y2), (x2, y2)]
    if sa in "tb" and sb in "tb":
        if bb["x"] <= x1 <= bb["x"] + bb["w"]:
            return [(x1, y1), (x1, y2)]
        my = (y1 + y2) / 2
        return [(x1, y1), (x1, my), (x2, my), (x2, y2)]
    return [(x1, y1), (x2, y1), (x2, y2)] if sa in "lr" else [(x1, y1), (x1, y2), (x2, y2)]


def label_at(pts):
    segs = list(zip(pts, pts[1:]))
    (ax, ay), (bx, by) = max(segs, key=lambda s: abs(s[1][0] - s[0][0]) + abs(s[1][1] - s[0][1]))
    return (ax + bx) / 2, (ay + by) / 2


# ---------- SVG ----------
def esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def svg(title, B, A, zones, size):
    W, H = size
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
           f'font-family="Helvetica, Arial, sans-serif">',
           '<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" '
           f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{INK}"/></marker></defs>',
           f'<rect width="{W}" height="{H}" fill="#ffffff"/>']
    for z in zones:
        col = PUBLIC if z.get("public") else MUTED
        out.append(f'<rect x="{z["x"]}" y="{z["y"]}" width="{z["w"]}" height="{z["h"]}" rx="14" fill="none" '
                   f'stroke="{col}" stroke-width="1.5" stroke-dasharray="7 5"/>')
        ly = z["y"] + z["h"] - 12 if z.get("at") == "bottom" else z["y"] + 20
        out.append(f'<text x="{z["x"] + z.get("lx", 14)}" y="{ly}" font-size="13" font-weight="bold" fill="{col}">{esc(z["label"])}</text>')
    for a, b, label, sa, sb in A:
        pts = path(B[a], B[b], sa, sb)
        d = " ".join(f"{x:.0f},{y:.0f}" for x, y in pts)
        out.append(f'<polyline points="{d}" fill="none" stroke="{INK}" stroke-width="1.6" marker-end="url(#arr)"/>')
        mx, my = label_at(pts)
        w = 6.3 * len(label) + 10
        out.append(f'<rect x="{mx - w / 2:.0f}" y="{my - 10:.0f}" width="{w:.0f}" height="18" rx="4" fill="#ffffff" opacity="0.92"/>')
        out.append(f'<text x="{mx:.0f}" y="{my + 4:.0f}" font-size="11.5" text-anchor="middle" fill="{ACCENT}">{esc(label)}</text>')
    for k, b in B.items():
        x, y, w, h, kind = b["x"], b["y"], b["w"], b["h"], b["kind"]
        fill = OURS if kind == "ours" else STORE if kind in ("store", "queue") else "#ffffff"
        if kind == "store":
            ry = 10
            out.append(f'<path d="M{x},{y + ry} L{x},{y + h - ry} A{w / 2},{ry} 0 0 0 {x + w},{y + h - ry} L{x + w},{y + ry}" '
                       f'fill="{fill}" stroke="{INK}" stroke-width="1.6"/>')
            out.append(f'<ellipse cx="{x + w / 2}" cy="{y + ry}" rx="{w / 2}" ry="{ry}" fill="{fill}" stroke="{INK}" stroke-width="1.6"/>')
            ty = y + 2 * ry + 18
        else:
            dash = ' stroke-dasharray="7 5"' if kind == "external" else ""
            out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" fill="{fill}" stroke="{INK}" stroke-width="1.6"{dash}/>')
            if kind in ("service", "ours"):
                out.append(f'<rect x="{x}" y="{y}" width="{w}" height="7" rx="3" fill="{ACCENT if kind == "ours" else INK}"/>')
            if kind == "queue":
                for i in range(4):
                    out.append(f'<rect x="{x + w - 58 + i * 12}" y="{y + 10}" width="9" height="16" rx="2" '
                               f'fill="{"#ffffff" if i < 3 else INK}" stroke="{INK}" stroke-width="1.2"/>')
            ty = y + 30
        out.append(f'<text x="{x + 12}" y="{ty}" font-size="15" font-weight="bold" fill="{INK}">{esc(b["title"])}</text>')
        if b.get("sub"):
            out.append(f'<text x="{x + 12}" y="{ty + 20}" font-size="12.5" fill="{MUTED}">{esc(b["sub"])}</text>')
        if b.get("note"):
            out.append(f'<text x="{x + 12}" y="{ty + 38}" font-size="12" font-style="italic" fill="{MUTED}">{esc(b["note"])}</text>')
        if b.get("public"):
            out.append(f'<text x="{x + w - 12}" y="{y + h - 10}" font-size="11" font-weight="bold" text-anchor="end" fill="{PUBLIC}">PUBLIC</text>')
    out.append(f'<text x="{W - 16}" y="{H - 8}" font-size="12" text-anchor="end" fill="{MUTED}">{esc(title)} · Group 5 · '
               f'blue stripe = ours, black = from the course labs, dashed = outside Popote</text>')
    out.append("</svg>")
    return "\n".join(out)


# ---------- Excalidraw ----------
rng = random.Random(5)


def base(kind, x, y, w, h, **kw):
    return {"id": f"{kind}-{rng.randrange(10**9)}", "type": kind, "x": x, "y": y, "width": w, "height": h, "angle": 0,
            "strokeColor": kw.get("stroke", INK), "backgroundColor": kw.get("bg", "transparent"), "fillStyle": "solid",
            "strokeWidth": 2, "strokeStyle": kw.get("style", "solid"), "roughness": 1, "opacity": 100, "groupIds": [],
            "frameId": None, "roundness": kw.get("roundness", {"type": 3}), "seed": rng.randrange(10**9),
            "version": 1, "versionNonce": rng.randrange(10**9), "isDeleted": False, "boundElements": None,
            "updated": 1764500000000, "link": None, "locked": False}


def text(x, y, t, size=16, color=INK):
    e = base("text", x, y, max(20, 0.55 * size * len(t)), size * 1.25, stroke=color, roundness=None)
    e.update({"text": t, "fontSize": size, "fontFamily": 2, "textAlign": "left", "verticalAlign": "top",
              "containerId": None, "originalText": t, "lineHeight": 1.25, "autoResize": True})
    return e


def excalidraw(title, B, A, zones, size):
    els = []
    for z in zones:
        els.append(base("rectangle", z["x"], z["y"], z["w"], z["h"], stroke=PUBLIC if z.get("public") else MUTED, style="dashed"))
        ly = z["y"] + z["h"] - 26 if z.get("at") == "bottom" else z["y"] + 6
        els.append(text(z["x"] + z.get("lx", 14), ly, z["label"], 14, PUBLIC if z.get("public") else MUTED))
    for k, b in B.items():
        bg = OURS if b["kind"] == "ours" else STORE if b["kind"] in ("store", "queue") else "transparent"
        shape = "ellipse" if b["kind"] == "store" else "rectangle"
        els.append(base(shape, b["x"], b["y"], b["w"], b["h"], bg=bg, style="dashed" if b["kind"] == "external" else "solid",
                        roundness={"type": 2} if shape == "ellipse" else {"type": 3}))
        els.append(text(b["x"] + 12, b["y"] + 14, b["title"], 17))
        if b.get("sub"):
            els.append(text(b["x"] + 12, b["y"] + 38, b["sub"], 13, MUTED))
        if b.get("note"):
            els.append(text(b["x"] + 12, b["y"] + 58, b["note"], 13, MUTED))
    for a, b, label, sa, sb in A:
        pts = path(B[a], B[b], sa, sb)
        (x1, y1) = pts[0]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        arrow = base("arrow", x1, y1, max(xs) - min(xs), max(ys) - min(ys), roundness=None)
        arrow.update({"points": [[x - x1, y - y1] for x, y in pts], "lastCommittedPoint": None, "startBinding": None,
                      "endBinding": None, "startArrowhead": None, "endArrowhead": "arrow", "elbowed": False})
        els.append(arrow)
        mx, my = label_at(pts)
        els.append(text(mx - 3.2 * len(label), my - 9, label, 13, ACCENT))
    els.append(text(16, size[1] - 26, title + " · Group 5", 14, MUTED))
    return {"type": "excalidraw", "version": 2, "source": "https://excalidraw.com", "elements": els,
            "appState": {"gridSize": None, "viewBackgroundColor": "#ffffff"}, "files": {}}


def main():
    for name, view in (("system-view", system_view), ("detailed-architecture", detailed_view)):
        title, B, A, zones, size = view()
        (DOCS / f"{name}.svg").write_text(svg(title, B, A, zones, size))
        (DOCS / f"{name}.excalidraw").write_text(json.dumps(excalidraw(title, B, A, zones, size), indent=1))
        print(f"wrote docs/{name}.svg and docs/{name}.excalidraw ({size[0]} x {size[1]})")


if __name__ == "__main__":
    main()
