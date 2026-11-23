"""SDF -> malla: muestreo en rejilla, marching cubes, simplificación y limpieza."""
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from skimage.measure import marching_cubes

from .common import BuildError, log, warn

MAX_CELLS = 14_000_000


def _eval_points(group, lo, voxel, ii, jj, kk, bound=False):
    out = np.empty(len(ii), dtype=np.float32)
    step = 1_500_000
    for s in range(0, len(ii), step):
        e = s + step
        pts = np.stack([lo[0] + ii[s:e] * voxel, lo[1] + jj[s:e] * voxel, lo[2] + kk[s:e] * voxel], 1)
        out[s:e] = group.sdf(pts, bound=bound)
    return out


def sample_grid(group, voxel, pad=3, coarse=4):
    """Muestrea el SDF en una rejilla. Primero en una rejilla gruesa (1 de cada `coarse` celdas por eje) y
    luego solo cerca de la superficie a resolución completa: mucho más rápido y con el mismo resultado."""
    from scipy.ndimage import map_coordinates
    lo, hi = group.bbox()
    lo = lo - pad * voxel
    hi = hi + pad * voxel
    dims = np.ceil((hi - lo) / voxel).astype(int) + 1
    cells = int(np.prod(dims))
    if cells > MAX_CELLS:
        f = (cells / MAX_CELLS) ** (1 / 3)
        voxel *= f
        dims = np.ceil((hi - lo) / voxel).astype(int) + 1
        warn(f'grupo "{group.name}": la rejilla era demasiado grande, se bajó el detalle a voxel={voxel * 1000:.1f} mm. '
             'Si necesitas más detalle en una zona pequeña, muévela a su propio grupo con "voxel" menor.')
    nx, ny, nz = dims
    cd = (dims - 1) // coarse + 2
    ci, cj, ck = np.meshgrid(np.arange(cd[0]) * coarse, np.arange(cd[1]) * coarse, np.arange(cd[2]) * coarse,
                             indexing='ij')
    cvol = _eval_points(group, lo, voxel, ci.ravel(), cj.ravel(), ck.ravel(), bound=True).reshape(cd)
    gi, gj, gk = np.meshgrid(np.arange(nx) / coarse, np.arange(ny) / coarse, np.arange(nz) / coarse, indexing='ij')
    vol = map_coordinates(cvol, [gi, gj, gk], order=1, mode='nearest').astype(np.float32)
    del gi, gj, gk
    band = np.abs(vol) < 2.0 * coarse * voxel
    ii, jj, kk = np.nonzero(band)
    vol[ii, jj, kk] = _eval_points(group, lo, voxel, ii, jj, kk)
    # borde siempre "afuera" para que la malla quede cerrada
    vol[0, :, :] = vol[-1, :, :] = voxel
    vol[:, 0, :] = vol[:, -1, :] = voxel
    vol[:, :, 0] = vol[:, :, -1] = voxel
    return vol, lo, voxel


def polygonize(group, voxel):
    vol, origin, voxel = sample_grid(group, voxel)
    if vol.min() > 0:
        raise BuildError(f'grupo "{group.name}": no quedó ningún volumen (¿todo se restó o las partes son '
                         'demasiado delgadas para la resolución?)')
    verts, faces, _, _ = marching_cubes(vol, level=0.0, spacing=(voxel, voxel, voxel),
                                        gradient_direction='ascent', allow_degenerate=False)
    verts = verts.astype(np.float64) + origin
    return verts, faces.astype(np.int64), voxel


def clean(verts, faces):
    a, b, c = verts[faces[:, 0]], verts[faces[:, 1]], verts[faces[:, 2]]
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1)
    keep = (area > 1e-14) & (faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])
    faces = faces[keep]
    used = np.unique(faces)
    remap = -np.ones(len(verts), dtype=np.int64)
    remap[used] = np.arange(len(used))
    return verts[used], remap[faces]


def simplify(verts, faces, target, preserve_border=False):
    """Simplificación cuádrica (pyfqmr). Con preserve_border los bordes abiertos no se mueven,
    así las piezas de distinto material siguen encajando sin grietas."""
    if len(faces) <= target:
        return verts, faces
    import pyfqmr
    s = pyfqmr.Simplify()
    s.setMesh(verts.astype(np.float64), faces.astype(np.int32))
    s.simplify_mesh(target_count=int(target), aggressiveness=3, preserve_border=preserve_border, verbose=False,
                    max_iterations=150)
    v, f, _ = s.getMesh()
    return clean(np.asarray(v, dtype=np.float64), np.asarray(f, dtype=np.int64))


def components(nverts, faces):
    i = np.concatenate([faces[:, 0], faces[:, 1], faces[:, 2]])
    j = np.concatenate([faces[:, 1], faces[:, 2], faces[:, 0]])
    g = coo_matrix((np.ones(len(i)), (i, j)), shape=(nverts, nverts))
    n, labels = connected_components(g, directed=False)
    return n, labels


def drop_specks(verts, faces, min_faces=24):
    n, labels = components(len(verts), faces)
    if n <= 1:
        return verts, faces, 0
    flab = labels[faces[:, 0]]
    counts = np.bincount(flab, minlength=n)
    keep = counts[flab] >= min_faces
    dropped = int((counts < min_faces).sum())
    if keep.all():
        return verts, faces, 0
    v, f = clean(verts, faces[keep])
    return v, f, dropped


def sdf_normals(scene_sdf, pts, h):
    e = np.eye(3) * h
    g = np.stack([scene_sdf(pts + e[k]) - scene_sdf(pts - e[k]) for k in range(3)], 1)
    n = np.linalg.norm(g, axis=1, keepdims=True)
    return g / np.maximum(n, 1e-12)


def project(sdf, pts, h, iters=2):
    """Lleva puntos a la superficie exacta (paso de Newton sobre el SDF)."""
    p = pts.copy()
    for _ in range(iters):
        d = sdf(p)
        n = sdf_normals(sdf, p, h)
        p = p - n * np.clip(d, -4 * h, 4 * h)[:, None]
    return p


def face_normals(verts, faces):
    a, b, c = verts[faces[:, 0]], verts[faces[:, 1]], verts[faces[:, 2]]
    n = np.cross(b - a, c - a)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def area(verts, faces):
    a, b, c = verts[faces[:, 0]], verts[faces[:, 1]], verts[faces[:, 2]]
    return 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1).sum()


def signed_volume(verts, faces):
    a, b, c = verts[faces[:, 0]], verts[faces[:, 1]], verts[faces[:, 2]]
    return float(np.einsum('ij,ij->i', a, np.cross(b, c)).sum() / 6.0)


def mesh_groups(scene, base_voxel, tri_budget, draft):
    """Devuelve lista de dicts {group, verts, faces, voxel}."""
    raw = []
    for g in scene.groups:
        if g.voxel:
            voxel = float(g.voxel) * (1.7 if draft else 1.0)
        else:
            voxel = base_voxel
        log(f'grupo "{g.name}": {len(g.parts)} partes, voxel {voxel * 1000:.1f} mm')
        v, f, voxel = polygonize(g, voxel)
        v, f, dropped = drop_specks(v, f)
        if dropped:
            log(f'  se quitaron {dropped} motas sueltas de "{g.name}"')
        if signed_volume(v, f) < 0:
            f = f[:, ::-1]
        raw.append(dict(group=g, verts=v, faces=f, voxel=voxel, area=area(v, f)))
    weights = np.array([r['area'] * r['group'].priority for r in raw])
    weights = weights / weights.sum()
    for r, w in zip(raw, weights):
        r['target'] = max(300, int(tri_budget * w))
        before = len(r['faces'])
        r['verts'], r['faces'] = simplify(r['verts'], r['faces'], r['target'])
        log(f'  "{r["group"].name}": {before} triángulos de marching cubes -> {len(r["faces"])}')
    return raw


def refine(verts, faces, values, min_len, threshold, max_new):
    """Divide aristas interiores largas cuyos extremos tienen sombreado muy distinto.
    Evita las 'cuñas' de color que aparecen cuando un triángulo grande une un rincón oscuro
    con una zona clara. No toca aristas de borde (así no se abren grietas entre materiales)."""
    E = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    Es = np.sort(E, axis=1)
    uniq, inv, counts = np.unique(Es, axis=0, return_inverse=True, return_counts=True)
    inv = inv.reshape(-1)
    length = np.linalg.norm(verts[uniq[:, 0]] - verts[uniq[:, 1]], axis=1)
    diff = np.abs(values[uniq[:, 0]] - values[uniq[:, 1]])
    if values.ndim > 1:
        diff = diff.max(1)
    flag = (counts == 2) & (length > min_len) & (diff > threshold)
    idx = np.nonzero(flag)[0]
    if len(idx) == 0:
        return verts, faces, 0
    if len(idx) > max_new:
        idx = idx[np.argsort(-(diff[idx] * length[idx]))[:max_new]]
        flag[:] = False
        flag[idx] = True
    mid = -np.ones(len(uniq), dtype=np.int64)
    mid[idx] = len(verts) + np.arange(len(idx))
    newv = (verts[uniq[idx, 0]] + verts[uniq[idx, 1]]) / 2
    nf = len(faces)
    m01, m12, m20 = mid[inv[:nf]], mid[inv[nf:2 * nf]], mid[inv[2 * nf:]]
    a, b, c = faces[:, 0], faces[:, 1], faces[:, 2]
    out = []
    k = (m01 >= 0).astype(int) + (m12 >= 0) + (m20 >= 0)
    s0 = k == 0
    out.append(faces[s0])
    s3 = k == 3
    if s3.any():
        A, B, C, x, y, z = a[s3], b[s3], c[s3], m01[s3], m12[s3], m20[s3]
        out += [np.stack(t, 1) for t in ((A, x, z), (x, B, y), (z, y, C), (x, y, z))]
    # una arista partida: dos triángulos
    for (p, q, r, mm) in ((a, b, c, m01), (b, c, a, m12), (c, a, b, m20)):
        sel = (k == 1) & (mm >= 0)
        if sel.any():
            out += [np.stack((p[sel], mm[sel], r[sel]), 1), np.stack((mm[sel], q[sel], r[sel]), 1)]
    # dos aristas partidas: tres triángulos
    for (p, q, r, mpq, mqr) in ((a, b, c, m01, m12), (b, c, a, m12, m20), (c, a, b, m20, m01)):
        sel = (k == 2) & (mpq >= 0) & (mqr >= 0)
        if sel.any():
            P, Q, R, X, Y = p[sel], q[sel], r[sel], mpq[sel], mqr[sel]
            out += [np.stack((P, X, R), 1), np.stack((X, Q, Y), 1), np.stack((X, Y, R), 1)]
    return np.vstack([verts, newv]), np.vstack(out), len(idx)


def crease_normals(verts, faces, sdf_n, crease_deg=40.0, trust_deg=22.0):
    """Normales por esquina: usa la normal del SDF donde la superficie es curva y suave, y normales
    de cara promediadas (con ángulo de quiebre) en aristas duras. Duplica vértices donde hace falta.
    Devuelve (verts, faces, normals, remap) con remap = índice del vértice original."""
    # la simplificación a veces voltea triángulos: se reorientan según la normal del SDF
    fsn = sdf_n[faces].sum(1)
    flip = (np.cross(verts[faces[:, 1]] - verts[faces[:, 0]], verts[faces[:, 2]] - verts[faces[:, 0]]) * fsn).sum(1) < 0
    if flip.any():
        faces = faces.copy()
        faces[flip] = faces[flip][:, ::-1]
    fn = face_normals(verts, faces)
    a, b, c = verts[faces[:, 0]], verts[faces[:, 1]], verts[faces[:, 2]]
    fa = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    nf = len(faces)
    corner_v = faces.reshape(-1)
    corner_f = np.repeat(np.arange(nf), 3)
    order = np.argsort(corner_v, kind='stable')
    cv, cf = corner_v[order], corner_f[order]
    nc = len(cv)
    starts = np.searchsorted(cv, cv, side='left')
    sizes = np.searchsorted(cv, cv, side='right') - starts
    # todas las parejas (esquina i, esquina j) que comparten vértice
    rep_i = np.repeat(np.arange(nc), sizes)
    offs = np.arange(len(rep_i)) - np.repeat(np.cumsum(sizes) - sizes, sizes)
    rep_j = starts[rep_i] + offs
    Ni, Nj = fn[cf[rep_i]], fn[cf[rep_j]]
    ok = (Ni * Nj).sum(1) >= np.cos(np.radians(crease_deg))
    contrib = Nj * fa[cf[rep_j]][:, None] * ok[:, None]
    avg = np.zeros((nc, 3))
    np.add.at(avg, rep_i, contrib)
    avg /= np.maximum(np.linalg.norm(avg, axis=1, keepdims=True), 1e-12)
    sn = sdf_n[cv]
    use_sdf = (fn[cf] * sn).sum(1) >= np.cos(np.radians(trust_deg))
    res = np.where(use_sdf[:, None], sn, avg)
    corner_n = np.zeros((nc, 3))
    corner_n[order] = res
    q = np.round(corner_n * 512).astype(np.int64)
    key = np.concatenate([corner_v[:, None], q], 1)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inv = inv.reshape(-1)
    remap = corner_v[first]
    new_n = corner_n[first]
    new_n /= np.maximum(np.linalg.norm(new_n, axis=1, keepdims=True), 1e-12)
    return verts[remap], inv.reshape(nf, 3), new_n, remap
