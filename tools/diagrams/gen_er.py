"""Adapted diagram generator. See README.md and PROVENANCE.json."""

import math

# ---- стиль ----
STYLE = """
  .bg{fill:#ffffff}
  .ent{fill:#dbe7ff;stroke:#1b3a6b;stroke-width:2}
  .ext{fill:#ececec;stroke:#888;stroke-width:1.6;stroke-dasharray:5 3}
  text.entt{fill:#10264d;font-weight:600}
  text.extt{fill:#555;font-weight:600}
  .rel{fill:#fff3cd;stroke:#7a5b00;stroke-width:1.6}
  text.relt{fill:#4a3800}
  .att{fill:#eafbea;stroke:#2f6b34;stroke-width:1.3}
  text.attt{fill:#1e4522}
  text.key{text-decoration:underline}
  .link{stroke:#6b6b6b;stroke-width:1.1}
  .rlink{stroke:#333;stroke-width:1.8}
  text.card{fill:#b00000;font-weight:700;font-size:13px}
  text.title{fill:#10264d;font-weight:700}
  text.leg{fill:#333;font-size:12.5px}
"""


def tw(s, f=12.5):  # оценка ширины текста
    return len(s) * f * 0.56


# ---- раскладка: радиальная hub-and-spoke ----
def hub_layout(ents, rels):
    deg = {e: 0 for e in ents}
    for r in rels:
        deg[r[1]] += 1
        deg[r[2]] += 1
    hub = max(ents.keys(), key=lambda e: deg[e])
    sats = [e for e in ents if e != hub]
    N = len(sats)
    R = max(400, int(N * 62))
    P = {hub: [0.0, 0.0]}
    for i, e in enumerate(sats):
        ang = -math.pi / 2 + 2 * math.pi * i / max(N, 1)
        P[e] = [R * math.cos(ang), R * math.sin(ang)]
    rpos = {}
    for i, r in enumerate(rels):
        a, b = P[r[1]], P[r[2]]
        rpos["__r%d" % i] = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]
    return P, rpos, hub, sats, N


def gen(mod):
    name, ents, rels = mod["title"], mod["ents"], mod["rels"]
    ext = mod.get("ext", set())
    epos, rpos, hub, sats, N = hub_layout(ents, rels)
    P = {}
    P.update(epos)
    P.update(rpos)
    rnodes = list(rpos.keys())
    # геометрия сущностей
    ebox = {}
    for e in ents:
        w = max(150, tw(e, 14) + 34)
        h = 52
        ebox[e] = (w, h)
    # атрибуты
    attr_items = []  # (cx,cy,text,key,ent)
    for e, attrs in ents.items():
        cx, cy = P[e]
        n = len(attrs)
        if e == hub:
            gaps = (
                [-math.pi / 2 + 2 * math.pi * (i + 0.5) / N for i in range(N)]
                if N > 0
                else [-math.pi / 2]
            )
            for j, (atxt, key) in enumerate(attrs):
                ang = gaps[j % len(gaps)]
                rad = ebox[e][0] / 2 + 74 + (j // len(gaps)) * 52
                attr_items.append(
                    [cx + rad * math.cos(ang), cy + rad * math.sin(ang), atxt, key, e]
                )
        else:
            base = math.atan2(cy, cx)  # наружу от центра
            span = min(math.pi * 1.2, 0.5 * n) if n > 1 else 0
            R2 = ebox[e][0] / 2 + 82
            for j, (atxt, key) in enumerate(attrs):
                ang = base + ((-span / 2) + span * j / (n - 1)) if n > 1 else base
                attr_items.append(
                    [cx + R2 * math.cos(ang), cy + R2 * math.sin(ang), atxt, key, e]
                )
    # релаксация коллизий атрибутов (отталкивание от боксов сущностей и друг от друга)
    for _ in range(60):
        for it in attr_items:
            ax, ay = it[0], it[1]
            arx = max(34, tw(it[2]) / 2 + 12)
            ary = 21
            # от сущностей
            for e in ents:
                ex, ey = P[e]
                ew, eh = ebox[e]
                dx = ax - ex
                dy = ay - ey
                if abs(dx) < ew / 2 + arx + 8 and abs(dy) < eh / 2 + ary + 8:
                    d = math.hypot(dx, dy) + 1e-4
                    it[0] += dx / d * 6
                    it[1] += dy / d * 6
            # от других атрибутов
            for jt in attr_items:
                if jt is it:
                    continue
                dx = it[0] - jt[0]
                dy = it[1] - jt[1]
                d = math.hypot(dx, dy) + 1e-4
                if d < 96:
                    it[0] += dx / d * 4
                    it[1] += dy / d * 4
    # bbox
    xs, ys = [], []

    def acc(x, y, rx, ry):
        xs.append(x - rx)
        xs.append(x + rx)
        ys.append(y - ry)
        ys.append(y + ry)

    for e in ents:
        acc(P[e][0], P[e][1], ebox[e][0] / 2, ebox[e][1] / 2)
    for r in rnodes:
        acc(P[r][0], P[r][1], 66, 34)
    for it in attr_items:
        acc(it[0], it[1], max(34, tw(it[2]) / 2 + 12), 21)
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    PAD, TOP, BOT = 40, 66, 118
    ox = PAD - minx
    oy = TOP - miny
    W = max(520, (maxx - minx) + 2 * PAD)  # room for legend
    H = TOP + (maxy - miny) + PAD + BOT

    def X(v):
        return round(v + ox, 1)

    def Y(v):
        return round(v + oy, 1)

    s = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" font-family="\'Segoe UI\',Arial,sans-serif" font-size="12.5px">'
        % (W, H, W, H)
    ]
    s.append("<style>%s</style>" % STYLE)
    s.append('<rect class="bg" x="0" y="0" width="%d" height="%d"/>' % (W, H))
    s.append('<text class="title" x="24" y="38" font-size="18">%s</text>' % name)
    # линии связей + атрибутов (под фигурами)
    for i, r in enumerate(rels):
        rn = "__r%d" % i
        s.append(
            '<line class="rlink" x1="%s" y1="%s" x2="%s" y2="%s"/>'
            % (X(P[r[1]][0]), Y(P[r[1]][1]), X(P[rn][0]), Y(P[rn][1]))
        )
        s.append(
            '<line class="rlink" x1="%s" y1="%s" x2="%s" y2="%s"/>'
            % (X(P[rn][0]), Y(P[rn][1]), X(P[r[2]][0]), Y(P[r[2]][1]))
        )
    for it in attr_items:
        s.append(
            '<line class="link" x1="%s" y1="%s" x2="%s" y2="%s"/>'
            % (X(it[0]), Y(it[1]), X(P[it[4]][0]), Y(P[it[4]][1]))
        )
    # кардинальности
    for i, r in enumerate(rels):
        rn = "__r%d" % i
        for ent, card in ((r[1], r[3]), (r[2], r[4])):
            fx = P[rn][0] + (P[ent][0] - P[rn][0]) * 0.62
            fy = P[rn][1] + (P[ent][1] - P[rn][1]) * 0.62
            s.append(
                '<text class="card" x="%s" y="%s" text-anchor="middle">%s</text>'
                % (X(fx), Y(fy) + 4, card)
            )
    # ромбы связей
    for i, r in enumerate(rels):
        rn = "__r%d" % i
        cx, cy = X(P[rn][0]), Y(P[rn][1])
        hw = max(58, tw(r[0]) / 2 + 16)
        hh = 30
        s.append(
            '<polygon class="rel" points="%s,%s %s,%s %s,%s %s,%s"/>'
            % (cx - hw, cy, cx, cy - hh, cx + hw, cy, cx, cy + hh)
        )
        s.append(
            '<text class="relt" x="%s" y="%s" text-anchor="middle">%s</text>'
            % (cx, cy + 4, r[0])
        )
    # сущности
    for e in ents:
        cx, cy = X(P[e][0]), Y(P[e][1])
        w, h = ebox[e]
        cls = "ext" if e in ext else "ent"
        tcls = "extt" if e in ext else "entt"
        s.append(
            '<rect class="%s" x="%s" y="%s" width="%s" height="%s" rx="3"/>'
            % (cls, cx - w / 2, cy - h / 2, w, h)
        )
        s.append(
            '<text class="%s" x="%s" y="%s" text-anchor="middle" font-size="14">%s</text>'
            % (tcls, cx, cy + 5, e)
        )
    # атрибуты
    for it in attr_items:
        cx, cy = X(it[0]), Y(it[1])
        rx = max(34, tw(it[2]) / 2 + 12)
        s.append(
            '<ellipse class="att" cx="%s" cy="%s" rx="%s" ry="21"/>' % (cx, cy, rx)
        )
        kc = " key" if it[3] else ""
        s.append(
            '<text class="attt%s" x="%s" y="%s" text-anchor="middle">%s</text>'
            % (kc, cx, cy + 4, it[2])
        )
    # легенда
    ly = H - BOT + 20
    s.append(
        '<rect x="24" y="%d" width="470" height="86" rx="6" fill="#fafafa" stroke="#ccc"/>'
        % ly
    )
    s.append(
        '<text class="title" x="40" y="%d" font-size="13">Обозначения</text>'
        % (ly + 20)
    )
    s.append(
        '<rect class="ent" x="40" y="%d" width="40" height="22" rx="3"/><text class="leg" x="88" y="%d">сущность</text>'
        % (ly + 32, ly + 47)
    )
    s.append(
        '<polygon class="rel" points="%d,%d %d,%d %d,%d %d,%d"/><text class="leg" x="220" y="%d">связь</text>'
        % (180, ly + 43, 200, ly + 30, 220, ly + 43, 200, ly + 56, ly + 47)
    )
    s.append(
        '<ellipse class="att" cx="285" cy="%d" rx="24" ry="14"/><text class="leg" x="320" y="%d">атрибут</text>'
        % (ly + 43, ly + 47)
    )
    s.append(
        '<text class="leg" x="40" y="%d">ключ — подчёркнут · кардинальность: 1, N, M · пунктир — внешняя сущность</text>'
        % (ly + 74)
    )
    s.append("</svg>")
    return "\n".join(s)


if __name__ == "__main__":
    import json
    import sys
    from pathlib import Path

    if len(sys.argv) != 3:
        raise SystemExit("Usage: gen_er.py MODEL.json OUTPUT.svg")
    model = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    if not model.get("ents"):
        raise SystemExit("Model must contain nonempty ents")
    Path(sys.argv[2]).write_text(gen(model), encoding="utf-8")
