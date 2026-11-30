"""Adapted diagram generator. See README.md and PROVENANCE.json."""

import re
import sys

FS_NAME, FS_STE, FS_MSG, FS_GUARD = 15, 12, 14, 12.5
MARGIN = 20
HEAD_H = 44  # высота шапки участника
ROW = 32  # шаг сообщения
SELF_W, SELF_H = 46, 26  # петля self
NOTE_PAD = 8
FR_LABEL = 24  # высота ярлыка фрагмента
FR_SECT = 22  # высота строки else
FR_ENDPAD = 12
FR_BASE = 13  # отступ рамки от крайних лайфлайнов
FR_INSET = 5  # поднутрение на уровень вложенности
GAP_MIN = 18
ECOL = "#444"
BORD = "#2b2b2b"
FRCOL = "#8a8a8a"
NOTEF = "#fdf6da"
NOTEB = "#c9b36b"


def tw(s, fs, bold=False):
    return len(s) * fs * (0.6 if bold else 0.55)


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def wrap(text, maxw=150):
    # максимум 2 строки: разрыв после ',', ' ' или '(' — выбираем тот, что МИНИМИЗИРУЕТ длиннейшую строку
    if tw(text, FS_MSG) <= maxw:
        return [text]
    cands = sorted({i + 1 for i, ch in enumerate(text) if ch in ",( "} - {0, len(text)})
    if not cands:
        return [text]

    def maxline(c):
        return max(tw(text[:c].strip(), FS_MSG), tw(text[c:].strip(), FS_MSG))

    c = min(cands, key=maxline)
    return [text[:c].strip(), text[c:].strip()]


LH = 15  # межстрочный интервал подписи


def wrap_name(s, maxw=84):
    if " " in s:
        p = s.split(" ", 1)
        return p
    if tw(s, FS_NAME, True) <= maxw:
        return [s]
    bounds = [i for i in range(1, len(s)) if s[i].isupper() and s[i - 1].islower()]
    if not bounds:
        return [s]
    mid = len(s) / 2.0
    b = min(bounds, key=lambda i: abs(i - mid))
    return [s[:b], s[b:]]


# ------------------------------------------------------------------ parse
def parse(text):
    stereo = {}
    order = []
    labels = {}
    is_actor = {}
    events = []
    frag_id = 0
    stack = []
    ARROW = re.compile(r"^(\w+)\s*(-->>|->>|-->|->)\s*(\w+)\s*:\s*(.*)$")
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = re.match(r"%%stereo:(\w+)=(\w+)", line)
        if m:
            stereo[m.group(1)] = m.group(2)
            continue
        if line.startswith("%%") or line == "sequenceDiagram":
            continue
        m = re.match(r"(participant|actor)\s+(\w+)(?:\s+as\s+(.*))?$", line)
        if m:
            kind, alias, lab = m.group(1), m.group(2), m.group(3)
            if alias not in labels:
                order.append(alias)
            labels[alias] = (lab or alias).strip()
            is_actor[alias] = (kind == "actor") or stereo.get(alias) == "actor"
            continue
        m = re.match(r"[Nn]ote\s+over\s+([\w, ]+):\s*(.*)$", line)
        if m:
            parts = [p.strip() for p in m.group(1).split(",")]
            events.append({"t": "note", "parts": parts, "text": m.group(2).strip()})
            continue
        m = re.match(r"(alt|opt|loop|par|critical)\s+(.*)$", line)
        if m:
            frag_id += 1
            stack.append(frag_id)
            events.append(
                {
                    "t": "frag",
                    "kind": m.group(1),
                    "guard": m.group(2).strip(),
                    "id": frag_id,
                }
            )
            continue
        m = re.match(r"else\s*(.*)$", line)
        if m:
            events.append(
                {
                    "t": "sect",
                    "guard": m.group(1).strip(),
                    "id": stack[-1] if stack else 0,
                }
            )
            continue
        if line == "end":
            fid = stack.pop() if stack else 0
            events.append({"t": "end", "id": fid})
            continue
        m = ARROW.match(line)
        if m:
            src, arr, dst, txt = m.group(1), m.group(2), m.group(3), m.group(4)
            for a in (src, dst):
                if a not in labels:
                    order.append(a)
                    labels[a] = a
                    is_actor[a] = stereo.get(a) == "actor"
            events.append(
                {
                    "t": "msg",
                    "src": src,
                    "dst": dst,
                    "text": txt.strip(),
                    "dashed": arr.startswith("--"),
                    "self": src == dst,
                }
            )
            continue
    return order, labels, stereo, is_actor, events


# ------------------------------------------------------------------ layout
def build(order, labels, stereo, is_actor, events):
    idx = {a: i for i, a in enumerate(order)}
    n = len(order)
    for e in events:
        if e["t"] == "msg":
            e["lines"] = wrap(e["text"])
    # ширина шапки участника
    hw = []
    nmlines = {}
    for a in order:
        nl = wrap_name(labels[a])
        nmlines[a] = nl
        w = (
            max(
                max(tw(l, FS_NAME, True) for l in nl),
                tw("«%s»" % stereo.get(a, ""), FS_STE),
            )
            + 9
        )
        hw.append(max(w, 54))
    maxnl = max((len(nmlines[a]) for a in order), default=1)
    HEAD_H = 16 + maxnl * 17 + 5
    # зазоры: прямые сообщения задают свой промежуток вплотную (маленькое поле PAD),
    # пересекающие несколько столбцов лишь добавляют НЕДОСТАЧУ по сумме (не раздувают каждый).
    PAD = 5
    gap = [GAP_MIN] * max(n - 1, 0)
    spanning = []
    for e in events:
        if e["t"] == "msg" and not e["self"]:
            i, j = idx[e["src"]], idx[e["dst"]]
            lo, hi = min(i, j), max(i, j)
            need = max(tw(l, FS_MSG) for l in e["lines"]) + PAD
            if hi - lo == 1:
                gap[lo] = max(gap[lo], need)
            else:
                spanning.append((lo, hi, need))
        if e["t"] == "msg" and e["self"]:
            i = idx[e["src"]]
            need = max(tw(l, FS_MSG) for l in e["lines"]) + SELF_W + 16
            if i < n - 1:
                gap[i] = max(gap[i], need)
    for lo, hi, need in sorted(spanning, key=lambda t: -t[2]):
        cur = sum(gap[lo:hi])
        if cur < need:
            add = (need - cur) / (hi - lo)
            for k in range(lo, hi):
                gap[k] += add
    # X участников
    X = [0.0] * n
    X[0] = MARGIN + hw[0] / 2
    for i in range(1, n):
        X[i] = X[i - 1] + hw[i - 1] / 2 + gap[i - 1] + hw[i] / 2
    total_w = X[-1] + hw[-1] / 2 + MARGIN

    # Y-раскладка + involved диапазоны фрагментов
    y = MARGIN + HEAD_H + 18
    frag = {}  # id -> dict(top, bottom, lo, hi, kind, guard, depth, sections=[(y,guard)])
    active = []  # стек id

    def touch(i):
        for fid in active:
            frag[fid]["lo"] = min(frag[fid]["lo"], i)
            frag[fid]["hi"] = max(frag[fid]["hi"], i)

    for e in events:
        if e["t"] == "frag":
            frag[e["id"]] = {
                "top": y,
                "kind": e["kind"],
                "guard": e["guard"],
                "lo": n,
                "hi": -1,
                "depth": len(active),
                "sections": [],
            }
            active.append(e["id"])
            y += FR_LABEL
        elif e["t"] == "sect":
            frag[e["id"]]["sections"].append((y, e["guard"]))
            y += FR_SECT
        elif e["t"] == "end":
            frag[e["id"]]["bottom"] = y
            y += FR_ENDPAD
            if active and active[-1] == e["id"]:
                active.pop()
        elif e["t"] == "msg":
            extra = (len(e["lines"]) - 1) * LH
            e["y"] = y + ROW * 0.55 + extra
            touch(idx[e["src"]])
            touch(idx[e["dst"]])
            y += ROW + extra + (SELF_H if e["self"] else 0)
        elif e["t"] == "note":
            y += 8  # воздух над заметкой (не касаться стрелки)
            e["y"] = y
            ph = 16 * (e["text"].count("\n") + 1) + 2 * NOTE_PAD
            e["h"] = ph
            for p in e["parts"]:
                touch(idx.get(p, 0))
            y += ph + 14  # воздух под заметкой
    total_h = y + 12 + HEAD_H + MARGIN  # место под дубли шапок снизу
    return idx, X, hw, frag, total_h, total_w, HEAD_H, nmlines


# ------------------------------------------------------------------ render
def render(
    order,
    labels,
    stereo,
    is_actor,
    events,
    idx,
    X,
    hw,
    frag,
    total_h,
    total_w,
    HEAD_H,
    nmlines,
):
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %.1f %.1f" font-family="Segoe UI, Arial, sans-serif">'
        % (total_w, total_h)
    ]
    out.append(
        '<rect x="0" y="0" width="%.1f" height="%.1f" fill="#ffffff"/>'
        % (total_w, total_h)
    )
    head_bot = MARGIN + HEAD_H
    bottom_top = total_h - MARGIN - HEAD_H
    # лайфлайны
    for a in order:
        x = X[idx[a]]
        out.append(
            '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#b8b8b8" stroke-width="1" stroke-dasharray="3,3"/>'
            % (x, head_bot, x, bottom_top)
        )

    # фрагменты (под сообщениями)
    for fid, f in frag.items():
        if f["hi"] < 0:
            continue
        d = f["depth"]
        lft = X[f["lo"]] - (FR_BASE - d * FR_INSET)
        rgt = X[f["hi"]] + (FR_BASE - d * FR_INSET)
        top, bot = f["top"], f.get("bottom", total_h - MARGIN)
        out.append(
            '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="none" stroke="%s" stroke-width="1"/>'
            % (lft, top, rgt - lft, bot - top, FRCOL)
        )
        # ярлык
        kl = f["kind"]
        lw = tw(kl, FS_GUARD, True) + 14
        out.append(
            '<path d="M%.1f %.1f h%.1f l-6 8 h-%.1f z" fill="#eef0f4" stroke="%s" stroke-width="1"/>'
            % (lft, top, lw, lw - 6, FRCOL)
        )
        out.append(
            '<text x="%.1f" y="%.1f" font-size="%.1f" font-weight="700" fill="#333">%s</text>'
            % (lft + 6, top + 12, FS_GUARD, esc(kl))
        )
        if f["guard"]:
            out.append(
                '<text x="%.1f" y="%.1f" font-size="%.1f" font-style="italic" text-anchor="middle" fill="#333">[%s]</text>'
                % ((lft + rgt) / 2 + lw / 2, top + 12, FS_GUARD, esc(f["guard"]))
            )
        for sy, g in f["sections"]:
            out.append(
                '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1" stroke-dasharray="4,3"/>'
                % (lft, sy, rgt, sy, FRCOL)
            )
            out.append(
                '<text x="%.1f" y="%.1f" font-size="%.1f" font-style="italic" text-anchor="middle" fill="#333">[%s]</text>'
                % ((lft + rgt) / 2, sy + 13, FS_GUARD, esc(g))
            )

    def arrow(x1, x2, y, dashed):
        d = 'stroke-dasharray="6,4" ' if dashed else ""
        out.append(
            '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1.3" %s/>'
            % (x1, y, x2, y, ECOL, d)
        )
        s = 1 if x2 > x1 else -1
        if dashed:  # открытый V
            out.append(
                '<path d="M%.1f %.1f L%.1f %.1f M%.1f %.1f L%.1f %.1f" fill="none" stroke="%s" stroke-width="1.3"/>'
                % (x2 - s * 9, y - 4, x2, y, x2 - s * 9, y + 4, x2, y, ECOL)
            )
        else:  # закрашенный треугольник
            out.append(
                '<path d="M%.1f %.1f L%.1f %.1f L%.1f %.1f z" fill="%s"/>'
                % (x2, y, x2 - s * 10, y - 4, x2 - s * 10, y + 4, ECOL)
            )

    for e in events:
        if e["t"] == "msg":
            y = e["y"]
            xs = X[idx[e["src"]]]
            lines = e["lines"]
            nl = len(lines)
            if e["self"]:
                xr = xs + SELF_W
                out.append(
                    '<path d="M%.1f %.1f H%.1f V%.1f H%.1f" fill="none" stroke="%s" stroke-width="1.3"/>'
                    % (xs, y, xr, y + SELF_H, xs + 8, ECOL)
                )
                out.append(
                    '<path d="M%.1f %.1f L%.1f %.1f L%.1f %.1f z" fill="%s"/>'
                    % (
                        xs,
                        y + SELF_H,
                        xs + 10,
                        y + SELF_H - 4,
                        xs + 10,
                        y + SELF_H + 4,
                        ECOL,
                    )
                )
                for li, l in enumerate(lines):
                    out.append(
                        '<text x="%.1f" y="%.1f" font-size="%.1f" fill="#222">%s</text>'
                        % (
                            xr + 6,
                            y + SELF_H / 2 + 3 + (li - (nl - 1) / 2) * LH,
                            FS_MSG,
                            esc(l),
                        )
                    )
            else:
                xd = X[idx[e["dst"]]]
                arrow(xs, xd, y, e["dashed"])
                for li, l in enumerate(lines):
                    out.append(
                        '<text x="%.1f" y="%.1f" font-size="%.1f" text-anchor="middle" fill="#222">%s</text>'
                        % ((xs + xd) / 2, y - 6 - (nl - 1 - li) * LH, FS_MSG, esc(l))
                    )
        elif e["t"] == "note":
            xsi = [X[idx.get(p, 0)] for p in e["parts"]]
            cx = sum(xsi) / len(xsi)
            w = max(tw(e["text"], FS_MSG) + 2 * NOTE_PAD, 60)
            h = e["h"]
            out.append(
                '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" stroke="%s" stroke-width="1"/>'
                % (cx - w / 2, y, w, h, NOTEF, NOTEB)
            )
            out.append(
                '<text x="%.1f" y="%.1f" font-size="%.1f" text-anchor="middle" fill="#333">%s</text>'
                % (cx, y + h / 2 + 4, FS_MSG, esc(e["text"]))
            )

    # шапки участников (поверх) — сверху и дублем снизу
    def head(topy):
        for a in order:
            x = X[idx[a]]
            st = stereo.get(a, "")
            nl = nmlines[a]
            if is_actor.get(a):
                out.append(
                    '<circle cx="%.1f" cy="%.1f" r="7" fill="#fff" stroke="%s" stroke-width="1.4"/>'
                    % (x, topy + 8, BORD)
                )
                out.append(
                    '<path d="M%.1f %.1f V%.1f M%.1f %.1f H%.1f M%.1f %.1f L%.1f %.1f M%.1f %.1f L%.1f %.1f" stroke="%s" stroke-width="1.4" fill="none"/>'
                    % (
                        x,
                        topy + 15,
                        topy + 28,
                        x - 9,
                        topy + 20,
                        x + 9,
                        x,
                        topy + 28,
                        x - 8,
                        topy + 38,
                        x,
                        topy + 28,
                        x + 8,
                        topy + 38,
                        BORD,
                    )
                )
                out.append(
                    '<text x="%.1f" y="%.1f" font-size="%.1f" font-weight="700" text-anchor="middle" fill="#111">%s</text>'
                    % (x, topy + HEAD_H + 16, FS_NAME, esc(labels[a]))
                )
            else:
                w = hw[idx[a]]
                out.append(
                    '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="3" fill="#eef2f8" stroke="%s" stroke-width="1.2"/>'
                    % (x - w / 2, topy, w, HEAD_H, BORD)
                )
                ty = topy + 14
                if st:
                    out.append(
                        '<text x="%.1f" y="%.1f" font-size="%.1f" font-style="italic" text-anchor="middle" fill="#555">%s</text>'
                        % (x, ty, FS_STE, esc("«%s»" % st))
                    )
                ty += 4
                for l in nl:
                    ty += 17
                    out.append(
                        '<text x="%.1f" y="%.1f" font-size="%.1f" font-weight="700" text-anchor="middle" fill="#111">%s</text>'
                        % (x, ty, FS_NAME, esc(l))
                    )

    head(MARGIN)
    head(bottom_top)
    out.append("</svg>")
    return "\n".join(out)


def main():
    if len(sys.argv) < 3:
        raise SystemExit("py gen_seq.py <in.mmd> <out.svg>")
    text = open(sys.argv[1], encoding="utf-8").read()
    order, labels, stereo, is_actor, events = parse(text)
    idx, X, hw, frag, total_h, total_w, HEAD_H, nmlines = build(
        order, labels, stereo, is_actor, events
    )
    svg = render(
        order,
        labels,
        stereo,
        is_actor,
        events,
        idx,
        X,
        hw,
        frag,
        total_h,
        total_w,
        HEAD_H,
        nmlines,
    )
    open(sys.argv[2], "w", encoding="utf-8").write(svg)
    sys.stderr.write(
        "participants=%d events=%d frags=%d size=%.0fx%.0f -> %s\n"
        % (len(order), len(events), len(frag), total_w, total_h, sys.argv[2])
    )


if __name__ == "__main__":
    main()
