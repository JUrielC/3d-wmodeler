"""Escritor GLB mínimo: mallas con color por vértice, materiales PBR, esqueleto y animaciones."""
import json
import struct

import numpy as np

FLOAT, UINT, USHORT, UBYTE = 5126, 5125, 5123, 5121
ARRAY_BUFFER, ELEMENT_ARRAY_BUFFER = 34962, 34963


class _Builder:
    def __init__(self):
        self.bin = bytearray()
        self.views, self.accessors = [], []

    def add(self, arr, ctype, atype, target=None, minmax=False):
        arr = np.ascontiguousarray(arr)
        while len(self.bin) % 4:
            self.bin.append(0)
        off = len(self.bin)
        self.bin += arr.tobytes()
        view = {'buffer': 0, 'byteOffset': off, 'byteLength': arr.nbytes}
        if target:
            view['target'] = target
        self.views.append(view)
        count = arr.shape[0]
        acc = {'bufferView': len(self.views) - 1, 'componentType': ctype, 'count': int(count), 'type': atype}
        if minmax:
            flat = arr.reshape(count, -1)
            acc['min'] = [float(x) for x in flat.min(0)]
            acc['max'] = [float(x) for x in flat.max(0)]
        self.accessors.append(acc)
        return len(self.accessors) - 1


def write_glb(path, name, submeshes, skeleton=None, animations=None, extras=None, textures=None):
    """
    submeshes: [{material: {...}, positions, normals, colors, indices, joints?, weights?}]
    skeleton:  {names, parents, local_t (N,3), inverse_bind (N,4,4)}
    animations:[{name, channels: [{bone, path, times, values}]}]
    """
    b = _Builder()
    materials, primitives = [], []
    images, gl_textures = [], []

    def add_image(png):
        while len(b.bin) % 4:
            b.bin.append(0)
        off = len(b.bin)
        b.bin += png
        b.views.append({'buffer': 0, 'byteOffset': off, 'byteLength': len(png)})
        images.append({'bufferView': len(b.views) - 1, 'mimeType': 'image/png'})
        gl_textures.append({'source': len(images) - 1, 'sampler': 0})
        return len(gl_textures) - 1
    tex_idx = {}
    if textures:
        for k in ('base', 'mr', 'emis'):
            if textures.get(k) is not None:
                tex_idx[k] = add_image(textures[k])
    for sm in submeshes:
        m = sm['material']
        mat = {
            'name': m['name'],
            'pbrMetallicRoughness': {
                'baseColorFactor': [1.0, 1.0, 1.0, 1.0],
                'metallicFactor': m['metalness'],
                'roughnessFactor': m['roughness'],
            },
        }
        if 'base' in tex_idx:
            mat['pbrMetallicRoughness']['baseColorTexture'] = {'index': tex_idx['base']}
            mat['pbrMetallicRoughness']['metallicRoughnessTexture'] = {'index': tex_idx['mr']}
            mat['pbrMetallicRoughness']['metallicFactor'] = 1.0
            mat['pbrMetallicRoughness']['roughnessFactor'] = 1.0
        if 'emis' in tex_idx:
            mat['emissiveTexture'] = {'index': tex_idx['emis']}
            mat['emissiveFactor'] = [1.0, 1.0, 1.0]
        if m.get('emissive') is not None:
            mat['emissiveFactor'] = [float(x) for x in m['emissive']]
        if ('emissiveFactor' in mat) and m.get('emissiveStrength', 1.0) != 1.0:
            mat.setdefault('extensions', {})['KHR_materials_emissive_strength'] = {
                'emissiveStrength': float(m['emissiveStrength'])}
        materials.append(mat)
        attrs = {
            'POSITION': b.add(sm['positions'].astype(np.float32), FLOAT, 'VEC3', ARRAY_BUFFER, minmax=True),
            'NORMAL': b.add(sm['normals'].astype(np.float32), FLOAT, 'VEC3', ARRAY_BUFFER),
        }
        if sm.get('uvs') is not None:
            attrs['TEXCOORD_0'] = b.add(sm['uvs'].astype(np.float32), FLOAT, 'VEC2', ARRAY_BUFFER)
        if sm.get('colors') is not None:
            attrs['COLOR_0'] = b.add(sm['colors'].astype(np.float32), FLOAT, 'VEC3', ARRAY_BUFFER)
        if sm.get('joints') is not None:
            attrs['JOINTS_0'] = b.add(sm['joints'].astype(np.uint8 if skeleton and len(skeleton['names']) < 256
                                                          else np.uint16),
                                      UBYTE if len(skeleton['names']) < 256 else USHORT, 'VEC4', ARRAY_BUFFER)
            attrs['WEIGHTS_0'] = b.add(sm['weights'].astype(np.float32), FLOAT, 'VEC4', ARRAY_BUFFER)
        idx = sm['indices'].astype(np.uint32).reshape(-1)
        ia = b.add(idx, UINT, 'SCALAR', ELEMENT_ARRAY_BUFFER)
        primitives.append({'attributes': attrs, 'indices': ia, 'material': len(materials) - 1, 'mode': 4})

    nodes = [{'name': name, 'children': []}]
    meshes = [{'name': f'{name}_mesh', 'primitives': primitives}]
    mesh_node = {'name': f'{name}_mesh', 'mesh': 0}
    nodes.append(mesh_node)
    nodes[0]['children'].append(1)
    gltf = {
        'asset': {'version': '2.0', 'generator': 'modelador-3d (SDF)'},
        'scene': 0,
        'scenes': [{'name': name, 'nodes': [0]}],
        'nodes': nodes,
        'meshes': meshes,
        'materials': materials,
    }
    if any(m.get('emissiveStrength', 1.0) != 1.0 for m in (sm['material'] for sm in submeshes)):
        gltf['extensionsUsed'] = ['KHR_materials_emissive_strength']

    if skeleton:
        first = len(nodes)
        names, parents, lt = skeleton['names'], skeleton['parents'], skeleton['local_t']
        for i, n in enumerate(names):
            nodes.append({'name': n, 'translation': [float(x) for x in lt[i]]})
        for i, p in enumerate(parents):
            if p >= 0:
                nodes[first + p].setdefault('children', []).append(first + i)
            else:
                nodes[0]['children'].append(first + i)
        ibm = b.add(skeleton['inverse_bind'].transpose(0, 2, 1).reshape(-1, 16).astype(np.float32), FLOAT, 'MAT4')
        gltf['skins'] = [{'name': f'{name}_skin', 'joints': [first + i for i in range(len(names))],
                          'inverseBindMatrices': ibm, 'skeleton': first}]
        mesh_node['skin'] = 0
        # una malla con piel debe colgar de la raíz de la escena
        nodes[0]['children'].remove(1)
        gltf['scenes'][0]['nodes'].append(1)
        if animations:
            anims = []
            for an in animations:
                samplers, channels = [], []
                for ch in an['channels']:
                    t_acc = b.add(np.asarray(ch['times'], np.float32), FLOAT, 'SCALAR', minmax=True)
                    vals = np.asarray(ch['values'], np.float32)
                    v_acc = b.add(vals, FLOAT, 'VEC4' if ch['path'] == 'rotation' else 'VEC3')
                    samplers.append({'input': t_acc, 'output': v_acc, 'interpolation': 'LINEAR'})
                    channels.append({'sampler': len(samplers) - 1,
                                     'target': {'node': first + ch['bone'], 'path': ch['path']}})
                anims.append({'name': an['name'], 'samplers': samplers, 'channels': channels})
            gltf['animations'] = anims
    if extras:
        nodes[0]['extras'] = extras
    if images:
        gltf['images'] = images
        gltf['textures'] = gl_textures
        gltf['samplers'] = [{'magFilter': 9729, 'minFilter': 9987, 'wrapS': 33071, 'wrapT': 33071}]

    while len(b.bin) % 4:
        b.bin.append(0)
    gltf['buffers'] = [{'byteLength': len(b.bin)}]
    gltf['bufferViews'] = b.views
    gltf['accessors'] = b.accessors
    js = json.dumps(gltf, separators=(',', ':')).encode('utf-8')
    while len(js) % 4:
        js += b' '
    total = 12 + 8 + len(js) + 8 + len(b.bin)
    with open(path, 'wb') as fh:
        fh.write(struct.pack('<III', 0x46546C67, 2, total))
        fh.write(struct.pack('<II', len(js), 0x4E4F534A))
        fh.write(js)
        fh.write(struct.pack('<II', len(b.bin), 0x004E4942))
        fh.write(bytes(b.bin))
    return total
