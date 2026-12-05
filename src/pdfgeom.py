"""Read vector paths + text from an AutoCAD-plotted PDF, per OCG layer.

Raw PDF coords (unrotated page space, points):  x runs along the plot LENGTH
(small x = road/south, large x = rear/north), y runs across (small y = west).
Model coords (inches): X = east, Y = north, origin = SW corner of plot.
"""
import math
import pymupdf


def bez_pts(p0, p1, p2, p3, n=16):
    out = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        out.append((u**3 * p0.x + 3 * u * u * t * p1.x + 3 * u * t * t * p2.x + t**3 * p3.x,
                    u**3 * p0.y + 3 * u * u * t * p1.y + 3 * u * t * t * p2.y + t**3 * p3.y))
    return out


class Sheet:
    def __init__(self, path):
        self.path = path
        self.doc = pymupdf.open(path)
        self.page = self.doc[0]
        self.paths = []   # list of dict(layer, kind, pts, closed, fill)
        for d in self.page.get_drawings():
            lay = d.get("layer") or ""
            for it in d["items"]:
                k = it[0]
                if k == "l":
                    pts = [(it[1].x, it[1].y), (it[2].x, it[2].y)]
                elif k == "c":
                    pts = bez_pts(*it[1:5])
                elif k == "qu":
                    q = it[1]
                    pts = [(q.ul.x, q.ul.y), (q.ur.x, q.ur.y), (q.lr.x, q.lr.y), (q.ll.x, q.ll.y), (q.ul.x, q.ul.y)]
                elif k == "re":
                    r = it[1]
                    pts = [(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1), (r.x0, r.y0)]
                else:
                    continue
                self.paths.append(dict(layer=lay, kind=k, pts=pts, ctrl=it[1:] if k == "c" else None))

    def layer(self, *names):
        names = set(names)
        return [p for p in self.paths if p["layer"] in names]

    def texts(self):
        """Text lines with centre in raw coords."""
        out = []
        for b in self.page.get_text("dict")["blocks"]:
            for l in b.get("lines", []):
                t = " ".join(s["text"] for s in l["spans"]).strip()
                if t:
                    x0, y0, x1, y1 = l["bbox"]
                    out.append(dict(text=t, cx=(x0 + x1) / 2, cy=(y0 + y1) / 2, bbox=(x0, y0, x1, y1)))
        return out


class Xform:
    """raw pt -> model inches.  X = (y - y0)*ky ; Y = (x - x0)*kx."""

    def __init__(self, x0, y0, kx, ky):
        self.x0, self.y0, self.kx, self.ky = x0, y0, kx, ky

    def __call__(self, p):
        return ((p[1] - self.y0) * self.ky, (p[0] - self.x0) * self.kx)

    def inv(self, P):
        return (P[1] / self.kx + self.x0, P[0] / self.ky + self.y0)

    def pts(self, pts):
        return [self(p) for p in pts]

    def as_dict(self):
        return dict(x0=self.x0, y0=self.y0, kx=self.kx, ky=self.ky)


def seg_len(pts):
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
