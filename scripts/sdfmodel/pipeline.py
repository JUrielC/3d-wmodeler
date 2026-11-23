"""Tubería completa: especificación -> malla -> materiales -> GLB -> hoja de revisión."""
import json
import re
import time
from pathlib import Path

import numpy as np

from . import mesher, render
from .common import BuildError, log, warn
from .gltf import write_glb
from .scene import build_scene
from .shading import parse_materials, resolve_materials

TOP_KEYS = {'id', 'name', 'type', 'materials', 'parts', 'groups', 'humanoid', 'triangles', 'resolution',
            'pivot', 'expect', 'seed', 'comment', 'notes', 'shading', 'texture'}
QUALITY = {'draft': dict(res=100, tri_scale=0.5), 'final': dict(res=190, tri_scale=1.0)}


def load_spec(path):
    path = Path(path)
    if not path.exists():
        raise BuildError(f'no existe la especificación {path}')
    try:
        spec = json.loads(path.read_text(encoding='utf-8'))
    except json.JSONDecodeError as e:
        raise BuildError(f'{path.name} no es JSON válido: línea {e.lineno}, columna {e.colno}: {e.msg}')
    unknown = set(spec) - TOP_KEYS
    if unknown:
        raise BuildError(f'campos desconocidos en la raíz: {sorted(unknown)}. Revisa references/spec.md')
    sid = spec.get('id')
    if not sid or not re.fullmatch(r'[a-z0-9_]+', str(sid)):
        raise BuildError('"id" es obligatorio y solo admite minúsculas, números y "_" (ej. "barril_oxidado")')
    spec.setdefault('type', 'prop')
    if spec['type'] not in ('prop', 'humanoid'):
        raise BuildError('"type" debe ser "prop" (objetos, armas, criaturas armadas a mano) o "humanoid"')
    return spec


def build(spec, quality, out_glb, work_dir, preview=True):
    t0 = time.time()
    q = QUALITY[quality]
    draft = quality == 'draft'
    work_dir.mkdir(parents=True, exist_ok=True)

    skeleton = None
    hum = None
    part_dicts = list(spec.get('parts', []))
    groups_cfg = dict(spec.get('groups', {}))
    mats_spec = dict(spec.get('materials', {}))
    if spec['type'] == 'humanoid':
        from .humanoid import Humanoid
        hum = Humanoid(spec.get('humanoid', {}), mats_spec)
        part_dicts = hum.parts() + [hum.attach(p, i) for i, p in enumerate(part_dicts)]
        for g, cfg in hum.groups().items():
            groups_cfg.setdefault(g, cfg)
        mats_spec = hum.materials()
        skeleton = hum.skeleton
    elif not part_dicts:
        raise BuildError('"parts" está vacío: un prop necesita al menos una parte')

    materials = parse_materials(mats_spec)
    bones = skeleton['names'] if skeleton else None
    scene = build_scene(part_dicts, groups_cfg, materials, bones)

    lo, hi = scene.bbox()
    extent = float((hi - lo).max())
    res_final = int(spec.get('resolution', q['res'] if not draft else QUALITY['final']['res']))
    res = min(res_final, q['res']) if draft else res_final
    base_voxel = extent / res
    tri_default = 16000 if hum else 8000
    tri_budget = int(spec.get('triangles', tri_default) * q['tri_scale'])
    tex_default = (2048 if hum else 1024) if not draft else (1024 if hum else 512)
    tex_size = int(spec.get('texture', tex_default * (1 if not draft else 1)))
    if draft:
        tex_size = min(tex_size, tex_default)
    if tex_size not in (256, 512, 1024, 2048, 4096):
        raise BuildError('"texture" debe ser 256, 512, 1024, 2048 o 4096')
    log(f'modelo "{spec["id"]}" ({spec["type"]}): {len(scene.parts)} partes, tamaño '
        f'{(hi - lo)[0]:.3f} x {(hi - lo)[1]:.3f} x {(hi - lo)[2]:.3f} m, presupuesto {tri_budget} triángulos, '
        f'textura {tex_size}px')

    shading = spec.get('shading', 'auto')
    if shading not in ('auto', 'smooth', 'hard'):
        raise BuildError('"shading" debe ser "auto", "smooth" o "hard"')
    organic = bool(hum) or shading == 'smooth'
    crease = {'auto': 55.0 if hum else 38.0, 'hard': 25.0, 'smooth': 180.0}[shading]
    trust = 22.0 if organic else 12.0

    meshes = mesher.mesh_groups(scene, base_voxel, tri_budget, draft)

    warnings = []
    default_mat = next(iter(materials))
    ao_step = float(np.clip(extent * 0.012, 0.002, 0.05))
    allV, allN, allF, allG = [], [], [], []
    off = 0
    meta = []
    for gi, gm in enumerate(meshes):
        g, V, Fc = gm['group'], gm['verts'], gm['faces']
        h = gm['voxel'] * 0.6
        tol = gm['voxel'] * 0.75
        if organic:
            V = mesher.project(g.sdf, V, h)
        _, owner_v, nearest_v = resolve_materials(g, V, default_mat, tol)
        n_comp, labels = mesher.components(len(V), Fc)
        if n_comp > 1:
            flab = labels[Fc[:, 0]]
            counts = np.bincount(flab, minlength=n_comp)
            main = counts.argmax()
            for c in range(n_comp):
                if c == main:
                    continue
                vids = np.unique(Fc[flab == c])
                own = np.bincount(nearest_v[vids], minlength=len(g.parts)).argmax()
                op = g.parts[own]
                if op.template or op.mirror is not None or op.repeated:
                    continue
                warnings.append(f'grupo "{g.name}": "{op.name}" quedó como pieza separada '
                                f'(no toca al resto). Si debería estar unida, acércala o súbele "blend".')
        final_voxel = g.voxel or extent / res_final
        for p in g.parts:
            mf = p.min_feature()
            if p.template:
                continue
            if mf is not None and p.op == 'union' and mf < final_voxel * 0.8:
                warnings.append(f'"{p.name}" mide {mf * 2000:.1f} mm de grosor y el detalle del grupo "{g.name}" '
                                f'es {final_voxel * 1000:.1f} mm: puede verse deforme o desaparecer. Engrósala o '
                                'muévela a un grupo con "voxel" menor.')
        nrm = mesher.sdf_normals(g.sdf, V, h)
        if shading != 'smooth':
            V, Fc, nrm, _ = mesher.crease_normals(V, Fc, nrm, crease_deg=crease, trust_deg=trust)
        allV.append(V)
        allN.append(nrm)
        allF.append(Fc + off)
        allG.append(np.full(len(V), gi))
        off += len(V)
        meta.append(dict(group=g, voxel=gm['voxel'], tol=tol))
    V = np.vstack(allV)
    N = np.vstack(allN)
    F = np.vstack(allF)
    G = np.concatenate(allG)

    log('desenvolviendo UVs')
    gscale = [max(1.0, m['group'].priority) ** 0.5 for m in meta]
    vmap, F, uvs = _unwrap(V, F, G, gscale)
    V, N, G = V[vmap], N[vmap], G[vmap]
    F = F.reshape(-1, 3)
    # normales nulas (gradiente indefinido en algún punto): usar la normal de las caras vecinas
    ln = np.linalg.norm(N, axis=1)
    bad = ~(ln > 0.5)
    if bad.any():
        fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
        acc = np.zeros_like(V)
        for k in range(3):
            np.add.at(acc, F[:, k], fn)
        N[bad] = acc[bad]
        ln = np.linalg.norm(N, axis=1)
        N[ln < 1e-12] = [0.0, 1.0, 0.0]
    N = N / np.linalg.norm(N, axis=1, keepdims=True)
    from .bake import bake, to_png_bytes
    tex = bake(scene, meta, V, N, F, uvs, G[F[:, 0]], materials, default_mat, extent, ao_step, tex_size,
               seed=int(spec.get('seed', 0)))
    for p in scene.parts:
        if p.op == 'union' and id(p) not in tex['seen'] and not p.template:
            warnings.append(f'"{p.name}" no se ve: quedó enterrada dentro de otra parte o la borró una resta.')

    # pivote
    pivot = spec.get('pivot', 'bottom' if not hum else 'none')
    offset = np.zeros(3)
    if pivot == 'bottom':
        mn, mx = V.min(0), V.max(0)
        offset = -np.array([(mn[0] + mx[0]) / 2, mn[1], (mn[2] + mx[2]) / 2])
    elif pivot == 'center':
        offset = -(V.min(0) + V.max(0)) / 2
    elif pivot != 'none':
        raise BuildError('"pivot" debe ser "bottom", "center" o "none"')
    V = V + offset

    emis_strength = max([m.emissive_strength for m in materials.values() if m.emissive is not None] or [1.0])
    sm = dict(material=dict(name=spec['id'], roughness=1.0, metalness=1.0, emissive=None,
                            emissiveStrength=emis_strength),
              positions=V, normals=N, uvs=uvs, indices=F, vgroup=np.array([meta[i]['group'].name for i in G]),
              tex=tex)
    submeshes = [sm]

    anims = None
    if hum:
        hum.bind(submeshes, scene, offset)
        anims = hum.animations()

    warnings = dedupe(warnings)
    size = V.max(0) - V.min(0)
    exp = spec.get('expect') or {}
    for k, axis in (('width', 0), ('height', 1), ('depth', 2)):
        if k in exp:
            want = float(exp[k])
            if abs(size[axis] - want) > 0.08 * want:
                warnings.append(f'{k} esperado {want:.3f} m pero el modelo mide {size[axis]:.3f} m.')

    out_glb.parent.mkdir(parents=True, exist_ok=True)
    pngs = {'base': to_png_bytes(tex['base']), 'mr': to_png_bytes(tex['mr']),
            'emis': to_png_bytes(tex['emis']) if tex['emis'] is not None else None}
    nbytes = write_glb(out_glb, spec['id'], submeshes, skeleton=skeleton if hum else None, animations=anims,
                       extras={'generator': 'modelador-3d', 'name': spec.get('name', spec['id'])}, textures=pngs)
    from PIL import Image
    Image.fromarray((np.clip(tex['base'], 0, 1) * 255).astype(np.uint8)).save(work_dir / 'textura_color.png')
    tris = int(len(F))
    stats = dict(id=spec['id'], name=spec.get('name', spec['id']), type=spec['type'], quality=quality,
                 glb=str(out_glb), bytes=nbytes, triangles=tris, vertices=int(len(V)), texture=tex_size,
                 size_m=[round(float(x), 4) for x in size],
                 materials=sorted(materials),
                 groups={gm['group'].name: dict(voxel_mm=round(gm['voxel'] * 1000, 2),
                                                triangles=int(len(gm['faces']))) for gm in meshes},
                 animations=[a['name'] for a in anims] if anims else [],
                 bones=len(skeleton['names']) if hum else 0,
                 warnings=warnings, seconds=round(time.time() - t0, 1))
    (work_dir / 'stats.json').write_text(json.dumps(stats, indent=2, ensure_ascii=False), encoding='utf-8')
    log(f'GLB escrito: {out_glb} ({nbytes / 1024:.0f} KB, {tris} triángulos)')

    if preview:
        sheet = make_sheet(spec, submeshes, hum, stats)
        sheet_path = work_dir / 'preview.png'
        sheet.save(sheet_path)
        stats['preview'] = str(sheet_path)
        (work_dir / 'stats.json').write_text(json.dumps(stats, indent=2, ensure_ascii=False), encoding='utf-8')
        log(f'hoja de revisión: {sheet_path}')
    for w in warnings:
        warn(w)
    return stats


def _unwrap(V, F, G, gscale):
    from .bake import unwrap
    return unwrap(V, F, G, gscale)


def dedupe(warnings, limit=15):
    """Agrupa avisos repetidos (copias de array/radial/espejo) y limita la lista."""
    import re as _re
    seen, order = {}, []
    for w in warnings:
        key = _re.sub(r'([#@])\d+', r'\1n', w)
        if key not in seen:
            seen[key] = 0
            order.append(key)
        seen[key] += 1
    out = [k + (f' (x{seen[k]})' if seen[k] > 1 else '') for k in order]
    if len(out) > limit:
        out = out[:limit] + [f'... y {len(out) - limit} avisos más del mismo tipo; corrige los primeros y vuelve a construir.']
    return out


def make_sheet(spec, submeshes, hum, stats, tile=(480, 520)):
    W, H = tile
    tiles = []
    data = render.prepare(submeshes)
    P = data[0]['P']
    views = [('Frente', 0, 8), ('Tres cuartos', 40, 14), ('Perfil', 90, 6), ('Espalda', 180, 10)]
    if hum:
        head_lo, head_hi = hum.head_focus(P)
        views += [('Rostro', 0, 4, (head_lo, head_hi)), ('Rostro 3/4', 35, 6, (head_lo, head_hi))]
    else:
        size = P.max(0) - P.min(0)
        if size[2] > 1.4 * size[0]:   # objeto largo hacia Z (armas, vehículos): vistas de lado
            views = [('Lado derecho', -90, 6), ('Tres cuartos', -40, 16), ('Lado izquierdo', 90, 6),
                     ('Tres cuartos trasero', 140, 18), ('Arriba', -90, 62), ('Frente', 0, 10)]
        else:
            views += [('Arriba', 30, 55), ('Detalle 3/4', -140, 25)]
    for v in views:
        focus = v[3] if len(v) > 3 else None
        log(f'render: {v[0]}')
        tiles.append((v[0], render.render_view(data, v[1], v[2], W, H, focus=focus)))
    if hum:
        for label, pose_name, t, yaw in (('Caminar', 'walk', 0.25, 70), ('Correr + flexión', 'run', 0.30, 60),
                                         ('Apuntar (aim)', 'aim', 0.0, 50), ('Muerte (death)', 'death', 1.0, 75)):
            posed = hum.posed_submeshes(submeshes, pose_name, t)
            pdata = render.prepare(posed, ground_y=data[2])
            log(f'render: {label}')
            tiles.append((label, render.render_view(pdata, yaw, 10, W, H)))
    s = stats
    title = (f'{s["name"]}  ·  {s["triangles"]} triángulos  ·  {s["size_m"][0]:.2f} x {s["size_m"][1]:.2f} x '
             f'{s["size_m"][2]:.2f} m  ·  {s["bytes"] / 1024:.0f} KB  ·  {s["quality"]}')
    footer = f'cuadrícula del piso: {data[3] * 100:g} cm   ·   avisos: {len(s["warnings"])} (ver stats.json)'
    return render.contact_sheet(tiles, 4, title, footer, W, H)
