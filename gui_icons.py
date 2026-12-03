"""Vector line icons for the QuoteMaster interface (V2.3.1).

Every icon is a few polylines on a 24 x 24 grid. They are rasterised in pure Python (anti-aliased by 4x4 supersampling) at the exact
pixel size needed, so they stay sharp at any Windows display scaling (100% .. 200%) and need no image files or imaging library.
Tk PhotoImages are cached per (name, colour, size)."""
import math

_cache = {}


def _circle(cx, cy, r, n=28, a0=0.0, a1=360.0):
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)), cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def _ellipse(cx, cy, rx, ry, a0=0.0, a1=360.0, n=24):
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)), cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def _poly(*pts):
    return list(pts)


ICONS = {
    "dashboard": [[(3.5, 3.5), (10.5, 3.5), (10.5, 10.5), (3.5, 10.5), (3.5, 3.5)], [(13.5, 3.5), (20.5, 3.5), (20.5, 10.5), (13.5, 10.5), (13.5, 3.5)],
                  [(3.5, 13.5), (10.5, 13.5), (10.5, 20.5), (3.5, 20.5), (3.5, 13.5)], [(13.5, 13.5), (20.5, 13.5), (20.5, 20.5), (13.5, 20.5), (13.5, 13.5)]],
    "import": [[(4, 15), (4, 20), (20, 20), (20, 15)], [(12, 3.5), (12, 15)], [(7, 10.5), (12, 15.5), (17, 10.5)]],
    "export": [[(4, 15), (4, 20), (20, 20), (20, 15)], [(12, 15.5), (12, 4)], [(7, 8.5), (12, 3.5), (17, 8.5)]],
    "paste": [[(6, 5), (4.5, 5), (4.5, 21), (19.5, 21), (19.5, 5), (18, 5)], [(8.5, 3), (15.5, 3), (15.5, 7), (8.5, 7), (8.5, 3)], [(8, 12), (16, 12)], [(8, 16), (14, 16)]],
    "workspace": [[(6, 3), (14, 3), (19, 8), (19, 21), (6, 21), (6, 3)], [(14, 3), (14, 8), (19, 8)], [(9, 13), (16, 13)], [(9, 17), (16, 17)]],
    "stock": [[(12, 3), (20, 7.5), (20, 16.5), (12, 21), (4, 16.5), (4, 7.5), (12, 3)], [(4, 7.5), (12, 12), (20, 7.5)], [(12, 12), (12, 21)]],
    "checks": [_circle(12, 12, 9), [(7.5, 12.5), (10.5, 15.5), (16.5, 9)]],
    "release": [[(12, 3), (20, 6), (20, 12), (12, 21), (4, 12), (4, 6), (12, 3)], [(8.5, 12), (11, 14.5), (15.5, 9.5)]],
    "customers": [_circle(9, 8, 3.4), _ellipse(9, 19, 6, 5.5, 180, 360, 14) + [(15, 19)], _circle(17, 9, 2.6), _ellipse(17, 19, 4.2, 4.2, 200, 360, 10)],
    "building": [[(5, 21), (5, 4), (15, 4), (15, 21)], [(15, 9), (20, 9), (20, 21)], [(3, 21), (21, 21)], [(8.5, 8), (11.5, 8)], [(8.5, 12), (11.5, 12)], [(8.5, 16), (11.5, 16)]],
    "data": [_ellipse(12, 6, 7.5, 3, 0, 360), [(4.5, 6), (4.5, 18)], [(19.5, 6), (19.5, 18)], _ellipse(12, 18, 7.5, 3, 0, 180), _ellipse(12, 12, 7.5, 3, 0, 180)],
    "finance": [[(3.5, 3), (3.5, 20.5), (21, 20.5)], [(8, 17), (8, 11)], [(13, 17), (13, 7)], [(18, 17), (18, 13)]],
    "backup": [_circle(12, 12, 8, 24, 40, 330), [(15.5, 3.8), (18.8, 8.3), (13.4, 9.1)]],
    "restore": [_circle(12, 12.5, 7.5, 24, 130, 400), [(3.2, 6.5), (4.6, 11.5), (9.4, 9.6)]],
    "sun": [_circle(12, 12, 4.2)] + [[(12 + 7 * math.cos(math.radians(a)), 12 + 7 * math.sin(math.radians(a))), (12 + 9.6 * math.cos(math.radians(a)), 12 + 9.6 * math.sin(math.radians(a)))] for a in range(0, 360, 45)],
    "moon": [_circle(11, 12, 8.5, 26, 30, 330) + _ellipse(18.36, 12, 5.2, 4.25, 270, 90, 14)],
    "home": [[(3, 11), (12, 3.5), (21, 11)], [(5.5, 9.5), (5.5, 20.5), (18.5, 20.5), (18.5, 9.5)], [(10, 20.5), (10, 14), (14, 14), (14, 20.5)]],
    "settings": [[(4, 7), (20, 7)], [(4, 17), (20, 17)], _circle(9, 7, 2.4), _circle(15, 17, 2.4)],
    "add": [[(12, 5), (12, 19)], [(5, 12), (19, 12)]],
    "search": [_circle(10.5, 10.5, 6.5), [(15.4, 15.4), (20.5, 20.5)]],
    "edit": [[(4, 20), (5, 15), (16, 4), (20, 8), (9, 19), (4, 20)], [(13, 7), (17, 11)]],
    "archive": [[(3.5, 4), (20.5, 4), (20.5, 9), (3.5, 9), (3.5, 4)], [(5, 9), (5, 20), (19, 20), (19, 9)], [(10, 13), (14, 13)]],
    "save": [[(4, 4), (17, 4), (20, 7), (20, 20), (4, 20), (4, 4)], [(8, 4), (8, 9), (15, 9), (15, 4)], [(7, 20), (7, 14), (17, 14), (17, 20)]],
    "open": [[(3, 6), (9, 6), (11, 8), (21, 8), (21, 19), (3, 19), (3, 6)], [(3, 11), (21, 11)]],
    "new": [[(6, 3), (14, 3), (19, 8), (19, 21), (6, 21), (6, 3)], [(14, 3), (14, 8), (19, 8)], [(12.5, 12), (12.5, 18)], [(9.5, 15), (15.5, 15)]],
    "sample": [[(7, 4), (19, 12), (7, 20), (7, 4)]],
    "close": [[(6, 6), (18, 18)], [(18, 6), (6, 18)]],
    "check": [[(5, 12.5), (10, 17.5), (19, 7)]],
    "warn": [[(12, 3.8), (21, 19.5), (3, 19.5), (12, 3.8)], [(12, 10), (12, 14.5)], [(12, 17.2), (12, 17.3)]],
    "info": [_circle(12, 12, 9), [(12, 11), (12, 17)], [(12, 7.6), (12, 7.7)]],
    "error": [_circle(12, 12, 9), [(8.6, 8.6), (15.4, 15.4)], [(15.4, 8.6), (8.6, 15.4)]],
    "chevron": [[(6, 9), (12, 15), (18, 9)]],
    "user": [_circle(12, 8, 4), _ellipse(12, 21, 8, 7.5, 180, 360, 16)],
    "phone": [[(6, 3.5), (9.5, 3.5), (11, 8), (9, 10), (14, 15), (16, 13.5), (20.5, 15), (20.5, 18.5), (17, 20.5), (6, 9), (6, 3.5)]],
    "mail": [[(3, 6), (21, 6), (21, 18), (3, 18), (3, 6)], [(3, 6), (12, 13), (21, 6)]],
    "menu": [[(4, 7), (20, 7)], [(4, 12), (20, 12)], [(4, 17), (20, 17)]],
    "logo": [[(12, 2.8), (20, 7.4), (20, 16.6), (12, 21.2), (4, 16.6), (4, 7.4), (12, 2.8)], [(8.4, 12.2), (11, 14.8), (16, 9.2)]],
}
STROKE = 1.9


def _seg_dist2(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
    qx, qy = ax + t * dx - px, ay + t * dy - py
    return qx * qx + qy * qy


def _hex(c):
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def coverage_rows(name, size, stroke=STROKE):
    """-> list of rows, each a list of coverage values 0..1 (exposed for tests)."""
    paths = ICONS[name]
    segs = []
    for pl in paths:
        for a, b in zip(pl, pl[1:]):
            segs.append((a[0], a[1], b[0], b[1]))
    k = size / 24.0
    half2 = (stroke / 2.0) ** 2
    ss = 4
    rows = []
    for y in range(size):
        row = []
        for x in range(size):
            hit = 0
            for sy in range(ss):
                for sx in range(ss):
                    px, py = (x + (sx + 0.5) / ss) / k, (y + (sy + 0.5) / ss) / k
                    for ax, ay, bx, by in segs:
                        if min(ax, bx) - stroke > px or px > max(ax, bx) + stroke or min(ay, by) - stroke > py or py > max(ay, by) + stroke:
                            continue
                        if _seg_dist2(px, py, ax, ay, bx, by) <= half2:
                            hit += 1
                            break
            row.append(hit / (ss * ss))
        rows.append(row)
    return rows


def icon(name, color, size, bg=None):
    """Tk PhotoImage of the named icon in `color` at `size` px. Needs a default root window. Cached.
    With bg=None the corners are transparent; anti-aliased edges use alpha."""
    import tkinter as tk
    key = (name, color, size, bg)
    if key in _cache:
        return _cache[key]
    rows = coverage_rows(name, size)
    img = tk.PhotoImage(width=size, height=size)
    r, g, b = _hex(color)
    if bg:
        br, bgc, bb = _hex(bg)
        for y, row in enumerate(rows):
            img.put("{" + " ".join("#%02x%02x%02x" % (int(br + (r - br) * a), int(bgc + (g - bgc) * a), int(bb + (b - bb) * a)) for a in row) + "}", to=(0, y))
    else:
        # Tk 8.6 PhotoImage has no per-pixel alpha in put(): use a transparency mask via the "transparency" API when available,
        # otherwise blend against the supplied bg (callers pass bg).
        for y, row in enumerate(rows):
            for x, a in enumerate(row):
                if a > 0.5:
                    img.put(color, to=(x, y))
                else:
                    img.transparency_set(x, y, True)
    _cache[key] = img
    return img


def clear_cache():
    _cache.clear()
