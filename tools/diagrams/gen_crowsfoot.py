"""Adapted diagram generator. See README.md and PROVENANCE.json."""

import heapq
import math
import os
import random
import statistics
import sys
from collections import defaultdict


def C(*cols):
    out = []
    for c in cols:
        p = c.split()
        out.append((p[0], p[1], p[2] if len(p) > 2 else ""))
    return out


ENT = {}
RELS = []
CH = 6.7
RH = 21
HH = 27
PAD = 9


def tw(s, k=CH):
    return len(s) * k


def cidx(t, col):
    return [c[1] for c in ENT[t]].index(col)


def table_size(name, cols):
    tW = max([tw(c[0]) for c in cols] + [10])
    nW = max([tw(c[1]) for c in cols] + [tw(name, 7.2)])
    w = PAD + tW + 12 + nW + 12 + 22 + PAD
    w = max(w, tw(name, 7.4) + 30)
    return w, HH + RH * len(cols)


TITLE = "ER diagram"
SIZE = {n: table_size(n, c) for n, c in ENT.items()}


def layout():
    names = list(ENT.keys())
    rnd = random.Random(int(os.environ.get("CF_SEED", "42")))
    pos = {n: [rnd.uniform(-1, 1), rnd.uniform(-1, 1)] for n in names}
    k = 1.1
    grav = 0.045
    for it in range(600):
        disp = {n: [0.0, 0.0] for n in names}
        for i, a in enumerate(names):
            for b in names[i + 1 :]:
                dx = pos[a][0] - pos[b][0]
                dy = pos[a][1] - pos[b][1]
                d = math.hypot(dx, dy) + 1e-4
                f = k * k / d
                disp[a][0] += dx / d * f
                disp[a][1] += dy / d * f
                disp[b][0] -= dx / d * f
                disp[b][1] -= dy / d * f
        for a, b, _, _ in RELS:
            dx = pos[a][0] - pos[b][0]
            dy = pos[a][1] - pos[b][1]
            d = math.hypot(dx, dy) + 1e-4
            f = d * d / k
            disp[a][0] -= dx / d * f
            disp[a][1] -= dy / d * f
            disp[b][0] += dx / d * f
            disp[b][1] += dy / d * f
        for n in names:
            disp[n][0] -= pos[n][0] * grav
            disp[n][1] -= pos[n][1] * grav
        t = 0.10 * (1 - it / 600) + 0.004
        for n in names:
            dx, dy = disp[n]
            dl = math.hypot(dx, dy) + 1e-4
            pos[n][0] += dx / dl * min(dl, t)
            pos[n][1] += dy / dl * min(dl, t)
    nn = [
        min(
            math.hypot(pos[a][0] - pos[b][0], pos[a][1] - pos[b][1])
            for b in names
            if b != a
        )
        for a in names
    ]
    SC = 340.0 / max(statistics.median(nn), 0.05)
    P = {n: [pos[n][0] * SC, pos[n][1] * SC] for n in names}
    MX, MY = 70, 60  # минимальные зазоры между таблицами (дорожки для линий)
    lblreq = {}  # между связанными соседями по горизонтали — зазор не меньше ширины подписи
    for pa, pb, pfk, plab in RELS:
        kk = frozenset((pa, pb))
        lblreq[kk] = max(lblreq.get(kk, MX), tw(plab, 6.6) + 10 + 20)

    def separate(iters):
        for _ in range(iters):
            moved = False
            for i, a in enumerate(names):
                for b in names[i + 1 :]:
                    aw, ah = SIZE[a]
                    bw, bh = SIZE[b]
                    dx = P[b][0] - P[a][0]
                    dy = P[b][1] - P[a][1]
                    mx = lblreq.get(frozenset((a, b)), MX)
                    ox = (aw + bw) / 2 + mx - abs(dx)
                    oy = (ah + bh) / 2 + MY - abs(dy)
                    if ox > 0 and oy > 0:
                        moved = True
                        if ox < oy:
                            s = ox / 2 * (1 if dx >= 0 else -1)
                            P[a][0] -= s
                            P[b][0] += s
                        else:
                            s = oy / 2 * (1 if dy >= 0 else -1)
                            P[a][1] -= s
                            P[b][1] += s
            if not moved:
                break

    separate(500)
    # компакция БОКОВЫХ: ядро (ближняя половина к центроиду) не трогаем, тянем только дальние
    for _ in range(190):
        cx = sum(P[n][0] for n in names) / len(names)
        cy = sum(P[n][1] for n in names) / len(names)
        ds = sorted(math.hypot(P[n][0] - cx, P[n][1] - cy) for n in names)
        R0 = ds[
            int(len(ds) * 0.60)
        ]  # радиус ядра — его сохраняем (чуть больше → мягче стяжка)
        for n in names:
            dx = cx - P[n][0]
            dy = cy - P[n][1]
            d = math.hypot(dx, dy) + 1e-9
            over = d - R0
            if over > 0:
                f = over * 0.05
                P[n][0] += dx / d * f
                P[n][1] += dy / d * f
        separate(22)
    # закрываем неоправданные вертикальные провалы СНИЗУ (длинные стрелки к нижним таблицам);
    # полосы выше центра (верх/бока) не трогаем
    for _ in range(8):
        cyc = sum(P[n][1] for n in names) / len(names)
        iv = sorted([P[n][1] - SIZE[n][1] / 2, P[n][1] + SIZE[n][1] / 2] for n in names)
        merged = []
        for a, b in iv:
            if merged and a <= merged[-1][1] + 0.5:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        yline = None
        amount = 0
        for i in range(len(merged) - 1):
            lo = merged[i][1]
            hi = merged[i + 1][0]
            if lo > cyc and (hi - lo) > MY + 8:  # пустая полоса ниже центра
                yline = hi
                amount = (hi - lo) - MY
                break
        if yline is None:
            break
        for n in names:
            if P[n][1] - SIZE[n][1] / 2 >= yline - 1:
                P[n][1] -= amount
        separate(60)
    separate(500)
    return P


class Router:
    def __init__(self, boxes, minx, miny, W, H, G=10, pad=11):
        self.G = G
        self.minx = minx
        self.miny = miny
        self.nx = int(W / G) + 2
        self.ny = int(H / G) + 2
        self.block = [[False] * self.nx for _ in range(self.ny)]
        self.rh = [[False] * self.nx for _ in range(self.ny)]
        self.rv = [[False] * self.nx for _ in range(self.ny)]
        for bx, by, bw, bh in boxes:
            x0 = int((bx - pad - minx) / G)
            x1 = int((bx + bw + pad - minx) / G)
            y0 = int((by - pad - miny) / G)
            y1 = int((by + bh + pad - miny) / G)
            for gy in range(max(0, y0), min(self.ny, y1 + 1)):
                for gx in range(max(0, x0), min(self.nx, x1 + 1)):
                    self.block[gy][gx] = True

    def cell(self, x, y):
        return (
            min(self.nx - 1, max(0, int((x - self.minx) / self.G))),
            min(self.ny - 1, max(0, int((y - self.miny) / self.G))),
        )

    def reserve_seg(self, x0, y0, x1, y1):
        a = self.cell(x0, y0)
        b = self.cell(x1, y1)
        if a[1] == b[1]:
            for xx in range(min(a[0], b[0]), max(a[0], b[0]) + 1):
                self.rh[a[1]][xx] = True
        elif a[0] == b[0]:
            for yy in range(min(a[1], b[1]), max(a[1], b[1]) + 1):
                self.rv[yy][a[0]] = True

    def reserve_box(
        self, x0, y0, x1, y1
    ):  # зона наконечника: закрыта для чужих линий в обеих ориентациях
        a = self.cell(min(x0, x1), min(y0, y1))
        b = self.cell(max(x0, x1), max(y0, y1))
        for gy in range(a[1], b[1] + 1):
            for gx in range(a[0], b[0] + 1):
                self.rh[gy][gx] = True
                self.rv[gy][gx] = True

    def wc(self, gx, gy):
        return (
            self.minx + gx * self.G + self.G / 2,
            self.miny + gy * self.G + self.G / 2,
        )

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

        goalstate = None
        seen = 0
        while openh and seen < 200000:
            seen += 1
            f, cx, cy, cd = heapq.heappop(openh)
            if (cx, cy) == g:
                goalstate = (cx, cy, cd)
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
                cost = cur + self.G + (9 if (cd and nd != cd) else 0)
                st = (nx_, ny_, nd)
                if cost < gsc.get(st, 1e18):
                    gsc[st] = cost
                    came[st] = (cx, cy, cd)
                    heapq.heappush(openh, (cost + h(nx_, ny_), nx_, ny_, nd))
        if goalstate is None:
            return None
        cells = []
        st = goalstate
        while st in came:
            cells.append((st[0], st[1]))
            st = came[st]
        cells.append((s[0], s[1]))
        cells.reverse()
        # резерв клеток (кроме крайних) — запрет коллинеарного повтора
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


def rounded_path(pts, r=8):
    if len(pts) < 3:
        return "M %s %s L %s %s" % (
            round(pts[0][0], 1),
            round(pts[0][1], 1),
            round(pts[-1][0], 1),
            round(pts[-1][1], 1),
        )
    d = "M %s %s" % (round(pts[0][0], 1), round(pts[0][1], 1))
    for i in range(1, len(pts) - 1):
        ax, ay = pts[i - 1]
        bx, by = pts[i]
        cx, cy = pts[i + 1]
        l1 = math.hypot(bx - ax, by - ay)
        l2 = math.hypot(cx - bx, cy - by)
        rr = min(r, l1 / 2, l2 / 2)
        e1 = (bx - (bx - ax) / (l1 + 1e-6) * rr, by - (by - ay) / (l1 + 1e-6) * rr)
        e2 = (bx + (cx - bx) / (l2 + 1e-6) * rr, by + (cy - by) / (l2 + 1e-6) * rr)
        d += " L %s %s Q %s %s %s %s" % (
            round(e1[0], 1),
            round(e1[1], 1),
            round(bx, 1),
            round(by, 1),
            round(e2[0], 1),
            round(e2[1], 1),
        )
    d += " L %s %s" % (round(pts[-1][0], 1), round(pts[-1][1], 1))
    return d


def gen():
    P = layout()

    def box(n):
        w, h = SIZE[n]
        return P[n][0] - w / 2, P[n][1] - h / 2, w, h

    boxes = {n: box(n) for n in ENT}
    box_list = list(boxes.values())

    def rowy(t, col):
        x, y, w, h = boxes[t]
        return y + HH + RH * cidx(t, col) + RH / 2, x, w

    xs = [b[0] for b in box_list] + [b[0] + b[2] for b in box_list]
    ys = [b[1] for b in box_list] + [b[1] + b[3] for b in box_list]
    M = 74
    minx, miny = min(xs) - M, min(ys) - M - 46
    W = (max(xs) - min(xs)) + 2 * M
    H = (max(ys) - min(ys)) + 2 * M + 46

    def X(v):
        return round(v - minx, 1)

    def Y(v):
        return round(v - miny, 1)

    router = Router([(b[0], b[1], b[2], b[3]) for b in box_list], minx, miny, W, H)

    raw = []
    for parent, child, fk, lab in RELS:
        py_c, px_, pw = rowy(parent, "id")
        cy_c, cx_, cw = rowy(child, fk)
        if P[child][0] >= P[parent][0]:
            pE = (px_ + pw, py_c, 1)
            cE = (cx_, cy_c, -1)
        else:
            pE = (px_, py_c, -1)
            cE = (cx_ + cw, cy_c, 1)
        raw.append([parent, child, fk, lab, pE, cE])
    grp = defaultdict(list)
    for idx, e in enumerate(raw):
        grp[(e[0], "id", e[4][2])].append((idx, 0, P[e[1]][1]))
        grp[(e[1], e[2], e[5][2])].append((idx, 1, P[e[0]][1]))
    yoff = {}
    for key, lst in grp.items():
        lst.sort(key=lambda t: t[2])
        m = len(lst)
        # 3+ связей к одному ключу → раздвигаем шире клетки сетки (11px), чтобы каждая стартовала из своей клетки
        step = 11.0 if m >= 3 else min(8.0, (RH - 5) / max(m, 1))
        for j, (idx, end, _) in enumerate(lst):
            yoff[(idx, end)] = (j - (m - 1) / 2) * step

    s = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" font-family="\'Segoe UI\',Arial,sans-serif">'
        % (W, H, W, H)
    ]
    s.append('<rect x="0" y="0" width="%d" height="%d" fill="#ffffff"/>' % (W, H))
    s.append(
        '<text x="26" y="36" font-size="20" font-weight="700" fill="#10264d">Даталогическая модель — %s (crow\'s foot)</text>'
        % TITLE
    )

    def foot(px, py, ux, uy, kind):
        perp = (-uy, ux)
        el = []
        if kind == "one":
            for off in (10, 16):
                bx, by = px + ux * off, py + uy * off
                el.append(
                    '<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="#33415a" stroke-width="1.7"/>'
                    % (
                        X(bx - perp[0] * 7),
                        Y(by - perp[1] * 7),
                        X(bx + perp[0] * 7),
                        Y(by + perp[1] * 7),
                    )
                )
        else:
            apex = (px + ux * 16, py + uy * 16)
            for tp in (perp, (-perp[0], -perp[1]), (0, 0)):
                el.append(
                    '<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="#33415a" stroke-width="1.7"/>'
                    % (X(apex[0]), Y(apex[1]), X(px + tp[0] * 7), Y(py + tp[1] * 7))
                )
            cc = (px + ux * 22, py + uy * 22)
            el.append(
                '<circle cx="%s" cy="%s" r="4.5" fill="#fff" stroke="#33415a" stroke-width="1.7"/>'
                % (X(cc[0]), Y(cc[1]))
            )
        return "".join(el)

    # заранее резервируем зоны наконечников (обе ориентации) — сквозь них чужие линии не проходят;
    # эти же зоны запрещены для подписей (текст не должен наезжать на наконечник)
    feet_rects = []
    for idx, e in enumerate(raw):
        pE, cE = e[4], e[5]
        pP = (pE[0], pE[1] + yoff.get((idx, 0), 0))
        uP = pE[2]
        pC = (cE[0], cE[1] + yoff.get((idx, 1), 0))
        uC = cE[2]
        router.reserve_box(pP[0], pP[1] - 9, pP[0] + uP * 24, pP[1] + 9)
        router.reserve_box(pC[0], pC[1] - 9, pC[0] + uC * 28, pC[1] + 9)
        feet_rects.append(
            (
                min(pP[0], pP[0] + uP * 26),
                pP[1] - 11,
                max(pP[0], pP[0] + uP * 26),
                pP[1] + 11,
            )
        )
        feet_rects.append(
            (
                min(pC[0], pC[0] + uC * 30),
                pC[1] - 11,
                max(pC[0], pC[0] + uC * 30),
                pC[1] + 11,
            )
        )
    # --- фаза 1: маршрутизация всех рёбер (длинные первыми) ---
    order = sorted(
        range(len(raw)),
        key=lambda i: (
            -math.hypot(raw[i][4][0] - raw[i][5][0], raw[i][4][1] - raw[i][5][1])
        ),
    )

    def axsegs(P):
        out = []
        for i in range(len(P) - 1):
            x0, y0 = P[i]
            x1, y1 = P[i + 1]
            if abs(y1 - y0) < 0.5 and abs(x1 - x0) > 0.5:
                out.append(("h", round((y0 + y1) / 2, 1), min(x0, x1), max(x0, x1)))
            elif abs(x1 - x0) < 0.5 and abs(y1 - y0) > 0.5:
                out.append(("v", round((x0 + x1) / 2, 1), min(y0, y1), max(y0, y1)))
        return out

    def sov(a, b):
        if a[0] != b[0] or abs(a[1] - b[1]) > 1.2:
            return 0.0
        return max(0.0, min(a[3], b[3]) - max(a[2], b[2]))

    edges = []
    segref = []  # segref: (segtuple, edge_index)
    for idx in order:
        parent, child, fk, lab, pE, cE = raw[idx]
        pP = (pE[0], pE[1] + yoff.get((idx, 0), 0))
        uP = (pE[2], 0)
        pC = (cE[0], cE[1] + yoff.get((idx, 1), 0))
        uC = (cE[2], 0)
        aP = (pP[0] + uP[0] * 28, pP[1])
        aC = (pC[0] + uC[0] * 34, pC[1])  # якоря за пределами зоны наконечника
        path = router.route(aC[0], aC[1], aP[0], aP[1], True) or router.route(
            aC[0], aC[1], aP[0], aP[1], False
        )
        if not path:
            path = [aC, aP]
        wpts = [pC, aC] + path[1:-1] + [aP, pP]
        router.reserve_seg(pC[0], pC[1], aC[0], aC[1])
        router.reserve_seg(aP[0], aP[1], pP[0], pP[1])
        ei = len(edges)
        edges.append(
            {
                "w": wpts,
                "uP": uP,
                "uC": uC,
                "pP": pP,
                "pC": pC,
                "lab": lab,
                "pp": parent,
                "cc": child,
            }
        )
        for sg in axsegs(wpts):
            segref.append((sg, ei))

    # --- проверка + починка: устраняем коллинеарные наложения перерисовкой конфликтного ребра ---
    def overlap_pairs():
        pr = set()
        for i in range(len(segref)):
            for j in range(i + 1, len(segref)):
                if segref[i][1] == segref[j][1]:
                    continue
                if sov(segref[i][0], segref[j][0]) > 2.0:
                    pr.add(
                        (
                            min(segref[i][1], segref[j][1]),
                            max(segref[i][1], segref[j][1]),
                        )
                    )
        return pr

    RB = [0]  # лимит вызовов A* в починке

    def reroute(ei):
        e = edges[ei]
        pC = e["pC"]
        pP = e["pP"]
        uC = e["uC"]
        uP = e["uP"]
        others = [(sg, oei) for (sg, oei) in segref if oei != ei]
        best = e["w"]
        bestpen = 1e18
        done = False
        base = sum(sov(sg, c) for (sg, oei) in others for c in axsegs(e["w"]))
        for oyP in (0, 11, -11, 20, -20):  # сдвиг лэйна у родителя
            for dP in (28, 46):
                for dC in (34, 52):
                    if RB[0] >= 260:
                        done = True
                        break
                    RB[0] += 1
                    aP = (pP[0] + uP[0] * dP, pP[1] + oyP)
                    aC = (pC[0] + uC[0] * dC, pC[1] + oyP)
                    pth = router.route(aC[0], aC[1], aP[0], aP[1], True)
                    if not pth:
                        continue
                    cand = [pC, aC] + pth[1:-1] + [aP, pP]
                    csg = axsegs(cand)
                    pen = 0.0
                    for sg, oei in others:
                        for c in csg:
                            pen += sov(sg, c)
                            if pen >= bestpen:
                                break
                        if pen >= bestpen:
                            break
                    if pen < bestpen:
                        bestpen = pen
                        best = cand
                    if pen <= 0.0:
                        done = True
                        break
                if done:
                    break
            if done:
                break
        if bestpen < base - 0.5:
            e["w"] = best
            segref[:] = others + [(sg, ei) for sg in axsegs(best)]
        return bestpen <= 0.0

    for _ in range(3):
        pairs = overlap_pairs()
        if not pairs or RB[0] >= 260:
            break
        for a, b in pairs:
            reroute(b)
    ov = 0
    for i in range(len(segref)):
        for j in range(i + 1, len(segref)):
            if segref[i][1] != segref[j][1] and sov(segref[i][0], segref[j][0]) > 2.0:
                ov += 1
                if os.environ.get("DBG"):
                    a = segref[i]
                    b = segref[j]
                    sys.stderr.write(
                        "OV %s@%.0f x[%.0f..%.0f] len=%.0f  e%s(%s>%s) X e%s(%s>%s)\n"
                        % (
                            a[0][0],
                            a[0][1],
                            a[0][2],
                            a[0][3],
                            sov(a[0], b[0]),
                            a[1],
                            edges[a[1]]["pp"],
                            edges[a[1]]["cc"],
                            b[1],
                            edges[b[1]]["pp"],
                            edges[b[1]]["cc"],
                        )
                    )
    sys.stderr.write("overlaps=%d\n" % ov)
    # --- фаза 2: отрисовка линий и наконечников ---
    for e in edges:
        opts = [(X(x), Y(y)) for (x, y) in e["w"]]
        s.append(
            '<path d="%s" fill="none" stroke="#8893a5" stroke-width="1.3"/>'
            % rounded_path(opts)
        )
        s.append(foot(e["pP"][0], e["pP"][1], e["uP"][0], e["uP"][1], "one"))
        s.append(foot(e["pC"][0], e["pC"][1], e["uC"][0], e["uC"][1], "zmany"))
    # --- фаза 3: подписи (прямоугольник подписи не заходит на таблицы и на другие подписи) ---
    tbl = [(b[0], b[1], b[0] + b[2], b[1] + b[3]) for b in box_list]

    def rint(a, b, m=0.0):
        return not (
            a[2] < b[0] - m or a[0] > b[2] + m or a[3] < b[1] - m or a[1] > b[3] + m
        )

    placed = []
    LBAD = [0, 0]
    for e in sorted(edges, key=lambda e: -len(e["lab"])):
        lab = e["lab"]
        W = e["w"]
        lw = tw(lab, 6.6) + 10
        segs = sorted(
            [(W[i], W[i + 1]) for i in range(len(W) - 1)],
            key=lambda s: -math.hypot(s[1][0] - s[0][0], s[1][1] - s[0][1]),
        )
        cand = []
        for a, b in segs:
            dx = b[0] - a[0]
            dy = b[1] - a[1]
            L = math.hypot(dx, dy) + 1e-9
            px, py = -dy / L, dx / L  # перпендикуляр к сегменту
            for t in (0.5, 0.4, 0.6, 0.3, 0.7, 0.2, 0.8):
                mx, my = a[0] + dx * t, a[1] + dy * t
                for off in (
                    0,
                    11,
                    -11,
                    15,
                    -15,
                    22,
                    -22,
                    30,
                    -30,
                    40,
                    -40,
                ):  # подпись может отойти дальше в свободное поле
                    cand.append((mx + px * off, my + py * off))
        chosen = None
        for wx, wy in cand:
            lr = (wx - lw / 2, wy - 8, wx + lw / 2, wy + 8)
            if any(rint(lr, t, 3.0) for t in tbl):
                continue
            if any(rint(lr, f, 1.0) for f in feet_rects):
                continue  # не наезжать на наконечники
            if any(rint(lr, p, 1.0) for p in placed):
                continue
            chosen = (wx, wy)
            break
        if chosen is None:  # запас: минимум пересечений (таблицы/лапки — приоритет)
            bs = 1e18
            for wx, wy in cand:
                lr = (wx - lw / 2, wy - 8, wx + lw / 2, wy + 8)
                pen = (
                    sum(1 for t in tbl if rint(lr, t, 3.0)) * 100
                    + sum(1 for f in feet_rects if rint(lr, f, 1.0)) * 40
                    + sum(1 for p in placed if rint(lr, p, 1.0))
                )
                if pen < bs:
                    bs = pen
                    chosen = (wx, wy)
        wx, wy = chosen
        lrF = (wx - lw / 2, wy - 8, wx + lw / 2, wy + 8)
        placed.append(lrF)
        if any(rint(lrF, t, 1.0) for t in tbl):
            LBAD[0] += 1
            if os.environ.get("DBG"):
                sys.stderr.write("LBL_ON_TABLE %s(%s>%s)\n" % (lab, e["pp"], e["cc"]))
        if any(rint(lrF, f, 0.0) for f in feet_rects):
            LBAD[1] += 1
        s.append(
            '<rect x="%s" y="%s" width="%s" height="15" rx="3" fill="#ffffff" fill-opacity="0.92"/>'
            % (X(wx - lw / 2), Y(wy - 7.5), round(lw, 1))
        )
        s.append(
            '<text x="%s" y="%s" font-size="11.5" fill="#7a5b00" text-anchor="middle">%s</text>'
            % (X(wx), Y(wy + 3.5), lab)
        )

    for n, cols in ENT.items():
        x, y, w, h = boxes[n]
        s.append(
            '<rect x="%s" y="%s" width="%s" height="%s" rx="4" fill="#f7f9ff" stroke="#26406e" stroke-width="1.7"/>'
            % (X(x), Y(y), round(w, 1), round(h, 1))
        )
        s.append(
            '<rect x="%s" y="%s" width="%s" height="%s" rx="4" fill="#dbe4f7"/>'
            % (X(x), Y(y), round(w, 1), HH)
        )
        s.append(
            '<rect x="%s" y="%s" width="%s" height="9" fill="#dbe4f7"/>'
            % (X(x), Y(y + HH - 9), round(w, 1))
        )
        s.append(
            '<text x="%s" y="%s" font-size="13.5" font-weight="700" fill="#12264d" text-anchor="middle">%s</text>'
            % (X(x + w / 2), Y(y + 18), n)
        )
        tW = max([tw(c[0]) for c in cols] + [10])
        for j, (typ, nm, key) in enumerate(cols):
            ry = y + HH + RH * j
            if j:
                s.append(
                    '<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="#e6ebf5" stroke-width="1"/>'
                    % (X(x), Y(ry), X(x + w), Y(ry))
                )
            s.append(
                '<text x="%s" y="%s" font-size="11.5" fill="#7a869c">%s</text>'
                % (X(x + PAD), Y(ry + 15), typ)
            )
            deco = ' text-decoration="underline"' if key == "PK" else ""
            s.append(
                '<text x="%s" y="%s" font-size="12" fill="#1b2a44"%s>%s</text>'
                % (X(x + PAD + tW + 12), Y(ry + 15), deco, nm)
            )
            if key:
                col = "#b00000" if key == "PK" else "#2f6b34"
                s.append(
                    '<text x="%s" y="%s" font-size="10.5" font-weight="700" fill="%s" text-anchor="end">%s</text>'
                    % (X(x + w - PAD), Y(ry + 15), col, key)
                )

    sys.stderr.write("labels_on_tables=%d labels_on_feet=%d\n" % (LBAD[0], LBAD[1]))
    s.append(
        '<text x="26" y="%d" font-size="12.5" fill="#555">Наконечники: ‖ — один и только один (FK→PK) · ○&lt; — ноль или многие</text>'
        % (H - 26)
    )
    s.append("</svg>")
    return "\n".join(s)


if __name__ == "__main__":
    import json
    from pathlib import Path

    if len(sys.argv) != 3:
        raise SystemExit("Usage: gen_crowsfoot.py OUTPUT.svg MODEL.json")
    model = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8-sig"))
    ENT, RELS, TITLE = model["ENT"], model["RELS"], model.get("TITLE", "ER diagram")
    if not ENT:
        raise SystemExit("Model must contain nonempty ENT")
    SIZE = {n: table_size(n, c) for n, c in ENT.items()}
    Path(sys.argv[1]).write_text(gen(), encoding="utf-8")
