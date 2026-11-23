"""Partes, transformaciones y composición suave de formas."""
import math

import numpy as np

from .common import BuildError, euler_to_matrix
from .noise import fbm
from .shapes import Cone, make_shape

OPS = ('union', 'subtract', 'intersect')
MIRROR = {'x': np.diag([-1.0, 1.0, 1.0]), 'y': np.diag([1.0, -1.0, 1.0]), 'z': np.diag([1.0, 1.0, -1.0])}
PART_KEYS = {
    'name', 'shape', 'op', 'blend', 'material', 'pos', 'rot', 'scale', 'mirror', 'shell', 'inflate',
    'noise', 'group', 'bands', 'bone', 'bind', 'array', 'radial', 'comment',
    # campos propios de cada forma
    'radius', 'radii', 'size', 'height', 'round', 'a', 'b', 'ra', 'rb', 'major', 'minor', 'profile',
    'smooth', 'polygon', 'axis', 'depth', 'points', '_tpl', 'bandAxis', 'thickness',
}


def smin(a, b, k):
    if k <= 0:
        return np.minimum(a, b)
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    return b * (1 - h) + a * h - k * h * (1 - h)


def smax(a, b, k):
    return -smin(-a, -b, k)


class Part:
    def __init__(self, d, where, materials=None, bones=None):
        unknown = set(d) - PART_KEYS
        if unknown:
            raise BuildError(f'{where}: campos desconocidos {sorted(unknown)}. Revisa references/spec.md')
        self.name = str(d.get('name') or where)
        self.where = where
        self.shape = make_shape(d, where)
        self.op = d.get('op', 'union')
        if self.op not in OPS:
            raise BuildError(f'{where}.op: usa "union", "subtract" o "intersect"')
        self.blend = float(d.get('blend', 0.0))
        if self.blend < 0:
            raise BuildError(f'{where}.blend: no puede ser negativo')
        self.material = d.get('material')
        if self.material is not None and materials is not None and self.material not in materials:
            raise BuildError(f'{where}.material: "{self.material}" no está definido en "materials" '
                             f'(definidos: {", ".join(sorted(materials))})')
        self.bands = None
        self.band_axis = None
        if d.get('bands') is not None:
            if d.get('bandAxis') is not None:
                ax = d['bandAxis']
                try:
                    a = np.asarray(ax[0], float).reshape(3)
                    b = np.asarray(ax[1], float).reshape(3)
                except Exception:
                    raise BuildError(f'{where}.bandAxis: usa [[x, y, z], [x, y, z]] (coordenadas locales de la parte)')
                self.band_axis = (a, b)
            elif isinstance(self.shape, Cone):
                self.band_axis = (self.shape.a, self.shape.b)
            else:
                raise BuildError(f'{where}.bands: con esta forma necesitas "bandAxis": [[inicio], [fin]]')
            bands = []
            for i, bnd in enumerate(d['bands']):
                if not (isinstance(bnd, list) and len(bnd) == 2):
                    raise BuildError(f'{where}.bands[{i}]: usa [t_hasta, "material"] con t entre 0 y 1')
                t, m = float(bnd[0]), bnd[1]
                if materials is not None and m not in materials:
                    raise BuildError(f'{where}.bands[{i}]: material "{m}" no definido')
                bands.append((t, m))
            self.bands = sorted(bands)
        self.R = euler_to_matrix(d.get('rot')) if not isinstance(d.get('rot'), np.ndarray) else d['rot']
        self.t = np.asarray(d.get('pos', [0, 0, 0]), dtype=np.float64)
        if self.t.shape != (3,):
            raise BuildError(f'{where}.pos: usa [x, y, z]')
        self.s = float(d.get('scale', 1.0))
        if self.s <= 0:
            raise BuildError(f'{where}.scale: debe ser > 0 (solo escala uniforme; para estirar usa ellipsoid o box)')
        mir = d.get('mirror')
        if mir is not None and mir not in MIRROR:
            raise BuildError(f'{where}.mirror: usa "x", "y" o "z"')
        self.mirror = MIRROR[mir] if mir else None
        self.shell = float(d.get('shell', 0.0))
        self.inflate = float(d.get('inflate', 0.0))
        nz = d.get('noise')
        self.noise = None
        if nz:
            if not isinstance(nz, dict) or 'amp' not in nz:
                raise BuildError(f'{where}.noise: usa {{"amp": 0.004, "scale": 25}}')
            self.noise = (float(nz['amp']), float(nz.get('scale', 10.0)), int(nz.get('octaves', 3)),
                          int(nz.get('seed', 0)))
        self.group = str(d.get('group', 'main'))
        self.bone = d.get('bone')
        if self.bone is not None and bones is not None and self.bone not in bones:
            raise BuildError(f'{where}.bone: "{self.bone}" no existe. Huesos: {", ".join(bones)}')
        self.bind = d.get('bind', 'rigid')
        if self.bind not in ('rigid', 'smooth'):
            raise BuildError(f'{where}.bind: usa "rigid" o "smooth"')
        self.template = bool(d.get('_tpl', False))
        self.repeated = '#' in self.name or '@' in self.name
        self._bbox = self._compute_bbox()

    # -------------------------------------------------------------- evaluación
    def _local(self, p):
        return ((p - self.t) @ self.R) / self.s

    def _eval_one(self, p):
        q = self._local(p)
        d = self.shape.sdf(q) * self.s
        if self.shell > 0:
            d = np.abs(d) - self.shell / 2
        if self.inflate:
            d = d - self.inflate
        if self.noise:
            amp, sc, octv, seed = self.noise
            d = d + amp * fbm(q * sc, octaves=octv, seed=seed)
        return d

    def sdf(self, p):
        d = self._eval_one(p)
        if self.mirror is not None:
            d = np.minimum(d, self._eval_one(p @ self.mirror))
        return d

    def local_nearest(self, p):
        """Coordenadas locales respecto a la copia (original o espejo) más cercana."""
        q = self._local(p)
        if self.mirror is None:
            return q
        q2 = self._local(p @ self.mirror)
        d1 = self.shape.sdf(q)
        d2 = self.shape.sdf(q2)
        return np.where((d2 < d1)[:, None], q2, q)

    def _band_t(self, q):
        a, b = self.band_axis
        ba = b - a
        return np.clip(((q - a) @ ba) / float(ba @ ba), 0, 1)

    def material_at(self, p):
        """Material por punto (solo distinto del material base cuando hay bands)."""
        if not self.bands:
            return None
        t = self._band_t(self.local_nearest(p) / 1.0)
        out = np.full(len(p), self.bands[-1][1], dtype=object)
        for tt, m in reversed(self.bands):
            out = np.where(t <= tt, m, out)
        return out

    # -------------------------------------------------------------- caja
    def margin(self):
        m = self.blend + abs(self.inflate) + self.shell
        if self.noise:
            m += abs(self.noise[0])
        return m + 1e-4

    def _compute_bbox(self):
        lo, hi = self.shape.bounds()
        corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        w = corners * self.s @ self.R.T + self.t
        if self.mirror is not None:
            w = np.vstack([w, w @ self.mirror])
        m = self.margin()
        return w.min(0) - m, w.max(0) + m

    @property
    def bbox(self):
        return self._bbox

    def min_feature(self):
        f = self.shape.min_feature()
        if f is None:
            return self.shell / 2 if self.shell > 0 else None
        f *= self.s
        if self.shell > 0:
            f = min(f, self.shell / 2)
        return f + max(self.inflate, 0)


def expand_repeats(d, where):
    """array: {count, step}  /  radial: {count, axis, center}. Devuelve lista de dicts."""
    items = [(d, where)]
    if d.get('array'):
        a = d['array']
        n = int(a.get('count', 1))
        step = np.asarray(a.get('step', [0, 0, 0]), dtype=np.float64)
        if n < 1 or step.shape != (3,):
            raise BuildError(f'{where}.array: usa {{"count": 4, "step": [0.1, 0, 0]}}')
        base_pos = np.asarray(d.get('pos', [0, 0, 0]), dtype=np.float64)
        items = []
        for i in range(n):
            dd = dict(d)
            dd.pop('array')
            dd['pos'] = (base_pos + step * i).tolist()
            dd['name'] = f"{d.get('name', where)}#{i}"
            items.append((dd, f'{where}[array {i}]'))
    if d.get('radial'):
        out = []
        for dd, w in items:
            r = dd['radial']
            n = int(r.get('count', 1))
            axis = str(r.get('axis', 'y'))
            center = np.asarray(r.get('center', [0, 0, 0]), dtype=np.float64)
            if n < 1 or axis not in 'xyz':
                raise BuildError(f'{where}.radial: usa {{"count": 8, "axis": "y", "center": [0,0,0]}}')
            base_R = euler_to_matrix(dd.get('rot'))
            base_pos = np.asarray(dd.get('pos', [0, 0, 0]), dtype=np.float64)
            for i in range(n):
                ang = [0.0, 0.0, 0.0]
                ang['xyz'.index(axis)] = 360.0 * i / n
                Rr = euler_to_matrix(ang)
                d2 = dict(dd)
                d2.pop('radial')
                d2['pos'] = (Rr @ (base_pos - center) + center).tolist()
                d2['rot'] = Rr @ base_R
                d2['name'] = f"{dd.get('name', where)}@{i}"
                out.append((d2, f'{w}[radial {i}]'))
        items = out
    return items


class Group:
    def __init__(self, name, parts, voxel=None, priority=1.0):
        self.name, self.parts = name, parts
        self.voxel = voxel
        self.priority = priority
        if parts and parts[0].op != 'union':
            raise BuildError(f'grupo "{name}": la primera parte ("{parts[0].name}") debe ser op "union"')

    def bbox(self):
        unions = [p for p in self.parts if p.op == 'union']
        lo = np.min([p.bbox[0] for p in unions], 0)
        hi = np.max([p.bbox[1] for p in unions], 0)
        return lo, hi

    def sdf(self, pts, bound=False):
        """Distancia compuesta del grupo. Con bound=True, fuera de la caja de cada pieza se usa la distancia a la
        caja (cota inferior: nunca sobreestima); sirve para el muestreo grueso. Con bound=False (por defecto) los
        puntos fuera de todas las cajas quedan 'muy lejos', que es lo correcto para sombras y normales."""
        n = len(pts)
        d = np.full(n, 1e3)
        for i, part in enumerate(self.parts):
            if part.op == 'intersect':
                d = smax(d, part.sdf(pts), part.blend)
                continue
            lo, hi = part.bbox
            mask = np.all((pts >= lo) & (pts <= hi), axis=1)
            if part.op == 'union' and bound:
                # fuera de la caja: la distancia a la caja es una cota inferior válida (nunca sobreestima)
                out = ~mask
                if out.any():
                    q = np.maximum(np.maximum(lo - pts[out], pts[out] - hi), 0)
                    d[out] = np.minimum(d[out], np.sqrt((q * q).sum(1)))
            if not mask.any():
                continue
            idx = np.nonzero(mask)[0]
            pd = part.sdf(pts[idx])
            if part.op == 'union':
                d[idx] = smin(d[idx], pd, part.blend) if i else pd
            else:
                d[idx] = smax(d[idx], -pd, part.blend)
        return d


class Scene:
    def __init__(self, groups):
        self.groups = groups

    @property
    def parts(self):
        return [p for g in self.groups for p in g.parts]

    def sdf(self, pts):
        d = None
        for g in self.groups:
            gd = g.sdf(pts)
            d = gd if d is None else np.minimum(d, gd)
        return d

    def bbox(self):
        boxes = [g.bbox() for g in self.groups]
        return np.min([b[0] for b in boxes], 0), np.max([b[1] for b in boxes], 0)


def build_scene(part_dicts, groups_cfg, materials, bones=None, where='parts'):
    parts = []
    for i, pd in enumerate(part_dicts):
        if not isinstance(pd, dict):
            raise BuildError(f'{where}[{i}]: cada parte debe ser un objeto JSON')
        for dd, w in expand_repeats(pd, f'{where}[{i}]' + (f' ({pd["name"]})' if 'name' in pd else '')):
            parts.append(Part(dd, w, materials, bones))
    order = []
    by_group = {}
    for p in parts:
        if p.group not in by_group:
            by_group[p.group] = []
            order.append(p.group)
        by_group[p.group].append(p)
    groups_cfg = groups_cfg or {}
    for gname in groups_cfg:
        if gname not in by_group:
            raise BuildError(f'groups.{gname}: ninguna parte usa ese grupo')
    groups = []
    for g in order:
        cfg = groups_cfg.get(g, {})
        groups.append(Group(g, by_group[g], voxel=cfg.get('voxel'), priority=float(cfg.get('priority', 1.0))))
    if not groups:
        raise BuildError('el modelo no tiene partes')
    return Scene(groups)


def angle_deg(v):
    return math.degrees(v)
