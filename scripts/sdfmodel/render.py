"""Rasterizador por software (numpy) para la hoja de revisión. No necesita GPU ni navegador."""
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .common import linear_to_srgb

KEY_DIR = np.array([-0.45, 0.80, 0.55])   # hacia la luz principal
FILL_DIR = np.array([0.70, 0.35, 0.35])
RIM_DIR = np.array([0.10, 0.50, -0.90])
SKY = np.array([0.55, 0.62, 0.75])
GROUND_C = np.array([0.36, 0.33, 0.30])
BG_TOP = np.array([0.42, 0.52, 0.66])
BG_BOTTOM = np.array([0.78, 0.80, 0.82])


def _n(v):
    return v / np.linalg.norm(v)


# ------------------------------------------------------------------ raster

def rasterize(xy, depth, faces, W, H, cull=True):
    """Z-buffer. xy en píxeles (V,2), depth (V,) más chico = más cerca.
    Devuelve (zbuf, tri_id, b0, b1, b2) por píxel."""
    zbuf = np.full(W * H, np.inf)
    tri = np.full(W * H, -1, dtype=np.int64)
    bary = np.zeros((W * H, 3))
    a, b, c = xy[faces[:, 0]], xy[faces[:, 1]], xy[faces[:, 2]]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    ok = np.abs(area) > 1e-9
    if cull:
        ok &= area < 0  # en pantalla (y hacia abajo) las caras frontales quedan en sentido horario
    za, zb, zc = depth[faces[:, 0]], depth[faces[:, 1]], depth[faces[:, 2]]
    ok &= (za > 0) & (zb > 0) & (zc > 0)
    ids = np.nonzero(ok)[0]
    if len(ids) == 0:
        return zbuf.reshape(H, W), tri.reshape(H, W), bary.reshape(H, W, 3)
    lo = np.floor(np.minimum(np.minimum(a[ids], b[ids]), c[ids])).astype(np.int64)
    hi = np.ceil(np.maximum(np.maximum(a[ids], b[ids]), c[ids])).astype(np.int64)
    lo = np.maximum(lo, 0)
    hi = np.minimum(hi, [W - 1, H - 1])
    vis = (hi[:, 0] >= lo[:, 0]) & (hi[:, 1] >= lo[:, 1])
    ids, lo, hi = ids[vis], lo[vis], hi[vis]
    size = np.maximum(hi[:, 0] - lo[:, 0], hi[:, 1] - lo[:, 1]) + 1
    buckets = [4, 8, 16, 32, 64, 128, 256, 512, 1024, 4096]
    prev = 0
    for s in buckets:
        sel = np.nonzero((size > prev) & (size <= s))[0]
        prev = s
        if len(sel) == 0:
            continue
        oy, ox = np.mgrid[0:s, 0:s]
        ox, oy = ox.ravel(), oy.ravel()
        chunk = max(1, 3_000_000 // (s * s))
        for k in range(0, len(sel), chunk):
            ss = sel[k:k + chunk]
            t = ids[ss]
            px = lo[ss, 0][:, None] + ox[None, :]
            py = lo[ss, 1][:, None] + oy[None, :]
            inside = (px <= hi[ss, 0][:, None]) & (py <= hi[ss, 1][:, None])
            cx, cy = px + 0.5, py + 0.5
            A, B, C = a[t], b[t], c[t]
            ar = area[t][:, None]
            w0 = ((B[:, 0:1] - cx) * (C[:, 1:2] - cy) - (B[:, 1:2] - cy) * (C[:, 0:1] - cx)) / ar
            w1 = ((C[:, 0:1] - cx) * (A[:, 1:2] - cy) - (C[:, 1:2] - cy) * (A[:, 0:1] - cx)) / ar
            w2 = 1.0 - w0 - w1
            inside &= (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
            if not inside.any():
                continue
            z = w0 * za[t][:, None] + w1 * zb[t][:, None] + w2 * zc[t][:, None]
            r, col = np.nonzero(inside)
            pix = py[r, col] * W + px[r, col]
            zz = z[r, col]
            order = np.lexsort((zz, pix))
            pix, zz = pix[order], zz[order]
            r, col = r[order], col[order]
            first = np.ones(len(pix), dtype=bool)
            first[1:] = pix[1:] != pix[:-1]
            pix, zz, r, col = pix[first], zz[first], r[first], col[first]
            better = zz < zbuf[pix]
            pix, zz, r, col = pix[better], zz[better], r[better], col[better]
            zbuf[pix] = zz
            tri[pix] = t[r]
            bary[pix, 0] = w0[r, col]
            bary[pix, 1] = w1[r, col]
            bary[pix, 2] = w2[r, col]
    return zbuf.reshape(H, W), tri.reshape(H, W), bary.reshape(H, W, 3)


# ------------------------------------------------------------------ escena

def merge(submeshes):
    """Un solo submesh con texturas (lo que produce la tubería)."""
    sm = submeshes[0]
    P, N, F = sm['positions'], sm['normals'], sm['indices']
    tex = sm.get('tex')
    return dict(P=P, N=N, F=F, UV=sm.get('uvs'), tex=tex,
                emis_strength=sm['material'].get('emissiveStrength', 1.0))


def _sample(img, uv):
    H, W = img.shape[:2]
    x = np.clip(uv[:, 0] * W - 0.5, 0, W - 1)
    y = np.clip(uv[:, 1] * H - 0.5, 0, H - 1)
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    x1, y1 = np.minimum(x0 + 1, W - 1), np.minimum(y0 + 1, H - 1)
    fx, fy = (x - x0)[:, None], (y - y0)[:, None]
    return (img[y0, x0] * (1 - fx) * (1 - fy) + img[y0, x1] * fx * (1 - fy) + img[y1, x0] * (1 - fx) * fy
            + img[y1, x1] * fx * fy)


class ShadowMap:
    def __init__(self, P, F, ground_y, size=1024):
        L = _n(KEY_DIR)
        f = -L
        r = _n(np.cross(f, [0, 0, 1]) if abs(f[1]) > 0.9 else np.cross(f, [0, 1, 0]))
        u = np.cross(r, f)
        self.basis = np.stack([r, u, f])
        ext = P.max(0) - P.min(0)
        pad = ext.max() * 0.4
        corners = np.array([[x, ground_y, z] for x in (P[:, 0].min() - pad, P[:, 0].max() + pad)
                            for z in (P[:, 2].min() - pad, P[:, 2].max() + pad)])
        allp = np.vstack([P, corners])
        q = allp @ self.basis.T
        self.lo = q[:, :2].min(0)
        self.hi = q[:, :2].max(0)
        self.zoff = q[:, 2].min() - 1.0
        self.size = size
        qp = P @ self.basis.T
        xy = (qp[:, :2] - self.lo) / (self.hi - self.lo) * (size - 1)
        z, _, _ = rasterize(xy, qp[:, 2] - self.zoff, F, size, size, cull=False)
        self.z = z
        self.bias = ext.max() * 0.004

    def lit(self, pts):
        q = pts @ self.basis.T
        xy = (q[:, :2] - self.lo) / (self.hi - self.lo) * (self.size - 1)
        ix = np.clip(np.round(xy[:, 0]).astype(int), 0, self.size - 1)
        iy = np.clip(np.round(xy[:, 1]).astype(int), 0, self.size - 1)
        inside = (xy[:, 0] >= 0) & (xy[:, 0] < self.size) & (xy[:, 1] >= 0) & (xy[:, 1] < self.size)
        d = q[:, 2] - self.zoff
        sh = d > self.z[iy, ix] + self.bias
        # suavizado barato: 4 muestras vecinas
        acc = sh.astype(float)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            jx = np.clip(ix + dx * 2, 0, self.size - 1)
            jy = np.clip(iy + dy * 2, 0, self.size - 1)
            acc += (d > self.z[jy, jx] + self.bias)
        return np.where(inside, 1.0 - acc / 5.0, 1.0)


def grid_spacing(extent):
    e = max(extent, 1e-3)
    s = 10 ** math.floor(math.log10(e / 2))
    if e / s > 12:
        s *= 5 if e / (s * 5) > 2 else 2
    return s


def render_view(scene_data, yaw, pitch, W, H, focus=None, fov=28.0, ss=2):
    d0, shadow, ground_y, spacing = scene_data
    P, N, F = d0['P'], d0['N'], d0['F']
    Ws, Hs = W * ss, H * ss
    fb = focus if focus is not None else (P.min(0), P.max(0))
    target = (fb[0] + fb[1]) / 2
    radius = np.linalg.norm(fb[1] - fb[0]) / 2
    yr, pr = math.radians(yaw), math.radians(pitch)
    d = np.array([math.sin(yr) * math.cos(pr), math.sin(pr), math.cos(yr) * math.cos(pr)])
    t = math.tan(math.radians(fov) / 2)
    dist = radius / math.sin(math.radians(fov) / 2) * 1.1
    eye = target + d * dist
    f = _n(target - eye)
    r = _n(np.cross(f, [0, 1, 0]))
    u = np.cross(r, f)
    V = P - eye
    x, y, z = V @ r, V @ u, V @ f
    aspect = Ws / Hs
    nx, ny = x / (z * t * aspect), y / (z * t)
    if focus is not None:
        fm = np.all((P >= fb[0]) & (P <= fb[1]), axis=1)
    else:
        fm = np.ones(len(P), bool)
    cx, cy = (nx[fm].min() + nx[fm].max()) / 2, (ny[fm].min() + ny[fm].max()) / 2
    sc = 0.86 * 2 / max(nx[fm].max() - nx[fm].min(), (ny[fm].max() - ny[fm].min()), 1e-6)
    nx, ny = (nx - cx) * sc, (ny - cy) * sc
    xy = np.stack([(nx * 0.5 + 0.5) * Ws, (1 - (ny * 0.5 + 0.5)) * Hs], 1)
    zbuf, tri, bary = rasterize(xy, z, F, Ws, Hs)

    # rayos por píxel (para piso y fondo)
    py, px = np.mgrid[0:Hs, 0:Ws]
    ndx = ((px + 0.5) / Ws * 2 - 1) / sc + cx
    ndy = (1 - (py + 0.5) / Hs * 2) / sc + cy
    rays = (ndx[..., None] * t * aspect) * r + (ndy[..., None] * t) * u + f
    rays = rays / np.linalg.norm(rays, axis=-1, keepdims=True)
    vt = 1 - (py / Hs)
    img = BG_BOTTOM * (1 - vt[..., None]) + BG_TOP * vt[..., None]
    img = linear_from(img)
    # piso
    with np.errstate(divide='ignore', invalid='ignore'):
        tg = (ground_y - eye[1]) / rays[..., 1]
    gm = (tg > 0) & np.isfinite(tg) & (tri < 0)
    if gm.any():
        gp = eye + rays[gm] * tg[gm][:, None]
        lit = shadow.lit(gp)
        gx, gz = gp[:, 0] / spacing, gp[:, 2] / spacing
        line = (np.abs(gx - np.round(gx)) < 0.02 * (1 + 0.02 * tg[gm] / spacing)) | \
               (np.abs(gz - np.round(gz)) < 0.02 * (1 + 0.02 * tg[gm] / spacing))
        base = linear_from(GROUND_C) * (0.55 + 0.45 * lit)[:, None]
        base = np.where(line[:, None], base * 0.78, base)
        fade = np.clip(1.0 - tg[gm] / (dist * 3.0), 0, 1)[:, None]
        img[gm] = base * fade + img[gm] * (1 - fade)

    m = tri >= 0
    if m.any():
        tid = tri[m]
        bb = bary[m]
        fi = F[tid]
        # interpolación con corrección de perspectiva
        iz = 1.0 / z[fi]
        w = bb * iz
        w = w / w.sum(1, keepdims=True)
        nrm = (N[fi] * w[..., None]).sum(1)
        nrm = nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
        pos = (P[fi] * w[..., None]).sum(1)
        uv = (d0['UV'][fi] * w[..., None]).sum(1)
        tex = d0['tex']
        col = linear_from(_sample(tex['base'], uv))
        mr = _sample(tex['mr'], uv)
        rough, metal = mr[:, 1], mr[:, 2]
        emis = linear_from(_sample(tex['emis'], uv)) * d0['emis_strength'] if tex['emis'] is not None \
            else np.zeros_like(col)
        view = _n_rows(eye - pos)
        nrm = np.where(((nrm * view).sum(1) < 0)[:, None], -nrm, nrm)
        sh = shadow.lit(pos + nrm * shadow.bias * 1.5)
        img[m] = shade(col, nrm, view, rough, metal, emis, sh)
    img = tonemap(img)
    im = Image.fromarray((np.clip(linear_to_srgb(img), 0, 1) * 255).astype(np.uint8))
    if ss > 1:
        im = im.resize((W, H), Image.LANCZOS)
    return im


def _n_rows(v):
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)


def linear_from(srgb):
    from .common import srgb_to_linear
    return srgb_to_linear(srgb)


def shade(col, nrm, view, rough, metal, emis, shadow):
    out = np.zeros_like(col)
    hemi = 0.5 + 0.5 * nrm[:, 1]
    amb = SKY[None, :] * hemi[:, None] + GROUND_C[None, :] * (1 - hemi[:, None])
    diff_col = col * (1 - metal[:, None] * 0.85)
    out += diff_col * amb * 0.55
    spec_pow = 2.0 / np.maximum(rough ** 4, 1e-4) - 2.0
    spec_pow = np.clip(spec_pow, 2, 2000)
    f0 = 0.04 * (1 - metal[:, None]) + col * metal[:, None]
    for L, inten, use_shadow in ((_n(KEY_DIR), 2.3, True), (_n(FILL_DIR), 0.65, False), (_n(RIM_DIR), 0.85, False)):
        ndl = np.clip(nrm @ L, 0, 1)
        s = shadow if use_shadow else 1.0
        out += diff_col * (ndl * inten * s)[:, None]
        h = _n_rows(view + L)
        ndh = np.clip((nrm * h).sum(1), 0, 1)
        norm = (spec_pow + 8) / (8 * math.pi)
        spec = norm * ndh ** spec_pow * ndl * inten * s * (1 - rough * 0.6)
        out += f0 * spec[:, None]
    out += emis
    return out


def tonemap(x):
    a, b, c, d, e = 2.51, 0.03, 2.43, 0.59, 0.14
    x = x * 0.8
    return np.clip((x * (a * x + b)) / (x * (c * x + d) + e), 0, 1)


def prepare(submeshes, ground_y=None):
    d0 = merge(submeshes)
    P, F = d0['P'], d0['F']
    gy = P[:, 1].min() if ground_y is None else ground_y
    shadow = ShadowMap(P, F, gy)
    ext = (P.max(0) - P.min(0)).max()
    return (d0, shadow, gy, grid_spacing(ext))


_FONT_CANDIDATES = [
    'arial.ttf', 'segoeui.ttf',                                   # Windows
    '/System/Library/Fonts/Supplemental/Arial.ttf', '/Library/Fonts/Arial.ttf',
    '/System/Library/Fonts/Helvetica.ttc',                       # macOS
    'DejaVuSans.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    '/usr/share/fonts/TTF/DejaVuSans.ttf',                       # Linux
]
_FONT_CACHE = {}


def _font(size):
    if size in _FONT_CACHE:
        return _FONT_CACHE[size]
    f = None
    for cand in _FONT_CANDIDATES:
        try:
            f = ImageFont.truetype(cand, size)
            break
        except OSError:
            continue
    _FONT_CACHE[size] = f
    return f


def _text(dr, xy, text, size, fill):
    f = _font(size)
    if f is None:
        import unicodedata
        text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode()
        try:
            f = ImageFont.load_default(size=size)
        except TypeError:
            f = ImageFont.load_default()
    dr.text(xy, text, fill=fill, font=f)
    return dr.textlength(text, font=f)


def contact_sheet(tiles, cols, title, footer, tile_w, tile_h):
    rows = math.ceil(len(tiles) / cols)
    head, foot = 44, 36
    sheet = Image.new('RGB', (cols * tile_w, rows * tile_h + head + foot), (30, 32, 36))
    dr = ImageDraw.Draw(sheet)
    _text(dr, (12, 10), title, 22, (235, 235, 235))
    for i, (label, im) in enumerate(tiles):
        x, y = (i % cols) * tile_w, head + (i // cols) * tile_h
        sheet.paste(im, (x, y))
        tmp = Image.new('RGB', (10, 10))
        tw = _text(ImageDraw.Draw(tmp), (0, 0), label, 18, (0, 0, 0))
        dr.rectangle([x + 6, y + 6, x + 18 + tw, y + 32], fill=(20, 22, 26))
        _text(dr, (x + 12, y + 9), label, 18, (240, 240, 240))
    _text(dr, (12, rows * tile_h + head + 8), footer, 16, (200, 200, 200))
    return sheet
