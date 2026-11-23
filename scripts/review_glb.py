"""Hoja de revisión para CUALQUIER .glb/.gltf (por ejemplo uno de Meshy, Tripo, Hunyuan3D o Sketchfab).

Renderiza 6 vistas con piso y cuadrícula de escala y reporta triángulos, medidas, huesos y animaciones.
No modifica el archivo.

Uso:
  PY review_glb.py ruta/al/modelo.glb [--out work/revision/modelo.png]
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sdfmodel import render  # noqa: E402
from sdfmodel.common import WORK_ROOT, die  # noqa: E402


def load(path):
    """Devuelve la malla completa y una textura-atlas con todas las texturas apiladas."""
    try:
        import trimesh
    except ImportError:
        die('falta trimesh: ejecuta setup_env.py otra vez')
    from PIL import Image
    scene = trimesh.load(str(path), force='scene')
    TW = 1024
    P, N, F, UV, tiles = [], [], [], [], []
    off = 0
    for node in scene.graph.nodes_geometry:
        T, gname = scene.graph[node]
        g = scene.geometry[gname]
        if not hasattr(g, 'faces') or len(g.faces) == 0:
            continue
        v = trimesh.transform_points(g.vertices, T)
        n = g.vertex_normals @ T[:3, :3].T
        P.append(v)
        N.append(n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9))
        F.append(g.faces + off)
        vis = g.visual
        img, uv = None, None
        try:
            mat = getattr(vis, 'material', None)
            tex = getattr(mat, 'baseColorTexture', None) if mat is not None else None
            if tex is None and mat is not None:
                tex = getattr(mat, 'image', None)
            if vis.kind == 'texture' and vis.uv is not None and tex is not None:
                im = tex.convert('RGB')
                h = max(1, int(round(im.height * TW / im.width)))
                img = np.asarray(im.resize((TW, h)), dtype=np.float64) / 255.0
                uv = np.mod(vis.uv, 1.0)
                uv = np.stack([uv[:, 0], 1.0 - uv[:, 1]], 1)
                factor = getattr(mat, 'baseColorFactor', None)
                if factor is not None:
                    img = img * (np.asarray(factor[:3], dtype=np.float64) / 255.0)
        except Exception:
            img = None
        if img is None:
            col = np.array([0.7, 0.7, 0.7])
            try:
                if vis.kind == 'vertex':
                    col = np.asarray(vis.vertex_colors[:, :3], dtype=np.float64).mean(0) / 255.0
                elif getattr(vis.material, 'baseColorFactor', None) is not None:
                    col = np.asarray(vis.material.baseColorFactor[:3], dtype=np.float64) / 255.0
                elif getattr(vis.material, 'main_color', None) is not None:
                    col = np.asarray(vis.material.main_color[:3], dtype=np.float64) / 255.0
            except Exception:
                pass
            img = np.tile(col, (8, TW, 1))
            uv = np.full((len(v), 2), 0.5)
        tiles.append((img, uv))
        off += len(v)
    if not P:
        die('el archivo no tiene mallas')
    Htot = sum(t[0].shape[0] for t in tiles)
    atlas = np.zeros((Htot, TW, 3))
    row = 0
    for img, uv in tiles:
        h = img.shape[0]
        atlas[row:row + h] = img
        UV.append(np.stack([uv[:, 0], (row + uv[:, 1] * h) / Htot], 1))
        row += h
    return scene, np.vstack(P), np.vstack(N), np.vstack(F), np.vstack(UV), atlas


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('glb')
    ap.add_argument('--out', default=None)
    a = ap.parse_args()
    path = Path(a.glb)
    if not path.exists():
        die(f'no existe {path}')
    scene, P, N, F, UV, atlas = load(path)
    n = len(P)
    mr = np.zeros((8, 8, 3))
    mr[..., 1] = 0.7
    sm = dict(positions=P, normals=N, indices=F, uvs=UV, tex=dict(base=atlas, mr=mr, emis=None),
              material=dict(emissiveStrength=1.0))
    data = render.prepare([sm])
    size = P.max(0) - P.min(0)
    long_z = size[2] > 1.4 * size[0]
    views = ([('Lado derecho', -90, 6), ('Tres cuartos', -40, 16), ('Lado izquierdo', 90, 6),
              ('Tres cuartos trasero', 140, 18), ('Arriba', -90, 62), ('Frente', 0, 10)] if long_z else
             [('Frente', 0, 8), ('Tres cuartos', 40, 14), ('Perfil', 90, 6), ('Espalda', 180, 10),
              ('Arriba', 30, 55), ('Detalle 3/4', -140, 25)])
    tiles = [(v[0], render.render_view(data, v[1], v[2], 480, 520)) for v in views]
    info = {'archivo': str(path), 'triangulos': int(len(F)), 'vertices': int(n),
            'medidas_m': [round(float(x), 3) for x in size], 'mb': round(path.stat().st_size / 1e6, 2)}
    try:
        js = _gltf_json(path)
        info['huesos'] = sum(len(s.get('joints', [])) for s in js.get('skins', []))
        info['animaciones'] = [a.get('name', '?') for a in js.get('animations', [])]
    except Exception:
        pass
    title = (f'{path.name}  ·  {info["triangulos"]} triángulos  ·  {size[0]:.2f} x {size[1]:.2f} x {size[2]:.2f} m  ·  '
             f'{info["mb"]} MB')
    sheet = render.contact_sheet(tiles, 4, title, f'cuadrícula del piso: {data[3] * 100:g} cm', 480, 520)
    out = Path(a.out) if a.out else WORK_ROOT / 'revision' / f'{path.stem}.png'
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    print(json.dumps(info, indent=2, ensure_ascii=False))
    print(f'REVISA ESTA IMAGEN: {out}')


def _gltf_json(path):
    import struct
    data = Path(path).read_bytes()
    if data[:4] == b'glTF':
        ln = struct.unpack('<I', data[12:16])[0]
        return json.loads(data[20:20 + ln])
    return json.loads(data)


if __name__ == '__main__':
    main()
