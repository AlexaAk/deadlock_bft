"""Adapted diagram generator. See README.md and PROVENANCE.json."""

import heapq
import math
import re
import sys
from collections import defaultdict, deque

FS_NAME, FS_STE, FS_MEM = 13, 10.5, 11.5
PADX, LINE_H, HEAD_H = 11, 16, 34
HGAP = 34  # зазор реальных боксов в ранге
DGAP = 18  # зазор dummy (столбцы для длинных связей)
CH_GAP = 60  # высота канала между рангами (место для роутинга)
MARGIN = 24
SIDE = 44  # боковой запас для обходных путей
STUB = 12  # вынос порта за бортик
MIN_W = 96
DASH = "5,4"
ECOL = "#4a4a4a"
BORD = "#2b2b2b"


def tw(s, fs, bold=False):
    return len(s) * fs * (0.63 if bold else 0.58)


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# --------------------------------------------------------------- parse
def read_source(path):
    txt = open(path, encoding="utf-8").read()
    if path.lower().endswith(".mmd"):
        return txt
    for m in re.finditer(r"```mermaid\s*(.*?)```", txt, re.S):
        if "classDiagram" in m.group(1):
            return m.group(1)
    raise SystemExit("Не найден mermaid-блок classDiagram")


ARROWS = [
    ("..>", "dep"),
    ("-->", "assoc"),
    ("--|>", "inherit"),
    ("*--", "compos"),
    ("o--", "aggreg"),
    ("--", "assoc"),
]


def parse(src):
    classes = {}
    order = []
    edges = []
    cur = None

    def ensure(n):
        if n not in classes:
            classes[n] = {"stereo": None, "ops": [], "attrs": []}
            order.append(n)
        return classes[n]

    def add(cls, line):
        st = re.search(r"<<\s*(\w+)\s*>>", line)
        if st:
            cls["stereo"] = st.group(1)
            return
        if "(" in line:
            cls["ops"].append(line.strip())
        elif line.strip():
            cls["attrs"].append(line.strip())

    for raw in src.splitlines():
        line = raw.strip()
        if not line or line.startswith("%%") or line.startswith("classDiagram"):
            continue
        m = re.match(r"class\s+([A-Za-z_]\w*)\s*\{(.*)$", line)
        if m:
            name, rest = m.group(1), m.group(2)
            cls = ensure(name)
            if "}" in rest:
                add(cls, rest.replace("}", ""))
                cur = None
            else:
                cur = name
                if rest.strip():
                    add(cls, rest)
            continue
        m = re.match(r"class\s+([A-Za-z_]\w*)\s*$", line)
        if m:
            ensure(m.group(1))
            cur = None
            continue
        if cur is not None:
            if line == "}":
                cur = None
            else:
                add(classes[cur], line)
            continue
        for tok, kind in ARROWS:
            mm = re.match(
                r"([A-Za-z_]\w*)\s*" + re.escape(tok) + r"\s*([A-Za-z_]\w*)", line
            )
            if mm:
                ensure(mm.group(1))
                ensure(mm.group(2))
                edges.append((mm.group(1), mm.group(2), kind))
                break
    return classes, order, edges


def measure(name, cls, overview=False):
    ws = [tw(name, FS_NAME, True)]
    if cls["stereo"]:
        ws.append(tw("«%s»" % cls["stereo"], FS_STE))
    if not overview:
        for m in cls["ops"] + cls["attrs"]:
            ws.append(tw(m, FS_MEM))
    w = max(max(ws) + 2 * PADX, MIN_W)
    if overview:
        return w, HEAD_H
    h = (
        HEAD_H
        + (LINE_H * len(cls["attrs"]) + 8 if cls["attrs"] else 0)
        + (LINE_H * len(cls["ops"]) + 8 if cls["ops"] else 0)
    )
    return w, h


# --------------------------------------------------------------- ранги (longest path)
def rank_nodes(classes, edges):
    nodes = list(classes)
    succ = defaultdict(list)
    indeg = defaultdict(int)
    ded = set()
    for u, v, k in edges:
        if u != v and (u, v) not in ded:
            ded.add((u, v))
            succ[u].append(v)
            indeg[v] += 1
    rank = {n: 0 for n in nodes}
    q = deque([n for n in nodes if indeg[n] == 0])
    tmp = dict(indeg)
    seen = set(q)
    while q:
        u = q.popleft()
        for v in succ[u]:
            if rank[v] < rank[u] + 1:
                rank[v] = rank[u] + 1
            tmp[v] -= 1
            if tmp[v] <= 0 and v not in seen:
                seen.add(v)
                q.append(v)
    # узлы без предков, но являющиеся сущностями/листами тоже на 0 — это ок
    return rank


# --------------------------------------------------------------- слои + dummy
def build_layers(classes, edges, rank):
    nr = max(rank.values()) + 1
    layers = [[] for _ in range(nr)]
    for n in classes:
        layers[rank[n]].append(n)
    segs = []  # (a, b) между соседними рангами
    routes = []  # [chain] per edge
    dummy = set()
    ded = []
    seen = set()
    for u, v, k in edges:
        if u == v or (u, v) in seen:
            continue
        seen.add((u, v))
        ded.append((u, v))
    for ei, (u, v) in enumerate(ded):
        r0, r1 = rank[u], rank[v]
        chain = [u]
        prev = u
        for r in range(r0 + 1, r1):
            d = "d%d_%d" % (ei, r)
            dummy.add(d)
            layers[r].append(d)
            chain.append(d)
            segs.append((prev, d))
            prev = d
        segs.append((prev, v))
        chain.append(v)
        routes.append(chain)
    return layers, segs, routes, dummy


# --------------------------------------------------------------- порядок (min пересечений)
def order_layers(layers, segs, passes=24):
    layer_of = {n: L for L, lst in enumerate(layers) for n in lst}
    down = defaultdict(list)
    up = defaultdict(list)
    for a, b in segs:
        down[a].append(b)
        up[b].append(a)

    def med(xs):
        m = len(xs)
        return xs[m // 2] if m % 2 else (xs[m // 2 - 1] + xs[m // 2]) / 2.0

    def sweep(L, ref):
        rp = {n: i for i, n in enumerate(layers[L + ref])}
        nb = down if ref == 1 else up
        keys = [
            (
                med(sorted(rp[x] for x in nb[n] if x in rp))
                if any(x in rp for x in nb[n])
                else float(i),
                i,
                n,
            )
            for i, n in enumerate(layers[L])
        ]
        keys.sort()
        layers[L] = [n for _, _, n in keys]

    def cross():
        pos = [{n: i for i, n in enumerate(layers[L])} for L in range(len(layers))]
        tot = 0
        for L in range(len(layers) - 1):
            seq = []
            for n in layers[L]:
                for x in down[n]:
                    if x in pos[L + 1]:
                        seq.append(pos[L + 1][x])
            for i in range(len(seq)):
                for j in range(i + 1, len(seq)):
                    if seq[i] > seq[j]:
                        tot += 1
        return tot

    best = [list(l) for l in layers]
    bc = cross()
    for p in range(passes):
        if p % 2 == 0:
            for L in range(1, len(layers)):
                sweep(L, -1)
        else:
            for L in range(len(layers) - 2, -1, -1):
                sweep(L, +1)
        c = cross()
        if c < bc:
            bc = c
            best = [list(l) for l in layers]
    for L in range(len(layers)):
        layers[L] = best[L]
    # локальный поиск: перестановки соседей
    imp = True
    guard = 0
    while imp and guard < 30:
        imp = False
        guard += 1
        for L in range(len(layers)):
            i = 0
            while i < len(layers[L]) - 1:
                layers[L][i], layers[L][i + 1] = layers[L][i + 1], layers[L][i]
                c = cross()
                if c < bc:
                    bc = c
                    imp = True
                else:
                    layers[L][i], layers[L][i + 1] = layers[L][i + 1], layers[L][i]
                i += 1
    return bc


# --------------------------------------------------------------- X-координаты
def assign_x(layers, segs, W, dummy, iters=40):
    nw = {n: (0.0 if n in dummy else W[n]) for L in layers for n in L}

    def mg(a, b):
        return nw[a] / 2 + nw[b] / 2 + (DGAP if (a in dummy and b in dummy) else HGAP)

    # плотная упаковка каждого ранга → ширина ранга
    cx = {}
    span = []
    for lst in layers:
        x = 0.0
        prev = None
        for n in lst:
            if prev is not None:
                x += mg(prev, n)
            cx[n] = x
            prev = n
        span.append(x if lst else 0.0)
    gw = max(span) if span else 0.0
    for L, lst in enumerate(layers):  # центрируем ранг
        d = (gw - span[L]) / 2.0
        for n in lst:
            cx[n] += d
    down = defaultdict(list)
    up = defaultdict(list)
    for a, b in segs:
        down[a].append(b)
        up[b].append(a)

    def median(xs):
        m = len(xs)
        return xs[m // 2] if m % 2 else (xs[m // 2 - 1] + xs[m // 2]) / 2.0

    # выравнивание под соседей в пределах [0, gw] (ширина не растёт)
    for it in range(iters):
        for lst in layers:
            if not lst:
                continue
            for n in lst:
                xs = sorted(cx[x] for x in (up[n] + down[n]))
                if xs:
                    cx[n] = median(xs)
            cx[lst[0]] = max(cx[lst[0]], nw[lst[0]] / 2)
            for i in range(1, len(lst)):
                d = mg(lst[i - 1], lst[i])
                if cx[lst[i]] - cx[lst[i - 1]] < d:
                    cx[lst[i]] = cx[lst[i - 1]] + d
            cx[lst[-1]] = min(cx[lst[-1]], gw - nw[lst[-1]] / 2)
            for i in range(len(lst) - 2, -1, -1):
                d = mg(lst[i], lst[i + 1])
                if cx[lst[i + 1]] - cx[lst[i]] < d:
                    cx[lst[i]] = cx[lst[i + 1]] - d
    # финальное выравнивание детей под родителей (top-down, в пределах ширины) → прямые вертикали, где есть слак
    for _ in range(10):
        for L in range(1, len(layers)):
            lst = layers[L]
            if not lst:
                continue
            for n in lst:
                ps = sorted(cx[x] for x in up[n])
                if ps:
                    cx[n] = median(ps)
            cx[lst[0]] = max(cx[lst[0]], nw[lst[0]] / 2)
            for i in range(1, len(lst)):
                d = mg(lst[i - 1], lst[i])
                if cx[lst[i]] - cx[lst[i - 1]] < d:
                    cx[lst[i]] = cx[lst[i - 1]] + d
            cx[lst[-1]] = min(cx[lst[-1]], gw - nw[lst[-1]] / 2)
            for i in range(len(lst) - 2, -1, -1):
                d = mg(lst[i], lst[i + 1])
                if cx[lst[i + 1]] - cx[lst[i]] < d:
                    cx[lst[i]] = cx[lst[i + 1]] - d
    return cx, nw


# --------------------------------------------------------------- A*-роутер в обход боксов
class Router:
    def __init__(self, boxes, W, H, G=5, pad=6):
        self.G = G
        self.nx = int(W / G) + 2
        self.ny = int(H / G) + 2
        self.block = [[False] * self.nx for _ in range(self.ny)]
        self.rh = [[False] * self.nx for _ in range(self.ny)]
        self.rv = [[False] * self.nx for _ in range(self.ny)]
        for bx, by, bw, bh in boxes:
            x0 = int((bx - pad) / G)
            x1 = int((bx + bw + pad) / G)
            y0 = int((by - pad) / G)
            y1 = int((by + bh + pad) / G)
            for gy in range(max(0, y0), min(self.ny, y1 + 1)):
                for gx in range(max(0, x0), min(self.nx, x1 + 1)):
                    self.block[gy][gx] = True

    def cell(self, x, y):
        return (
            min(self.nx - 1, max(0, int(x / self.G))),
            min(self.ny - 1, max(0, int(y / self.G))),
        )

    def wc(self, gx, gy):
        return (gx * self.G + self.G / 2, gy * self.G + self.G / 2)

    def reserve_seg(self, x0, y0, x1, y1):
        a = self.cell(x0, y0)
        b = self.cell(x1, y1)
        if a[1] == b[1]:
            for xx in range(min(a[0], b[0]), max(a[0], b[0]) + 1):
                self.rh[a[1]][xx] = True
        elif a[0] == b[0]:
            for yy in range(min(a[1], b[1]), max(a[1], b[1]) + 1):
                self.rv[yy][a[0]] = True

    def v_free(
        self, x, y1, y2
    ):  # свободен ли вертикальный столбец (нет чужих верт. линий)
        gx = self.cell(x, y1)[0]
        a = self.cell(x, min(y1, y2))[1]
        b = self.cell(x, max(y1, y2))[1]
        for gy in range(a, b + 1):
            if self.rv[gy][gx]:
                return False
        return True

    def route(self, sx, sy, gx_, gy_, respect=True):
        s = self.cell(sx, sy)
        g = self.cell(gx_, gy_)
        if s == g:
            return [(sx, sy), (gx_, gy_)]
        openh = [(0, s[0], s[1], 0)]
        came = {}
        gsc = {(s[0], s[1], 0): 0}
        DIRS = [(1, 0, 1), (-1, 0, 2), (0, 1, 3), (0, -1, 4)]

        def h(cx, cy):
            return (abs(cx - g[0]) + abs(cy - g[1])) * self.G

        goal = None
        seen = 0
        while openh and seen < 200000:
            seen += 1
            f, cx, cy, cd = heapq.heappop(openh)
            if (cx, cy) == g:
                goal = (cx, cy, cd)
                break
            cur = gsc.get((cx, cy, cd), 1e18)
            for dx, dy, nd in DIRS:
                nx_, ny_ = cx + dx, cy + dy
                if not (0 <= nx_ < self.nx and 0 <= ny_ < self.ny):
                    continue
                if self.block[ny_][nx_] and (nx_, ny_) != g:
                    continue
                if respect and (nx_, ny_) != g and (nx_, ny_) != s:
                    if dx != 0 and self.rh[ny_][nx_]:
                        continue
                    if dy != 0 and self.rv[ny_][nx_]:
                        continue
                cost = (
                    cur + self.G + (14 if (cd and nd != cd) else 0)
                )  # штраф за поворот → прямее
                st = (nx_, ny_, nd)
                if cost < gsc.get(st, 1e18):
                    gsc[st] = cost
                    came[st] = (cx, cy, cd)
                    heapq.heappush(openh, (cost + h(nx_, ny_), nx_, ny_, nd))
        if goal is None:
            return None
        cells = []
        st = goal
        while st in came:
            cells.append((st[0], st[1]))
            st = came[st]
        cells.append((s[0], s[1]))
        cells.reverse()
        for i in range(len(cells) - 1):
            (ax, ay), (bx, by) = cells[i], cells[i + 1]
            if ay == by:
                for xx in range(min(ax, bx), max(ax, bx) + 1):
                    self.rh[ay][xx] = True
            else:
                for yy in range(min(ay, by), max(ay, by) + 1):
                    self.rv[yy][ax] = True
        pts = [(sx, sy)] + [self.wc(c[0], c[1]) for c in cells] + [(gx_, gy_)]
        out = [pts[0]]
        for i in range(1, len(pts) - 1):
            ax, ay = out[-1]
            bx, by = pts[i]
            cx2, cy2 = pts[i + 1]
            if abs((bx - ax) * (cy2 - ay) - (by - ay) * (cx2 - ax)) < 1.0:
                continue
            out.append(pts[i])
        out.append(pts[-1])
        return out


# --------------------------------------------------------------- render
def render(
    classes,
    order,
    edges,
    W,
    H,
    layers,
    segs,
    routes,
    dummy,
    cx,
    nw,
    title=None,
    overview=False,
):
    TRACK = 9
    TRACK_GAP = 7
    EDGEPAD = 9
    PORT_GAP = 20
    CHPAD = 11
    CH_MINH = 26
    nr = len(layers)
    TITLE_H = 30 if title else 0
    rank_of = {n: L for L, lst in enumerate(layers) for n in lst}
    minx = min((cx[n] - nw[n] / 2 for L in layers for n in L), default=0)
    off = MARGIN - minx

    def NX(n):
        return cx[n] + off

    def rng(n):
        return NX(n) - W[n] / 2 + EDGEPAD, NX(n) + W[n] / 2 - EDGEPAD

    # --- порты строго упорядочены по X соседнего узла (вход по источнику, выход по цели) ---
    def assign_ordered(entries, n):
        L, Rr = rng(n)
        m = len(entries)
        entries = sorted(entries, key=lambda e: e[1])
        if m == 1:
            return {entries[0][0]: min(max(entries[0][1], L), Rr)}
        gap = min(PORT_GAP, (Rr - L) / (m - 1))
        xs = [min(max(d, L), Rr) for _, d in entries]
        for i in range(1, m):
            if xs[i] < xs[i - 1] + gap:
                xs[i] = xs[i - 1] + gap
        if xs[-1] > Rr:
            xs[-1] = Rr
            for i in range(m - 2, -1, -1):
                if xs[i] > xs[i + 1] - gap:
                    xs[i] = xs[i + 1] - gap
        return {entries[j][0]: xs[j] for j in range(m)}

    og = defaultdict(list)
    ig = defaultdict(list)
    for ei, chain in enumerate(routes):
        og[chain[0]].append((ei, NX(chain[1])))
        ig[chain[-1]].append((ei, NX(chain[-2])))
    fanx_o = {}
    fanx_i = {}
    for n, e in og.items():
        fanx_o.update(assign_ordered(e, n))
    for n, e in ig.items():
        fanx_i.update(assign_ordered(e, n))

    # --- окна портов (между соседями) для прямых ---
    def windows(groups, fanx):
        win = {}
        for n, e in groups.items():
            L, Rr = rng(n)
            lst = sorted((ei for ei, _ in e), key=lambda ei: fanx[ei])
            for idx, ei in enumerate(lst):
                lo = fanx[lst[idx - 1]] + 6 if idx > 0 else L
                hi = fanx[lst[idx + 1]] - 6 if idx < len(lst) - 1 else Rr
                win[ei] = (lo, hi)
        return win

    win_o = windows(og, fanx_o)
    win_i = windows(ig, fanx_i)
    # прямая для соседних (len==2): общий столбец в окне обоих концов ∩ перекрытие боксов
    for ei, chain in enumerate(routes):
        if len(chain) != 2:
            continue
        u, v = chain
        uL, uR = rng(u)
        vL, vR = rng(v)
        lo_o, hi_o = win_o[ei]
        lo_i, hi_i = win_i[ei]
        Lc = max(uL, vL, lo_o, lo_i)
        Hc = min(uR, vR, hi_o, hi_i)
        if Lc <= Hc:
            c = min(max((fanx_o[ei] + fanx_i[ei]) / 2, Lc), Hc)
            fanx_o[ei] = c
            fanx_i[ei] = c

    # --- сегменты по каналам ---
    seg_by_chan = defaultdict(list)
    edge_segs = {}
    for ei, chain in enumerate(routes):
        lst = []
        for j in range(len(chain) - 1):
            a = chain[j]
            b = chain[j + 1]
            xa = fanx_o[ei] if j == 0 else NX(a)
            xb = fanx_i[ei] if j == len(chain) - 2 else NX(b)
            s = {"ei": ei, "ch": rank_of[a], "xa": xa, "xb": xb, "track": None}
            lst.append(s)
            seg_by_chan[rank_of[a]].append(s)
        edge_segs[ei] = lst

    # --- дорожки в канале: порядок треков минимизирует РЕАЛЬНОЕ число пересечений.
    # Каждый джог — свой трек; порядок подбираем локальным поиском (обмен соседних треков),
    # считая фактические пересечения сегментов (H×V). Это и есть «поменять по высоте местами».
    chn = {}
    for ch, ss in seg_by_chan.items():
        jogs = [s for s in ss if abs(s["xa"] - s["xb"]) >= 3]
        n = len(jogs)
        chn[ch] = n
        if n <= 1:
            for t, s in enumerate(jogs):
                s["track"] = t
            continue

        def hv(H, V):  # пересечение горизонтали и вертикали (строго внутри)
            x1, x2, yh = H
            xv, y1, y2 = V
            return 1 if (x1 < xv < x2 and y1 < yh < y2) else 0

        def segs_of(s, t):
            xa = s["xa"]
            xb = s["xb"]
            yl = t + 1
            return ((min(xa, xb), max(xa, xb), yl), (xa, 0, yl), (xb, yl, n + 1))

        def pair(a, ta, b, tb):
            Ha, EVa, TVa = segs_of(a, ta)
            Hb, EVb, TVb = segs_of(b, tb)
            return hv(Ha, EVb) + hv(Ha, TVb) + hv(Hb, EVa) + hv(Hb, TVa)

        def total(order):
            return sum(
                pair(order[i], i, order[j], j)
                for i in range(len(order))
                for j in range(i + 1, len(order))
            )

        torder = sorted(jogs, key=lambda s: -s["xb"])
        best = total(torder)
        improved = True
        guard = 0
        while improved and guard < 400:
            improved = False
            guard += 1
            for i in range(len(torder) - 1):
                torder[i], torder[i + 1] = torder[i + 1], torder[i]
                t = total(torder)
                if t < best:
                    best = t
                    improved = True
                else:
                    torder[i], torder[i + 1] = torder[i + 1], torder[i]
        for t, s in enumerate(torder):
            s["track"] = t

    # --- Y: высоты рядов и каналов ---
    rank_h = [
        max((H[n] for n in layers[L] if n not in dummy), default=0) for L in range(nr)
    ]
    rtop = [0.0] * nr
    rbot = [0.0] * nr
    y = MARGIN + TITLE_H
    for L in range(nr):
        rtop[L] = y
        rbot[L] = y + rank_h[L]
        y = rbot[L]
        if L < nr - 1:
            y += max(CH_MINH, 2 * CHPAD + chn.get(L, 0) * TRACK)
    total_h = rbot[-1] + MARGIN
    total_w = max((NX(n) + nw[n] / 2 for L in layers for n in L), default=0) + MARGIN

    def trackY(ch, t):
        return rbot[ch] + CHPAD + t * TRACK

    def box(n):
        w = W[n]
        return NX(n) - w / 2, rtop[rank_of[n]], w, H[n]

    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %.1f %.1f" font-family="Segoe UI, Arial, sans-serif">'
        % (total_w, total_h)
    ]
    out.append(
        '<rect x="0" y="0" width="%.1f" height="%.1f" fill="#ffffff"/>'
        % (total_w, total_h)
    )
    if title:
        out.append(
            '<text x="%.1f" y="22" font-size="16" font-weight="700" fill="#10264d">%s</text>'
            % (MARGIN, esc(title))
        )

    def arrow(pfrom, pto):
        x1, y1 = pfrom
        x2, y2 = pto
        ang = math.atan2(y2 - y1, x2 - x1)
        L = 8
        sp = math.radians(20)
        return (
            '<path d="M%.1f %.1f L%.1f %.1f M%.1f %.1f L%.1f %.1f" fill="none" stroke="%s" stroke-width="1.4"/>'
            % (
                x2 - L * math.cos(ang - sp),
                y2 - L * math.sin(ang - sp),
                x2,
                y2,
                x2 - L * math.cos(ang + sp),
                y2 - L * math.sin(ang + sp),
                x2,
                y2,
                ECOL,
            )
        )

    straight = 0
    for ei, chain in enumerate(routes):
        u = chain[0]
        v = chain[-1]
        ub = box(u)
        vb = box(v)
        pts = [(fanx_o[ei], ub[1] + ub[3])]
        for s in edge_segs[ei]:
            if s["track"] is not None:
                yt = trackY(s["ch"], s["track"])
                pts.append((s["xa"], yt))
                pts.append((s["xb"], yt))
        pts.append((fanx_i[ei], vb[1]))
        clean = [pts[0]]
        for k in range(1, len(pts) - 1):
            ax, ay = clean[-1]
            bx, by = pts[k]
            c2x, c2y = pts[k + 1]
            if abs((bx - ax) * (c2y - ay) - (by - ay) * (c2x - ax)) < 0.5:
                continue
            clean.append(pts[k])
        clean.append(pts[-1])
        if len(clean) == 2:
            straight += 1
        d = "M%.1f %.1f " % clean[0] + " ".join("L%.1f %.1f" % q for q in clean[1:])
        out.append(
            '<path d="%s" fill="none" stroke="%s" stroke-width="1.2" stroke-dasharray="%s"/>'
            % (d, ECOL, DASH)
        )
        out.append(arrow(clean[-2], clean[-1]))

    for n in order:
        cls = classes[n]
        x, yb, w, h = box(n)
        out.append(
            '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="2.5" ry="2.5" fill="#ffffff" stroke="%s" stroke-width="1.3"/>'
            % (x, yb, w, h, BORD)
        )
        cxn = x + w / 2
        ty = yb + 13
        if cls["stereo"]:
            out.append(
                '<text x="%.1f" y="%.1f" font-size="%.1f" font-style="italic" text-anchor="middle" fill="#333">%s</text>'
                % (cxn, ty, FS_STE, esc("«%s»" % cls["stereo"]))
            )
            ty += 15
        else:
            ty += 6
        out.append(
            '<text x="%.1f" y="%.1f" font-size="%.1f" font-weight="700" text-anchor="middle" fill="#111">%s</text>'
            % (cxn, ty, FS_NAME, esc(n))
        )
        yy = yb + HEAD_H
        for comp in () if overview else ("attrs", "ops"):
            if cls[comp]:
                out.append(
                    '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="1"/>'
                    % (x, yy, x + w, yy, BORD)
                )
                yy += 4
                for mem in cls[comp]:
                    yy += LINE_H
                    out.append(
                        '<text x="%.1f" y="%.1f" font-size="%.1f" fill="#222">%s</text>'
                        % (x + PADX, yy - 4, FS_MEM, esc(mem))
                    )
                yy += 4
    out.append("</svg>")
    stats = "ранги=%d dummy=%d прямых=%d треки=%s" % (
        nr,
        len(dummy),
        straight,
        [chn.get(c, 0) for c in range(nr - 1)],
    )
    return "\n".join(out), total_w, total_h, stats


# --------------------------------------------------------------- main
def main():
    args = sys.argv[1:]
    flags = [a for a in args if a.startswith("--")]
    pos = [a for a in args if not a.startswith("--")]
    if not pos:
        raise SystemExit(
            "Использование: py gen_class.py <out.svg> [src.md|src.mmd] [--only=A,B,..] [--title=..] [--overview]"
        )
    out_path = pos[0]
    default_src = None
    src_path = pos[1] if len(pos) > 1 else default_src
    only = None
    title = None
    overview = False
    for f in flags:
        if f.startswith("--only="):
            only = set(x.strip() for x in f[len("--only=") :].split(",") if x.strip())
        elif f.startswith("--title="):
            title = f[len("--title=") :]
        elif f.startswith("--src="):
            src_path = f[len("--src=") :]
        elif f == "--overview":
            overview = True
    if src_path is None:
        raise SystemExit("Provide SOURCE.mmd or --src=SOURCE.md")
    classes, order, edges = parse(read_source(src_path))
    if only:
        classes = {n: c for n, c in classes.items() if n in only}
        order = [n for n in order if n in only]
        edges = [(u, v, k) for u, v, k in edges if u in only and v in only]
    W = {}
    H = {}
    for n in classes:
        W[n], H[n] = measure(n, classes[n], overview)
    rank = rank_nodes(classes, edges)
    layers, segs, routes, dummy = build_layers(classes, edges, rank)
    crossings = order_layers(layers, segs)
    cx, nw = assign_x(layers, segs, W, dummy)
    svg, tw_, th_, stats = render(
        classes,
        order,
        edges,
        W,
        H,
        layers,
        segs,
        routes,
        dummy,
        cx,
        nw,
        title,
        overview,
    )
    open(out_path, "w", encoding="utf-8").write(svg)
    nb = sum(1 for n in classes if classes[n]["stereo"] == "Boundary")
    ne = sum(1 for n in classes if classes[n]["stereo"] == "Entity")
    nc = len(classes) - nb - ne
    sys.stderr.write(
        "classes=%d (B=%d C=%d E=%d) edges=%d crossings=%d %s size=%.0fx%.0f -> %s\n"
        % (len(classes), nb, nc, ne, len(edges), crossings, stats, tw_, th_, out_path)
    )


if __name__ == "__main__":
    main()
