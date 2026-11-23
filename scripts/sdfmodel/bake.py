"""Desenvuelve UVs (xatlas) y hornea texturas desde el SDF: color, rugosidad/metal y emisión.

Hornear en textura (en lugar de color por vértice) da bordes de material nítidos, patrones finos
(camuflaje, vetas, iris) y oclusión ambiental sin "cuñas", sin importar cuántos triángulos tenga la malla.
"""
import numpy as np

from .common import log, srgb_to_linear
from .mesher import sdf_normals
from .render import rasterize
from .shading import ambient_occlusion, resolve_materials, vertex_colors


def unwrap(verts, faces, group_ids, group_scale):
    """UVs para la malla completa. group_scale da más resolución de textura a grupos importantes."""
    import xatlas
    P = verts.copy()
    for gi, s in enumerate(group_scale):
        sel = group_ids == gi
        if sel.any() and s != 1.0:
            c = P[sel].mean(0)
            P[sel] = (P[sel] - c) * s + c
    atlas = xatlas.Atlas()
    atlas.add_mesh(P.astype(np.float32), faces.astype(np.uint32))
    co = xatlas.ChartOptions()
    co.max_iterations = 2
    po = xatlas.PackOptions()
    po.padding = 4
    po.bilinear = True
    po.blockAlign = True
    po.resolution = 0
    atlas.generate(co, po)
    vmap, idx, uvs = atlas[0]
    return vmap.astype(np.int64), idx.astype(np.int64), uvs.astype(np.float64)


def dilate(img, mask, iters=None):
    """Rellena los texeles vacíos con el color del texel útil más cercano (evita costuras con mipmaps)."""
    from scipy.ndimage import distance_transform_edt
    if mask.all() or not mask.any():
        return img
    _, (iy, ix) = distance_transform_edt(~mask, return_indices=True)
    return img[iy, ix]


def bake(scene, groups_meta, verts, normals, faces, uvs, face_group, materials, default_mat, extent, ao_step,
         size, seed=0):
    """Devuelve dict con imágenes (float 0..1): base (sRGB), mr (R=1, G=rugosidad, B=metal), emis (sRGB o None)
    y la lista de partes que se vieron (para avisos)."""
    W = H = size
    xy = uvs * np.array([W, H])       # glTF: (0,0) es la esquina superior izquierda de la imagen
    depth = np.ones(len(xy))
    _, tri, bary = rasterize(xy, depth, faces, W, H, cull=False)
    mask = tri >= 0
    log(f'  horneando textura {W}x{H} ({mask.sum()} texeles útiles)')
    tid = tri[mask]
    bb = bary[mask]
    fi = faces[tid]
    pos = (verts[fi] * bb[..., None]).sum(1)
    nrm = (normals[fi] * bb[..., None]).sum(1)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
    gids = face_group[tid]
    # los texeles caen sobre la cuerda de triángulos planos: se llevan a la superficie real del SDF de su grupo
    voxel_of0 = np.array([m['voxel'] for m in groups_meta])
    for gi, meta in enumerate(groups_meta):
        sel = np.nonzero(gids == gi)[0]
        if len(sel):
            lim = voxel_of0[gi] * 6.0
            for _ in range(2):
                dd = meta['group'].sdf(pos[sel])
                pos[sel] -= nrm[sel] * np.clip(dd, -lim, lim)[:, None]
    # oclusión ambiental: se calcula en 1 de cada 4 texeles y el resto se interpola solo entre muestras del
    # mismo triángulo (así no se mezcla con islas vecinas del atlas); lo que no tenga muestras se calcula directo
    ys, xs = np.nonzero(mask)
    voxel_of = np.array([m['voxel'] for m in groups_meta])
    sub = (ys % 2 == 0) & (xs % 2 == 0)
    ao_img = np.full((H, W), np.nan)

    def true_normals(idx):
        out = nrm[idx].copy()
        for gi, meta in enumerate(groups_meta):
            s2 = gids[idx] == gi
            if s2.any():
                tn = sdf_normals(meta['group'].sdf, pos[idx][s2], meta['voxel'] * 0.5)
                ok = (tn * out[s2]).sum(1) > 0.0   # descarta gradientes raros (aristas internas)
                out[np.nonzero(s2)[0][ok]] = tn[ok]
        return out
    sub_idx = np.nonzero(sub)[0]
    n_sub = true_normals(sub_idx)
    ao_sub = ambient_occlusion(scene.sdf, pos[sub] + n_sub * voxel_of[gids[sub]][:, None] * 0.3, n_sub, ao_step)
    ao_img[ys[sub], xs[sub]] = ao_sub
    acc = np.zeros(len(ys))
    wsum = np.zeros(len(ys))
    y0, x0 = ys - ys % 2, xs - xs % 2
    for dy in (0, 2):
        for dx in (0, 2):
            yy, xx = np.minimum(y0 + dy, H - 1), np.minimum(x0 + dx, W - 1)
            v = ao_img[yy, xx]
            same = (tri[yy, xx] == tri[ys, xs]) & np.isfinite(v)
            wy = 1 - np.abs(ys - yy) / 2.0
            wx = 1 - np.abs(xs - xx) / 2.0
            w = np.where(same, np.maximum(wy, 0) * np.maximum(wx, 0) + 1e-3, 0)
            acc += np.where(same, v, 0) * w
            wsum += w
    ao_full = np.where(wsum > 0, acc / np.maximum(wsum, 1e-9), np.nan)
    miss = ~np.isfinite(ao_full)
    if miss.any():
        mi = np.nonzero(miss)[0]
        n_m = true_normals(mi)
        ao_full[miss] = ambient_occlusion(scene.sdf, pos[miss] + n_m * voxel_of[gids[miss]][:, None] * 0.3,
                                          n_m, ao_step)
    base = np.zeros((mask.sum(), 3))
    rough = np.zeros(mask.sum())
    metal = np.zeros(mask.sum())
    emis = np.zeros((mask.sum(), 3))
    any_emis = False
    seen = set()
    for gi, meta in enumerate(groups_meta):
        sel = np.nonzero(gids == gi)[0]
        if len(sel) == 0:
            continue
        g = meta['group']
        P = pos[sel]
        N = nrm[sel]
        names, owner, nearest = resolve_materials(g, P, default_mat, meta['tol'])
        for i in np.unique(owner):
            seen.add(id(g.parts[i]))
        ao = ao_full[sel]
        for mname in np.unique(names):
            ms = names == mname
            mat = materials[mname]
            pts = P[ms]
            if mat.pattern and mat.pattern.get('type') == 'eye':
                pts = np.empty_like(pts)
                own = owner[ms]
                for i in np.unique(own):
                    s2 = own == i
                    pts[s2] = g.parts[i].local_nearest(P[ms][s2])
            lin = vertex_colors(mat, pts, ao[ms], extent, seed=seed)
            idx = sel[ms]
            base[idx] = lin
            rough[idx] = mat.roughness
            metal[idx] = mat.metalness
            if mat.emissive is not None:
                any_emis = True
                emis[idx] = srgb_to_linear(mat.emissive)
    from .common import linear_to_srgb
    img = np.zeros((H, W, 3))
    img[mask] = linear_to_srgb(base)
    img = dilate(img, mask, 16)
    mr = np.zeros((H, W, 3))
    mr[..., 0] = 1.0
    mr[mask, 1] = rough
    mr[mask, 2] = metal
    mr = dilate(mr, mask, 16)
    em = None
    if any_emis:
        em = np.zeros((H, W, 3))
        em[mask] = linear_to_srgb(emis)
        em = dilate(em, mask, 16)
    return dict(base=img, mr=mr, emis=em, seen=seen)


def to_png_bytes(img):
    import io
    from PIL import Image
    im = Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8))
    buf = io.BytesIO()
    im.save(buf, format='PNG', compress_level=6)
    return buf.getvalue()
