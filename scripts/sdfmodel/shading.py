"""Materiales, asignación por zona, color por vértice, oclusión ambiental y patrones."""
import numpy as np

from .common import BuildError, hex_to_srgb, saturation, srgb_to_linear, warn
from .noise import fbm

MAT_KEYS = {'color', 'roughness', 'metalness', 'variation', 'noiseScale', 'pattern', 'grime', 'emissive',
            'emissiveStrength', 'ao', 'comment'}
PATTERNS = {'stripes', 'checks', 'camo', 'spots', 'gradient', 'eye', 'noise'}


class Material:
    def __init__(self, name, d):
        unknown = set(d) - MAT_KEYS
        if unknown:
            raise BuildError(f'materials.{name}: campos desconocidos {sorted(unknown)}')
        if 'color' not in d:
            raise BuildError(f'materials.{name}: falta "color"')
        self.name = name
        self.srgb = hex_to_srgb(d['color'], f'materials.{name}.color')
        self.roughness = float(np.clip(d.get('roughness', 0.7), 0, 1))
        self.metalness = float(np.clip(d.get('metalness', 0.0), 0, 1))
        self.variation = float(np.clip(d.get('variation', 0.08), 0, 1))
        self.noise_scale = float(d.get('noiseScale', 12.0))
        self.grime = float(np.clip(d.get('grime', 0.2), 0, 1))
        self.ao = float(np.clip(d.get('ao', 1.0), 0, 1))
        self.emissive = hex_to_srgb(d['emissive'], f'materials.{name}.emissive') if d.get('emissive') else None
        self.emissive_strength = float(d.get('emissiveStrength', 1.0))
        self.pattern = None
        pat = d.get('pattern')
        if pat:
            if not isinstance(pat, dict) or pat.get('type') not in PATTERNS:
                raise BuildError(f'materials.{name}.pattern.type: usa uno de {sorted(PATTERNS)}')
            self.pattern = dict(pat)
            for key in ('color2', 'color3', 'iris', 'pupil'):
                if key in pat:
                    self.pattern[key] = hex_to_srgb(pat[key], f'materials.{name}.pattern.{key}')
        if saturation(self.srgb) > 0.92 and max(self.srgb) > 0.9 and self.emissive is None:
            warn(f'materials.{name}: el color {d["color"]} es casi puro/neón; los materiales reales se ven mejor '
                 'con saturación y brillo un poco más bajos.')


def parse_materials(d):
    if not isinstance(d, dict) or not d:
        raise BuildError('"materials" debe ser un objeto con al menos un material')
    return {k: Material(k, v) for k, v in d.items()}


# --------------------------------------------------------------- asignación

def part_distances(parts, pts):
    return np.stack([np.abs(p.sdf(pts)) for p in parts], 1) if parts else np.zeros((len(pts), 0))


def resolve_materials(group, pts, default, tol=1e-3):
    """Nombre de material por punto, parte dueña (índice en group.parts) y parte más cercana.

    Regla: un punto de la superficie pertenece a la parte cuya superficie le queda más cerca.
    Si el punto está *dentro* de una parte de unión, esa superficie fue tallada por una resta:
    entonces manda la resta (si tiene material) o, en su defecto, la parte que lo contiene."""
    n, P = len(pts), len(group.parts)
    score = np.full((n, P), np.inf)
    nearest = np.full((n, P), np.inf)
    dist = {}
    carved = np.zeros(n, dtype=bool)
    for i, part in enumerate(group.parts):
        lo, hi = part.bbox
        m = max(tol, 1e-4) * 4
        inside = np.all((pts >= lo - m) & (pts <= hi + m), axis=1)
        idx = np.nonzero(inside)[0]
        if len(idx) == 0:
            continue
        d = part.sdf(pts[idx])
        dist[i] = (idx, d)
        nearest[idx, i] = np.abs(d)
        if part.op == 'subtract':
            carved[idx] |= np.abs(d) < 3 * tol
    for i, part in enumerate(group.parts):
        if i not in dist or (part.material is None and part.bands is None):
            continue
        idx, d = dist[i]
        if part.op == 'union':
            # dentro de una pieza: si una resta talló esa zona, la superficie es de la resta;
            # si no, es solo la cuerda de un triángulo grande y sigue siendo de esta pieza
            deep = (d < -tol) & carved[idx]
            score[idx, i] = np.where(deep, 10.0 + np.abs(d), np.abs(np.minimum(d, 0)) * 0.5 + np.maximum(d, 0))
        else:
            score[idx, i] = np.abs(d)
    if not np.isfinite(score).any():
        raise BuildError(f'grupo "{group.name}": ninguna parte tiene "material"')
    # puntos fuera de todas las cajas (raro): usa la parte con material más cercana
    lost = ~np.isfinite(score).any(1)
    if lost.any():
        for i, part in enumerate(group.parts):
            if part.material is not None or part.bands is not None:
                score[lost, i] = np.abs(part.sdf(pts[lost]))
    owner = score.argmin(1)
    names = np.empty(n, dtype=object)
    for i, part in enumerate(group.parts):
        sel = owner == i
        if not sel.any():
            continue
        if part.bands:
            names[sel] = part.material_at(pts[sel])
        else:
            names[sel] = part.material or default
    return names, owner, nearest.argmin(1)


# --------------------------------------------------------------- color

def ambient_occlusion(scene_sdf, pts, nrm, step):
    occ = np.zeros(len(pts))
    w = 1.0
    for i in range(1, 6):
        h = step * i
        d = scene_sdf(pts + nrm * h)
        occ += w * np.maximum(h - d, 0) / h
        w *= 0.6
    return np.clip(1.0 - 0.45 * occ, 0.35, 1.0)


def pattern_color(mat, pts, local_scale, base):
    pat = mat.pattern
    if not pat:
        return base
    kind = pat['type']
    c2 = pat.get('color2', base * 0.6)
    scale = float(pat.get('scale', 1.0))
    axis = 'xyz'.index(pat.get('axis', 'y'))
    if kind == 'stripes':
        freq = 40.0 / scale
        t = 0.5 + 0.5 * np.sin(pts[:, axis] * freq * np.pi)
        width = float(pat.get('width', 0.5))
        m = (t > 1 - width).astype(float)
        return base * (1 - m[:, None]) + c2 * m[:, None]
    if kind == 'checks':
        freq = 20.0 / scale
        a = np.floor(pts[:, 0] * freq) + np.floor(pts[:, 1] * freq) + np.floor(pts[:, 2] * freq)
        m = (a % 2).astype(float) * 0.6 + 0.2 * (0.5 + 0.5 * np.sin(pts[:, 1] * freq * np.pi * 2))
        return base * (1 - m[:, None]) + c2 * m[:, None]
    if kind == 'camo':
        c3 = pat.get('color3', base * 1.2)
        n1 = fbm(pts * (6.0 / scale), octaves=3, seed=7)
        n2 = fbm(pts * (6.0 / scale) + 13.7, octaves=3, seed=11)
        out = base.copy() if base.ndim == 2 else np.tile(base, (len(pts), 1))
        out = np.where((n1 > 0.08)[:, None], c2, out)
        out = np.where((n2 > 0.15)[:, None], c3, out)
        return out
    if kind == 'spots':
        n = fbm(pts * (8.0 / scale), octaves=2, seed=3)
        m = np.clip((n - 0.15) * 8, 0, 1)
        return base * (1 - m[:, None]) + c2 * m[:, None]
    if kind == 'gradient':
        lo, hi = float(pat.get('from', pts[:, axis].min())), float(pat.get('to', pts[:, axis].max()))
        t = np.clip((pts[:, axis] - lo) / max(hi - lo, 1e-6), 0, 1)
        return base * (1 - t[:, None]) + c2 * t[:, None]
    if kind == 'noise':
        n = fbm(pts * (10.0 / scale), octaves=4, seed=5)
        m = np.clip(0.5 + n * 1.2, 0, 1)
        return base * (1 - m[:, None]) + c2 * m[:, None]
    if kind == 'eye':
        # pts deben venir en coordenadas relativas al centro del ojo, mirando a +Z
        v = pts
        v = v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)
        ang = np.degrees(np.arccos(np.clip(v[:, 2], -1, 1)))
        iris = pat.get('iris', np.array([0.33, 0.22, 0.12]))
        pupil = pat.get('pupil', np.array([0.02, 0.02, 0.02]))
        ir, pr = float(pat.get('irisAngle', 24)), float(pat.get('pupilAngle', 10))
        out = base.copy() if base.ndim == 2 else np.tile(base, (len(pts), 1))
        ring = np.clip((ir - ang) / 3.0, 0, 1)[:, None]
        out = out * (1 - ring) + iris * ring
        pm = np.clip((pr - ang) / 2.0, 0, 1)[:, None]
        out = out * (1 - pm) + pupil * pm
        return out
    return base


def vertex_colors(mat, pts, ao, extent, seed=0):
    base = np.tile(mat.srgb, (len(pts), 1))
    col = pattern_color(mat, pts, extent, base)
    if mat.variation > 0:
        n = fbm(pts * mat.noise_scale, octaves=2, seed=seed + 31)
        col = col * (1.0 + mat.variation * n[:, None] * 1.6)
    lin = srgb_to_linear(np.clip(col, 0, 1))
    strength = mat.ao * (0.55 + 0.45 * mat.grime)
    shade = 1.0 - strength * (1.0 - ao)
    lin = lin * shade[:, None]
    return np.clip(lin, 0, 1)


def split_by_material(verts, faces, face_mat):
    out = {}
    for m in np.unique(face_mat):
        sel = faces[face_mat == m]
        used = np.unique(sel)
        remap = -np.ones(len(verts), dtype=np.int64)
        remap[used] = np.arange(len(used))
        out[m] = (verts[used], remap[sel], used)
    return out
