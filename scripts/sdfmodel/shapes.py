"""Formas base como funciones de distancia con signo (SDF) en coordenadas locales.

Cada forma expone:
  sdf(q)        -> distancias (N,) para puntos locales q (N, 3)
  bounds()      -> (min, max) de la caja local que la contiene
  min_feature() -> grosor mínimo aproximado (para avisar si la resolución no alcanza)
"""
import numpy as np

from .common import BuildError


def _vec(v, n, where):
    try:
        a = np.asarray(v, dtype=np.float64).reshape(-1)
    except Exception:
        raise BuildError(f'{where}: se esperaba una lista de {n} números, llegó {v!r}')
    if a.size != n:
        raise BuildError(f'{where}: se esperaba una lista de {n} números, llegó {v!r}')
    return a


def _num(v, where, positive=True):
    try:
        x = float(v)
    except Exception:
        raise BuildError(f'{where}: se esperaba un número, llegó {v!r}')
    if positive and x <= 0:
        raise BuildError(f'{where}: debe ser mayor que 0 (llegó {x})')
    return x


def _length(v):
    return np.sqrt((v * v).sum(-1))


# ------------------------------------------------------------------ 2D helpers

def sd_polygon(p, verts):
    """Distancia con signo a un polígono 2D cerrado (Inigo Quilez)."""
    v = np.asarray(verts, dtype=np.float64)
    d = ((p - v[0]) ** 2).sum(1)
    s = np.ones(len(p))
    n = len(v)
    for i in range(n):
        j = i - 1
        e = v[j] - v[i]
        w = p - v[i]
        ee = max(float(e @ e), 1e-12)
        t = np.clip((w @ e) / ee, 0, 1)
        b = w - t[:, None] * e
        d = np.minimum(d, (b * b).sum(1))
        c1 = p[:, 1] >= v[i, 1]
        c2 = p[:, 1] < v[j, 1]
        c3 = e[0] * w[:, 1] > e[1] * w[:, 0]
        flip = (c1 & c2 & c3) | (~c1 & ~c2 & ~c3)
        s = np.where(flip, -s, s)
    return s * np.sqrt(d)


def catmull_rom(points, closed, samples=8):
    pts = np.asarray(points, dtype=np.float64)
    n = len(pts)
    if n < 3:
        return pts
    out = []
    segs = n if closed else n - 1
    for i in range(segs):
        p0 = pts[(i - 1) % n] if closed else pts[max(i - 1, 0)]
        p1 = pts[i % n]
        p2 = pts[(i + 1) % n]
        p3 = pts[(i + 2) % n] if closed else pts[min(i + 2, n - 1)]
        for k in range(samples):
            t = k / samples
            t2, t3 = t * t, t * t * t
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    if not closed:
        out.append(pts[-1])
    return np.array(out)


# ------------------------------------------------------------------ formas

class Shape:
    kind = 'shape'

    def sdf(self, q):
        raise NotImplementedError

    def bounds(self):
        raise NotImplementedError

    def min_feature(self):
        return None


class Sphere(Shape):
    kind = 'sphere'

    def __init__(self, d, where):
        self.r = _num(d.get('radius'), f'{where}.radius')

    def sdf(self, q):
        return _length(q) - self.r

    def bounds(self):
        return -np.full(3, self.r), np.full(3, self.r)

    def min_feature(self):
        return self.r


class Ellipsoid(Shape):
    kind = 'ellipsoid'

    def __init__(self, d, where):
        self.r = _vec(d.get('radii'), 3, f'{where}.radii')
        if (self.r <= 0).any():
            raise BuildError(f'{where}.radii: todos los radios deben ser > 0')

    def sdf(self, q):
        k0 = _length(q / self.r)
        k1 = _length(q / (self.r * self.r))
        return k0 * (k0 - 1.0) / np.maximum(k1, 1e-9)

    def bounds(self):
        return -self.r, self.r

    def min_feature(self):
        return float(self.r.min())


class Box(Shape):
    """Caja con aristas redondeadas. size = medidas completas; radius = redondeo de aristas."""
    kind = 'box'

    def __init__(self, d, where):
        self.size = _vec(d.get('size'), 3, f'{where}.size')
        if (self.size <= 0).any():
            raise BuildError(f'{where}.size: todas las medidas deben ser > 0')
        self.rr = float(d.get('radius', 0.0))
        half = self.size / 2
        if self.rr < 0 or self.rr > half.min():
            raise BuildError(f'{where}.radius: debe estar entre 0 y la mitad de la medida más chica ({half.min():.4f})')
        self.b = half - self.rr

    def sdf(self, q):
        qq = np.abs(q) - self.b
        outside = _length(np.maximum(qq, 0))
        inside = np.minimum(qq.max(1), 0)
        return outside + inside - self.rr

    def bounds(self):
        return -self.size / 2, self.size / 2

    def min_feature(self):
        return float(self.size.min() / 2)


class Cylinder(Shape):
    """Cilindro sobre el eje Y, centrado en el origen. radius, height, round (redondeo de bordes)."""
    kind = 'cylinder'

    def __init__(self, d, where):
        self.r = _num(d.get('radius'), f'{where}.radius')
        self.h = _num(d.get('height'), f'{where}.height')
        self.rb = float(d.get('round', 0.0))
        if self.rb < 0 or self.rb > min(self.r, self.h / 2):
            raise BuildError(f'{where}.round: debe estar entre 0 y {min(self.r, self.h / 2):.4f}')

    def sdf(self, q):
        dx = _length(q[:, [0, 2]]) - self.r + self.rb
        dy = np.abs(q[:, 1]) - self.h / 2 + self.rb
        w = np.stack([dx, dy], 1)
        return np.minimum(np.maximum(dx, dy), 0) + _length(np.maximum(w, 0)) - self.rb

    def bounds(self):
        return np.array([-self.r, -self.h / 2, -self.r]), np.array([self.r, self.h / 2, self.r])

    def min_feature(self):
        return min(self.r, self.h / 2)


class Cone(Shape):
    """Cono redondeado (o cápsula si ra == rb) entre los puntos a y b."""
    kind = 'cone'

    def __init__(self, d, where):
        self.a = _vec(d.get('a'), 3, f'{where}.a')
        self.b = _vec(d.get('b'), 3, f'{where}.b')
        if 'radius' in d:
            self.ra = self.rb = _num(d['radius'], f'{where}.radius')
        else:
            self.ra = _num(d.get('ra'), f'{where}.ra')
            self.rb = _num(d.get('rb'), f'{where}.rb')
        if np.linalg.norm(self.b - self.a) < 1e-6:
            raise BuildError(f'{where}: los puntos a y b no pueden ser iguales')

    def sdf(self, p):
        ba = self.b - self.a
        l2 = float(ba @ ba)
        rr = self.ra - self.rb
        a2 = l2 - rr * rr
        il2 = 1.0 / l2
        pa = p - self.a
        y = pa @ ba
        z = y - l2
        xv = pa * l2 - y[:, None] * ba
        x2 = (xv * xv).sum(1)
        y2 = y * y * l2
        z2 = z * z * l2
        k = np.sign(rr) * rr * rr * x2
        d1 = np.sqrt(x2 + z2) * il2 - self.rb
        d2 = np.sqrt(x2 + y2) * il2 - self.ra
        d3 = (np.sqrt(np.maximum(x2 * a2 * il2, 0)) + y * rr) * il2 - self.ra
        return np.where(np.sign(z) * a2 * z2 > k, d1, np.where(np.sign(y) * a2 * y2 < k, d2, d3))

    def t_along(self, p):
        ba = self.b - self.a
        return np.clip(((p - self.a) @ ba) / float(ba @ ba), 0, 1)

    def radius_at(self, t):
        return self.ra + (self.rb - self.ra) * t

    def bounds(self):
        m = max(self.ra, self.rb)
        return np.minimum(self.a, self.b) - m, np.maximum(self.a, self.b) + m

    def min_feature(self):
        return min(self.ra, self.rb)


class Torus(Shape):
    """Dona acostada en el plano XZ (eje Y). major = radio del anillo, minor = grosor."""
    kind = 'torus'

    def __init__(self, d, where):
        self.R = _num(d.get('major'), f'{where}.major')
        self.r = _num(d.get('minor'), f'{where}.minor')

    def sdf(self, q):
        qx = _length(q[:, [0, 2]]) - self.R
        return np.sqrt(qx * qx + q[:, 1] ** 2) - self.r

    def bounds(self):
        m = self.R + self.r
        return np.array([-m, -self.r, -m]), np.array([m, self.r, m])

    def min_feature(self):
        return self.r


def sd_polyline(p, verts):
    v = np.asarray(verts, dtype=np.float64)
    d = np.full(len(p), np.inf)
    for i in range(len(v) - 1):
        e = v[i + 1] - v[i]
        w = p - v[i]
        t = np.clip((w @ e) / max(float(e @ e), 1e-12), 0, 1)
        b = w - t[:, None] * e
        d = np.minimum(d, (b * b).sum(1))
    return np.sqrt(d)


class Lathe(Shape):
    """Sólido de revolución alrededor del eje Y. profile = [[radio, altura], ...] de abajo hacia arriba.
    Con "thickness" se vuelve una superficie abierta de ese grosor (pantallas, tazones, campanas)."""
    kind = 'lathe'

    def __init__(self, d, where):
        prof = d.get('profile')
        if not isinstance(prof, list) or len(prof) < 2:
            raise BuildError(f'{where}.profile: se necesitan al menos 2 puntos [radio, altura]')
        pts = np.array([_vec(p, 2, f'{where}.profile[{i}]') for i, p in enumerate(prof)])
        if (pts[:, 0] < 0).any():
            raise BuildError(f'{where}.profile: los radios no pueden ser negativos')
        if d.get('smooth', False) and len(pts) >= 3:
            pts = catmull_rom(pts, closed=False)
            pts[:, 0] = np.maximum(pts[:, 0], 0)
        self.thickness = float(d.get('thickness', 0.0))
        self.open_pts = pts.copy()
        poly = list(pts)
        if pts[0, 0] > 0:
            poly.insert(0, np.array([0.0, pts[0, 1]]))
        if pts[-1, 0] > 0:
            poly.append(np.array([0.0, pts[-1, 1]]))
        self.poly = np.array(poly)
        self.rmax = float(pts[:, 0].max())
        self.ymin, self.ymax = float(pts[:, 1].min()), float(pts[:, 1].max())
        if self.rmax <= 0:
            raise BuildError(f'{where}.profile: al menos un radio debe ser > 0')

    def sdf(self, q):
        p2 = np.stack([_length(q[:, [0, 2]]), q[:, 1]], 1)
        if self.thickness > 0:
            return sd_polyline(p2, self.open_pts) - self.thickness / 2
        return sd_polygon(p2, self.poly)

    def bounds(self):
        m = self.thickness / 2
        return (np.array([-self.rmax - m, self.ymin - m, -self.rmax - m]),
                np.array([self.rmax + m, self.ymax + m, self.rmax + m]))

    def min_feature(self):
        return self.thickness / 2 if self.thickness > 0 else None


_AXES = {'x': (2, 1, 0), 'y': (0, 2, 1), 'z': (0, 1, 2)}  # (u, v, eje de extrusión)


class Extrude(Shape):
    """Polígono 2D extruido. axis='y': polígono en (x, z); 'x': en (z, y); 'z': en (x, y)."""
    kind = 'extrude'

    def __init__(self, d, where):
        poly = d.get('polygon')
        if not isinstance(poly, list) or len(poly) < 3:
            raise BuildError(f'{where}.polygon: se necesitan al menos 3 puntos 2D')
        pts = np.array([_vec(p, 2, f'{where}.polygon[{i}]') for i, p in enumerate(poly)])
        axis = str(d.get('axis', 'y')).lower()
        if axis not in _AXES:
            raise BuildError(f'{where}.axis: usa "x", "y" o "z"')
        self.u, self.v, self.w = _AXES[axis]
        if d.get('smooth', False):
            pts = catmull_rom(pts, closed=True)
        self.poly = pts
        self.h = _num(d.get('depth'), f'{where}.depth')
        self.rr = float(d.get('round', 0.0))
        span = pts.max(0) - pts.min(0)
        if self.rr < 0 or self.rr > min(self.h / 2, span.min() / 2):
            raise BuildError(f'{where}.round: debe estar entre 0 y {min(self.h / 2, span.min() / 2):.4f}')

    def sdf(self, q):
        p2 = np.stack([q[:, self.u], q[:, self.v]], 1)
        d2 = sd_polygon(p2, self.poly) + self.rr
        dz = np.abs(q[:, self.w]) - self.h / 2 + self.rr
        w = np.stack([d2, dz], 1)
        return np.minimum(np.maximum(d2, dz), 0) + _length(np.maximum(w, 0)) - self.rr

    def bounds(self):
        lo, hi = np.zeros(3), np.zeros(3)
        lo[self.u], hi[self.u] = self.poly[:, 0].min(), self.poly[:, 0].max()
        lo[self.v], hi[self.v] = self.poly[:, 1].min(), self.poly[:, 1].max()
        lo[self.w], hi[self.w] = -self.h / 2, self.h / 2
        return lo, hi

    def min_feature(self):
        return self.h / 2


class Tube(Shape):
    """Cadena de conos redondeados que pasa por points; radius fijo o radii por punto."""
    kind = 'tube'

    def __init__(self, d, where):
        pts = d.get('points')
        if not isinstance(pts, list) or len(pts) < 2:
            raise BuildError(f'{where}.points: se necesitan al menos 2 puntos [x, y, z]')
        P = np.array([_vec(p, 3, f'{where}.points[{i}]') for i, p in enumerate(pts)])
        if 'radii' in d:
            R = np.array([_num(r, f'{where}.radii') for r in d['radii']])
            if len(R) != len(P):
                raise BuildError(f'{where}.radii: debe tener un radio por punto ({len(P)})')
        else:
            R = np.full(len(P), _num(d.get('radius'), f'{where}.radius'))
        if d.get('smooth', False) and len(P) >= 3:
            both = catmull_rom(np.hstack([P, R[:, None]]), closed=False, samples=4)
            P, R = both[:, :3], np.maximum(both[:, 3], 1e-4)
        self.segs = []
        for i in range(len(P) - 1):
            if np.linalg.norm(P[i + 1] - P[i]) < 1e-6:
                continue
            self.segs.append(Cone({'a': P[i], 'b': P[i + 1], 'ra': R[i], 'rb': R[i + 1]}, where))
        if not self.segs:
            raise BuildError(f'{where}.points: los puntos están todos encimados')
        self.P, self.R = P, R

    def sdf(self, q):
        d = self.segs[0].sdf(q)
        for s in self.segs[1:]:
            d = np.minimum(d, s.sdf(q))
        return d

    def bounds(self):
        m = self.R.max()
        return self.P.min(0) - m, self.P.max(0) + m

    def min_feature(self):
        return float(self.R.min())


SHAPES = {
    'sphere': Sphere,
    'ellipsoid': Ellipsoid,
    'box': Box,
    'cylinder': Cylinder,
    'cone': Cone,
    'capsule': Cone,
    'torus': Torus,
    'lathe': Lathe,
    'extrude': Extrude,
    'tube': Tube,
}


def make_shape(d, where):
    kind = d.get('shape')
    if kind not in SHAPES:
        raise BuildError(f'{where}.shape: "{kind}" no existe. Formas válidas: {", ".join(sorted(SHAPES))}')
    return SHAPES[kind](d, where)
