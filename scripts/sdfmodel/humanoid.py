"""Plantilla paramétrica de humanoide: cuerpo, cabeza con rasgos, cabello, ropa, esqueleto,
pesos de piel y animaciones procedurales (idle, walk, run, aim, death).

Convenciones: Y arriba, el personaje mira a +Z, su izquierda es +X, los pies en y = 0.
Pose de reposo: brazos en A (45°). Huesos con nombres estilo Mixamo, sin prefijo.
"""
import math

import numpy as np

from .common import BuildError, axis_angle_quat, quat_mul, quat_to_matrix

BONES = [
    ('Hips', None), ('Spine', 'Hips'), ('Spine1', 'Spine'), ('Spine2', 'Spine1'), ('Neck', 'Spine2'),
    ('Head', 'Neck'), ('HeadTop_End', 'Head'),
    ('LeftShoulder', 'Spine2'), ('LeftArm', 'LeftShoulder'), ('LeftForeArm', 'LeftArm'), ('LeftHand', 'LeftForeArm'),
    ('RightShoulder', 'Spine2'), ('RightArm', 'RightShoulder'), ('RightForeArm', 'RightArm'),
    ('RightHand', 'RightForeArm'),
    ('LeftUpLeg', 'Hips'), ('LeftLeg', 'LeftUpLeg'), ('LeftFoot', 'LeftLeg'), ('LeftToeBase', 'LeftFoot'),
    ('RightUpLeg', 'Hips'), ('RightLeg', 'RightUpLeg'), ('RightFoot', 'RightLeg'), ('RightToeBase', 'RightFoot'),
]
BONE_NAMES = [b for b, _ in BONES]
BONE_INDEX = {b: i for i, b in enumerate(BONE_NAMES)}

HUM_KEYS = {'height', 'sex', 'build', 'style', 'proportions', 'skin', 'face', 'hair', 'beard', 'outfit',
            'armAngle', 'comment'}
BUILDS = {
    'slim': dict(chest=0.92, waist=0.88, hips=0.94, limbs=0.86, shoulders=0.95, belly=0.0, neck=0.92),
    'average': dict(chest=1.0, waist=1.0, hips=1.0, limbs=1.0, shoulders=1.0, belly=0.0, neck=1.0),
    'athletic': dict(chest=1.08, waist=0.96, hips=0.98, limbs=1.10, shoulders=1.08, belly=0.0, neck=1.10),
    'heavy': dict(chest=1.14, waist=1.32, hips=1.16, limbs=1.16, shoulders=1.04, belly=1.0, neck=1.15),
}
STYLES = {
    'realistic': dict(heads=7.5, hands=1.0, eyes=1.0),
    'heroic': dict(heads=8.0, hands=1.0, eyes=1.0),
    'stylized': dict(heads=6.2, hands=1.18, eyes=1.25),
}
HAIR_STYLES = ('none', 'buzz', 'short', 'medium', 'long', 'ponytail', 'bun')
TOPS = ('none', 'tshirt', 'tanktop', 'longsleeve', 'jacket')
SLEEVES = {'none': None, 'short': (0.45, None), 'elbow': (1.0, None), 'long': (1.0, 0.93)}
BOTTOMS = ('pants', 'shorts', 'none')
SHOES = ('boots', 'sneakers', 'shoes', 'barefoot')

DEFAULT_MATERIALS = {
    'skin': {'color': '#c99a7a', 'roughness': 0.62, 'variation': 0.03, 'noiseScale': 20, 'grime': 0.0, 'ao': 0.55},
    'lips': {'color': '#ad7867', 'roughness': 0.5, 'variation': 0.03},
    'eye': {'color': '#e2dcd4', 'roughness': 0.18, 'variation': 0.0, 'ao': 0.4,
            'pattern': {'type': 'eye', 'iris': '#4a3322', 'pupil': '#0b0a0a', 'irisAngle': 34, 'pupilAngle': 13}},
    'hair': {'color': '#2a1d15', 'roughness': 0.55, 'variation': 0.12, 'noiseScale': 60, 'grime': 0.3},
    'top': {'color': '#5b6470', 'roughness': 0.85, 'variation': 0.06, 'noiseScale': 15, 'grime': 0.45},
    'bottom': {'color': '#2f3542', 'roughness': 0.85, 'variation': 0.06, 'noiseScale': 15, 'grime': 0.45},
    'shoes': {'color': '#1d1a18', 'roughness': 0.5, 'variation': 0.05, 'grime': 0.5},
    'sole': {'color': '#141312', 'roughness': 0.8, 'variation': 0.03},
    'gloves': {'color': '#1f1f22', 'roughness': 0.6, 'variation': 0.05},
    'belt': {'color': '#1c1611', 'roughness': 0.45, 'variation': 0.05},
}


def rot_y_to(d):
    """Matriz que lleva el eje +Y a la dirección d."""
    d = np.asarray(d, float)
    d = d / np.linalg.norm(d)
    y = np.array([0.0, 1.0, 0.0])
    v = np.cross(y, d)
    c = float(y @ d)
    if np.linalg.norm(v) < 1e-9:
        return np.eye(3) if c > 0 else np.diag([1.0, -1.0, -1.0])
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx * (1 / (1 + c))


def _getf(d, key, default, lo, hi, where):
    try:
        v = float(d.get(key, default))
    except Exception:
        raise BuildError(f'{where}.{key}: se esperaba un número')
    if not (lo <= v <= hi):
        raise BuildError(f'{where}.{key}: debe estar entre {lo} y {hi} (llegó {v})')
    return v


class Humanoid:
    def __init__(self, d, user_materials):
        unknown = set(d) - HUM_KEYS
        if unknown:
            raise BuildError(f'humanoid: campos desconocidos {sorted(unknown)}. Revisa references/spec.md')
        self.d = d
        self.user_materials = user_materials or {}
        H = self.H = _getf(d, 'height', 1.75, 0.5, 3.5, 'humanoid')
        self.sex = d.get('sex', 'male')
        if self.sex not in ('male', 'female'):
            raise BuildError('humanoid.sex: usa "male" o "female"')
        build = d.get('build', 'average')
        if build not in BUILDS:
            raise BuildError(f'humanoid.build: usa uno de {list(BUILDS)}')
        style = d.get('style', 'realistic')
        if style not in STYLES:
            raise BuildError(f'humanoid.style: usa uno de {list(STYLES)}')
        self.style = STYLES[style]
        m = dict(BUILDS[build])
        m.update(head=1.0, arms=1.0, legs=1.0, hands=self.style['hands'])
        if self.sex == 'female':
            m['shoulders'] *= 0.88
            m['hips'] *= 1.10
            m['waist'] *= 0.86
            m['chest'] *= 0.90
            m['limbs'] *= 0.88
            m['neck'] *= 0.84
            m['hands'] *= 0.9
        props = d.get('proportions', {}) or {}
        allowed = {'head', 'shoulders', 'chest', 'waist', 'hips', 'arms', 'legs', 'neck', 'hands', 'belly'}
        bad = set(props) - allowed
        if bad:
            raise BuildError(f'humanoid.proportions: campos desconocidos {sorted(bad)}; válidos {sorted(allowed)}')
        for k, v in props.items():
            v = _getf(props, k, 1.0, 0.0 if k == 'belly' else 0.6, 1.6 if k != 'belly' else 1.5,
                      'humanoid.proportions')
            m[k] = v if k == 'belly' else m.get(k, 1.0) * v
        self.m = m
        self.arm_angle = math.radians(_getf(d, 'armAngle', 45, 10, 80, 'humanoid'))
        self.head_h = H / self.style['heads'] * m['head']
        self._joints()

    # ------------------------------------------------------------ esqueleto
    def _joints(self):
        H, m = self.H, self.m
        hh = self.head_h
        neck_top = H - hh * 0.92
        k = neck_top / (0.88 * H)        # escala vertical del cuerpo
        y = lambda f: f * H * k  # noqa: E731
        sw = 0.112 * H * m['shoulders']
        hipx = 0.052 * H * m['hips']
        J = {}
        J['Hips'] = np.array([0, y(0.545), 0.0])
        J['Spine'] = np.array([0, y(0.605), -0.004 * H])
        J['Spine1'] = np.array([0, y(0.665), -0.006 * H])
        J['Spine2'] = np.array([0, y(0.725), -0.006 * H])
        J['Neck'] = np.array([0, y(0.835), -0.008 * H])
        J['Head'] = np.array([0, neck_top, 0.0])
        J['HeadTop_End'] = np.array([0, H, 0.0])
        ua = 0.180 * H * k * m.get('arms', 1.0) ** 0.15
        fa = 0.150 * H * k * m.get('arms', 1.0) ** 0.15
        self.hand_len = 0.105 * H * k * m['hands']
        for side, s in (('Left', 1), ('Right', -1)):
            J[f'{side}Shoulder'] = np.array([s * 0.022 * H, y(0.815), -0.006 * H])
            J[f'{side}Arm'] = np.array([s * sw, y(0.812), -0.008 * H])
            dvec = np.array([s * math.sin(self.arm_angle), -math.cos(self.arm_angle), 0.0])
            J[f'{side}ForeArm'] = J[f'{side}Arm'] + dvec * ua + np.array([0, 0, -0.004 * H])
            J[f'{side}Hand'] = J[f'{side}ForeArm'] + dvec * fa + np.array([0, 0, 0.012 * H])
            J[f'{side}UpLeg'] = np.array([s * hipx, y(0.515), 0.0])
            J[f'{side}Leg'] = np.array([s * hipx * 0.92, y(0.285) * 1.0, 0.006 * H])
            J[f'{side}Foot'] = np.array([s * hipx * 0.9, 0.044 * H, -0.008 * H])
            J[f'{side}ToeBase'] = np.array([s * hipx * 0.95, 0.012 * H, 0.085 * H])
        self.J = J
        names = BONE_NAMES
        parents = [BONE_INDEX[p] if p else -1 for _, p in BONES]
        local = []
        for n, p in BONES:
            local.append(J[n] - (J[p] if p else 0))
        inv_bind = []
        for n in names:
            M = np.eye(4)
            M[:3, 3] = -J[n]
            inv_bind.append(M)
        self.skeleton = dict(names=names, parents=parents, local_t=np.array(local), inverse_bind=np.array(inv_bind),
                             world=np.array([J[n] for n in names]))

    # ------------------------------------------------------------ materiales
    def materials(self):
        mats = {k: dict(v) for k, v in DEFAULT_MATERIALS.items()}
        d = self.d
        if d.get('skin'):
            mats['skin']['color'] = d['skin']
            # labios: tono de piel un poco más rojo y oscuro
            from .common import hex_to_srgb
            c = hex_to_srgb(d['skin'], 'humanoid.skin')
            lip = np.clip(c * np.array([0.88, 0.76, 0.75]), 0, 1)
            mats['lips']['color'] = '#%02x%02x%02x' % tuple(int(x * 255) for x in lip)
        face = d.get('face', {}) or {}
        if face.get('eyeColor'):
            mats['eye']['pattern'] = dict(mats['eye']['pattern'], iris=face['eyeColor'])
        hair = d.get('hair', {}) or {}
        if hair.get('color'):
            mats['hair']['color'] = hair['color']
        out = d.get('outfit', {}) or {}
        for slot, key in (('top', 'top'), ('bottom', 'bottom'), ('shoes', 'shoes'), ('gloves', 'gloves'),
                          ('belt', 'belt')):
            v = out.get(key)
            if isinstance(v, dict) and v.get('color'):
                mats[slot]['color'] = v['color']
            elif isinstance(v, str) and v.startswith('#'):
                mats[slot]['color'] = v
        if isinstance(out.get('shoes'), dict) and out['shoes'].get('sole'):
            mats['sole']['color'] = out['shoes']['sole']
        for k, v in self.user_materials.items():
            if k in mats:
                merged = dict(mats[k])
                merged.update(v)
                mats[k] = merged
            else:
                mats[k] = v
        return mats

    def groups(self):
        hh = self.head_h
        return {
            'main': {'voxel': self.H / 230, 'priority': 1.0},
            'head': {'voxel': hh / 105, 'priority': 4.5},
            'eyes': {'voxel': hh / 160, 'priority': 3.2},
            'hair': {'voxel': hh / 80, 'priority': 1.1},
            'hand_l': {'voxel': self.hand_len / 48, 'priority': 1.4},
            'hand_r': {'voxel': self.hand_len / 48, 'priority': 1.4},
        }

    # ------------------------------------------------------------ partes
    def parts(self):
        P = []
        P += self._torso()
        P += self._limbs()
        P += self._feet()
        P += self._hands()
        P += self._head()
        P += self._hair()
        for p in P:
            p['_tpl'] = True
        return P

    def _outfit(self):
        out = self.d.get('outfit', {}) or {}

        def typ(slot, default, valid):
            v = out.get(slot, default)
            t = v.get('type', default) if isinstance(v, dict) else (default if (v is None or str(v).startswith('#'))
                                                                     else v)
            if t not in valid:
                raise BuildError(f'humanoid.outfit.{slot}.type: usa uno de {list(valid)}')
            return t, (v if isinstance(v, dict) else {})
        top, topd = typ('top', 'tshirt', TOPS)
        sleeves = topd.get('sleeves')
        if sleeves is None:
            sleeves = {'tshirt': 'short', 'tanktop': 'none', 'longsleeve': 'long', 'jacket': 'long',
                       'none': 'none'}[top]
        if sleeves not in SLEEVES:
            raise BuildError(f'humanoid.outfit.top.sleeves: usa uno de {list(SLEEVES)}')
        bottom, _ = typ('bottom', 'pants', BOTTOMS)
        shoes, _ = typ('shoes', 'boots', SHOES)
        gloves = bool(out.get('gloves'))
        belt = bool(out.get('belt', True)) and bottom != 'none'
        return dict(top=top, sleeves=sleeves, bottom=bottom, shoes=shoes, gloves=gloves, belt=belt)

    def _torso(self):
        H, m, J = self.H, self.m, self.J
        o = self._outfit()
        topm = 'skin' if o['top'] == 'none' else 'top'
        botm = 'skin' if o['bottom'] == 'none' else 'bottom'
        cloth = 0.004 * H if o['top'] == 'jacket' else 0.0
        P = []
        b = 0.035 * H
        P.append(dict(name='pelvis', shape='ellipsoid', pos=J['Hips'] + [0, -0.012 * H, -0.004 * H],
                      radii=[0.088 * H * m['hips'], 0.062 * H, 0.068 * H * max(m['hips'], 0.9)],
                      material=botm, bone='Hips', bind='smooth'))
        for s in (1, -1):
            P.append(dict(name=f'gluteo_{"l" if s > 0 else "r"}', shape='ellipsoid',
                          pos=J['Hips'] + [s * 0.045 * H * m['hips'], -0.035 * H, -0.035 * H],
                          radii=[0.052 * H * m['hips'], 0.06 * H, 0.045 * H], blend=b, material=botm, bone='Hips',
                          bind='smooth'))
        belly = m.get('belly', 0.0)
        P.append(dict(name='cintura', shape='ellipsoid', pos=J['Spine'] + [0, 0, 0.004 * H + belly * 0.02 * H],
                      radii=[0.080 * H * m['waist'], 0.07 * H, (0.062 + 0.018 * belly) * H * m['waist']],
                      blend=b, material=topm, bone='Spine', bind='smooth', inflate=cloth))
        P.append(dict(name='abdomen', shape='ellipsoid', pos=J['Spine1'] + [0, 0, 0.008 * H + belly * 0.012 * H],
                      radii=[0.090 * H * (m['chest'] + m['waist']) / 2, 0.07 * H,
                             (0.066 + 0.012 * belly) * H * m['chest']],
                      blend=b, material=topm, bone='Spine1', bind='smooth', inflate=cloth))
        P.append(dict(name='pecho', shape='ellipsoid', pos=J['Spine2'] + [0, 0.004 * H, 0.008 * H],
                      radii=[0.094 * H * m['chest'] * (0.5 + 0.5 * m['shoulders']), 0.08 * H, 0.068 * H * m['chest']],
                      blend=b, material=topm, bone='Spine2', bind='smooth', inflate=cloth))
        P.append(dict(name='trapecio', shape='capsule', a=[-0.068 * H * m['shoulders'], 0.0, 0.0],
                      b=[0.07 * H * m['shoulders'], 0.0, 0.0], radius=0.026 * H * m['neck'] ** 0.5,
                      pos=J['Spine2'] + [0, 0.07 * H, -0.018 * H], blend=0.04 * H, material=topm, bone='Spine2',
                      bind='smooth', inflate=cloth))
        if self.sex == 'female':
            for s in (1, -1):
                P.append(dict(name=f'busto_{"l" if s > 0 else "r"}', shape='ellipsoid',
                              pos=J['Spine2'] + [s * 0.046 * H, -0.022 * H, 0.052 * H],
                              radii=[0.042 * H * m['chest'], 0.038 * H, 0.036 * H * m['chest']], blend=0.03 * H,
                              material=topm, bone='Spine2', bind='smooth'))
        neck_mat = 'top' if o['top'] == 'jacket' else 'skin'
        P.append(dict(name='cuello', shape='cone', a=J['Neck'] + [0, -0.02 * H, -0.004 * H],
                      b=J['Head'] + [0, 0.012 * H, 0.004 * H], ra=0.042 * H * m['neck'], rb=0.031 * H * m['neck'],
                      blend=0.025 * H, material='skin', bone='Neck', bind='smooth'))
        if o['top'] == 'jacket':
            P.append(dict(name='cuello_chamarra', shape='torus', major=0.040 * H * m['neck'], minor=0.012 * H,
                          pos=J['Neck'] + [0, -0.012 * H, 0.0], rot=[-12, 0, 0], blend=0.01 * H, material=neck_mat,
                          bone='Spine2', bind='smooth'))
        elif o['top'] != 'none':
            P.append(dict(name='cuello_prenda', shape='torus', major=0.043 * H * m['neck'], minor=0.0045 * H,
                          pos=J['Neck'] + [0, -0.022 * H, 0.002 * H], rot=[-14, 0, 0], blend=0.006 * H,
                          material='top', bone='Spine2', bind='smooth'))
        # cintura del pantalón / cinturón: oculta la unión entre prendas
        if o['bottom'] != 'none':
            P.append(dict(name='pretina', shape='ellipsoid', pos=J['Hips'] + [0, 0.032 * H, 0.0],
                          radii=[0.087 * H * max(m['hips'], m['waist']) + 0.0025 * H, 0.011 * H,
                                 0.070 * H * max(m['hips'], m['waist']) + 0.0025 * H],
                          blend=0.006 * H, material='belt' if o['belt'] else botm, bone='Hips', bind='smooth'))
            if o['belt']:
                P.append(dict(name='hebilla', shape='box', size=[0.034 * H, 0.022 * H, 0.008 * H],
                              radius=0.002 * H,
                              pos=J['Hips'] + [0, 0.032 * H, 0.071 * H * max(m['hips'], m['waist']) + 0.006 * H],
                              material='belt', bone='Hips', bind='smooth'))
        return P

    def _limbs(self):
        H, m, J = self.H, self.m, self.J
        o = self._outfit()
        P = []
        la = m['limbs'] * m.get('arms', 1.0)
        ll = m['limbs'] * m.get('legs', 1.0)
        topm = 'skin' if o['top'] == 'none' else 'top'
        botm = 'skin' if o['bottom'] == 'none' else 'bottom'
        sl = SLEEVES[o['sleeves']] if o['top'] not in ('none', 'tanktop') else None
        cloth = 0.004 * H if o['top'] == 'jacket' else 0.0
        for side, s in (('Left', 1), ('Right', -1)):
            sx = 'l' if s > 0 else 'r'
            sh, el, wr = J[f'{side}Arm'], J[f'{side}ForeArm'], J[f'{side}Hand']
            delt_m = topm if (sl is not None) else 'skin'
            P.append(dict(name=f'deltoide_{sx}', shape='ellipsoid', pos=sh + [s * 0.006 * H, 0.004 * H, 0],
                          radii=[0.031 * H * la, 0.034 * H * la, 0.035 * H * la], blend=0.03 * H, material=delt_m,
                          bone=f'{side}Arm', bind='smooth', inflate=cloth))
            ua = dict(name=f'brazo_{sx}', shape='cone', a=sh, b=el, ra=0.029 * H * la, rb=0.0225 * H * la,
                      blend=0.025 * H, bone=f'{side}Arm', bind='smooth', inflate=cloth)
            if sl is None:
                ua['material'] = 'skin'
            elif sl[0] >= 1.0:
                ua['material'] = topm
            else:
                ua['bands'] = [[sl[0], topm], [1.0, 'skin']]
            P.append(ua)
            bc = sh + (el - sh) * 0.45 + [0, 0, 0.008 * H]
            bic = dict(name=f'biceps_{sx}', shape='ellipsoid', pos=bc,
                       rot=_euler_from_dir(el - sh), radii=[0.021 * H * la, 0.045 * H, 0.023 * H * la],
                       blend=0.02 * H, bone=f'{side}Arm', bind='smooth', inflate=cloth)
            if 'bands' in ua:
                Rb = _euler_from_dir(el - sh)
                bic['bands'] = ua['bands']
                bic['bandAxis'] = [(Rb.T @ (sh - bc)).tolist(), (Rb.T @ (el - bc)).tolist()]
            else:
                bic['material'] = ua['material']
            P.append(bic)
            fa = dict(name=f'antebrazo_{sx}', shape='cone', a=el, b=wr, ra=0.025 * H * la, rb=0.0165 * H * la,
                      blend=0.022 * H, bone=f'{side}ForeArm', bind='smooth', inflate=cloth)
            if sl is not None and sl[1] is not None:
                fa['bands'] = [[sl[1], topm], [1.0, 'skin']]
            else:
                fa['material'] = 'skin'
            P.append(fa)
            # dobladillo de la manga
            if sl is not None:
                if sl[1] is not None:
                    a, b, ra, rb, t, bone = el, wr, fa['ra'], fa['rb'], sl[1], f'{side}ForeArm'
                else:
                    a, b, ra, rb, t, bone = sh, el, ua['ra'], ua['rb'], sl[0], f'{side}Arm'
                    if t >= 1.0:
                        t = 0.97
                c = a + (b - a) * t
                r = ra + (rb - ra) * t
                P.append(dict(name=f'puño_manga_{sx}', shape='torus', major=r + cloth + 0.002 * H,
                              minor=0.0045 * H, pos=c, rot=rot_y_to(b - a), blend=0.004 * H, material=topm,
                              bone=bone, bind='smooth'))
            # piernas
            hp, kn, an = J[f'{side}UpLeg'], J[f'{side}Leg'], J[f'{side}Foot']
            th = dict(name=f'muslo_{sx}', shape='cone', a=hp + [0, 0.01 * H, -0.004 * H], b=kn,
                      ra=0.053 * H * ll * max(m['hips'], 0.9) ** 0.5, rb=0.035 * H * ll, blend=0.03 * H,
                      bone=f'{side}UpLeg', bind='smooth')
            if o['bottom'] == 'shorts':
                th['bands'] = [[0.62, botm], [1.0, 'skin']]
            else:
                th['material'] = botm
            P.append(th)
            qc = hp + (kn - hp) * 0.45 + [0, 0, 0.022 * H]
            quad = dict(name=f'cuadriceps_{sx}', shape='ellipsoid', pos=qc, rot=_euler_from_dir(kn - hp),
                        radii=[0.034 * H * ll, 0.085 * H, 0.029 * H * ll], blend=0.03 * H, bone=f'{side}UpLeg',
                        bind='smooth')
            if 'bands' in th:
                Rq = _euler_from_dir(kn - hp)
                quad['bands'] = th['bands']
                quad['bandAxis'] = [(Rq.T @ (th['a'] - qc)).tolist(), (Rq.T @ (kn - qc)).tolist()]
            else:
                quad['material'] = th['material']
            P.append(quad)
            P.append(dict(name=f'rodilla_{sx}', shape='sphere', pos=kn + [0, 0.004 * H, 0.012 * H],
                          radius=0.027 * H * ll, blend=0.022 * H,
                          material=botm if o['bottom'] == 'pants' else 'skin', bone=f'{side}Leg', bind='smooth'))
            sh_m = botm if o['bottom'] == 'pants' else 'skin'
            P.append(dict(name=f'espinilla_{sx}', shape='cone', a=kn, b=an + [0, 0.02 * H, 0], ra=0.033 * H * ll,
                          rb=0.0205 * H * ll, blend=0.02 * H, material=sh_m, bone=f'{side}Leg', bind='smooth'))
            P.append(dict(name=f'pantorrilla_{sx}', shape='ellipsoid',
                          pos=kn + (an - kn) * 0.30 + [s * 0.002 * H, 0, -0.014 * H], rot=_euler_from_dir(an - kn),
                          radii=[0.029 * H * ll, 0.07 * H, 0.028 * H * ll], blend=0.025 * H, material=sh_m,
                          bone=f'{side}Leg', bind='smooth'))
            if o['bottom'] == 'shorts':
                t = 0.62
                c = hp + (kn - hp) * t
                r = th['ra'] + (th['rb'] - th['ra']) * t
                P.append(dict(name=f'dobladillo_short_{sx}', shape='torus', major=r + 0.002 * H, minor=0.005 * H,
                              pos=c, rot=rot_y_to(kn - hp), blend=0.004 * H, material=botm, bone=f'{side}UpLeg',
                              bind='smooth'))
        return P

    def _feet(self):
        H, J = self.H, self.J
        o = self._outfit()
        P = []
        sm = 'skin' if o['shoes'] == 'barefoot' else 'shoes'
        for side, s in (('Left', 1), ('Right', -1)):
            sx = 'l' if s > 0 else 'r'
            an, toe = J[f'{side}Foot'], J[f'{side}ToeBase']
            x = an[0]
            w = {'boots': 0.031, 'sneakers': 0.032, 'shoes': 0.029, 'barefoot': 0.028}[o['shoes']] * H
            heel = np.array([x, 0.026 * H, an[2] - 0.026 * H])
            P.append(dict(name=f'talon_{sx}', shape='ellipsoid', pos=heel, radii=[w * 0.85, 0.028 * H, 0.032 * H],
                          blend=0.015 * H, material=sm, bone=f'{side}Foot', bind='smooth'))
            P.append(dict(name=f'empeine_{sx}', shape='cone', a=[x, 0.05 * H, an[2] + 0.004 * H],
                          b=[x + s * 0.004 * H, 0.026 * H, toe[2]], ra=0.032 * H, rb=0.024 * H, blend=0.02 * H,
                          material=sm, bone=f'{side}Foot', bind='smooth'))
            P.append(dict(name=f'punta_{sx}', shape='ellipsoid', pos=[x + s * 0.005 * H, 0.020 * H, toe[2] + 0.004 * H],
                          radii=[w, 0.022 * H, 0.032 * H], blend=0.02 * H, material=sm, bone=f'{side}ToeBase',
                          bind='smooth'))
            if o['shoes'] != 'barefoot':
                L = (toe[2] + 0.037 * H) - (an[2] - 0.044 * H)
                zc = (toe[2] + 0.037 * H + an[2] - 0.044 * H) / 2
                sole_h = 0.016 * H if o['shoes'] == 'sneakers' else (0.012 * H if o['shoes'] == 'boots' else 0.008 * H)
                P.append(dict(name=f'suela_{sx}', shape='box', size=[w * 2.05, sole_h, L], radius=min(sole_h, w) * 0.45,
                              pos=[x + s * 0.003 * H, sole_h / 2, zc], blend=0.004 * H,
                              material='sole', bone=f'{side}Foot', bind='smooth'))
            if o['shoes'] == 'boots':
                kn = J[f'{side}Leg']
                top = an + (kn - an) * 0.42
                P.append(dict(name=f'caña_bota_{sx}', shape='cone', a=an + [0, -0.006 * H, -0.006 * H], b=top,
                              ra=0.036 * H, rb=0.034 * H, blend=0.015 * H, material='shoes', bone=f'{side}Leg',
                              bind='smooth'))
                P.append(dict(name=f'borde_bota_{sx}', shape='torus', major=0.0345 * H, minor=0.004 * H, pos=top,
                              rot=rot_y_to(kn - an), blend=0.003 * H, material='shoes', bone=f'{side}Leg',
                              bind='smooth'))
            elif o['bottom'] == 'pants':
                P.append(dict(name=f'bajo_pantalon_{sx}', shape='torus', major=0.031 * H, minor=0.006 * H,
                              pos=an + [0, 0.035 * H, 0.002 * H], rot=[8, 0, 0], blend=0.008 * H, material='bottom',
                              bone=f'{side}Leg', bind='smooth'))
        return P

    def _hands(self):
        H, J = self.H, self.J
        o = self._outfit()
        hm = 'gloves' if o['gloves'] else 'skin'
        L = self.hand_len
        P = []
        for side, s in (('Left', 1), ('Right', -1)):
            g = 'hand_l' if s > 0 else 'hand_r'
            wr, el = J[f'{side}Hand'], J[f'{side}ForeArm']
            f = (wr - el) / np.linalg.norm(wr - el)          # hacia los dedos
            n = np.array([-s * 1.0, 0.0, 0.0])                # palma hacia el cuerpo
            n = n - f * (n @ f)
            n /= np.linalg.norm(n)
            w = np.cross(f, n)                                 # ancho de la palma (pulgar adelante)
            if w[2] < 0:
                w = -w
            R = np.stack([w, f, n], 1)                         # local: x=ancho, y=largo, z=normal palma
            pw, pl, pt = 0.44 * L, 0.48 * L, 0.15 * L
            palm_c = wr + f * (pl * 0.5 + 0.03 * L)
            bone = f'{side}Hand'
            P.append(dict(name=f'muñeca_{"l" if s > 0 else "r"}', shape='cone', a=wr - f * 0.18 * L,
                          b=wr + f * 0.12 * L, ra=0.17 * L, rb=0.16 * L, blend=0.05 * L, material=hm, group=g,
                          bone=bone))
            P.append(dict(name=f'palma_{"l" if s > 0 else "r"}', shape='box', size=[pw, pl, pt], radius=pt * 0.45,
                          pos=palm_c, rot=R, blend=0.06 * L, material=hm, group=g, bone=bone))
            # dedos: índice (adelante) ... meñique (atrás); ligeramente curvados hacia la palma
            for i, (off, ln, rr) in enumerate(((0.36, 0.40, 0.050), (0.12, 0.44, 0.052),
                                               (-0.12, 0.41, 0.049), (-0.35, 0.33, 0.044))):
                base = palm_c + f * (pl * 0.48) + w * (off * pw)
                curl = 0.22
                p1 = base + f * (ln * L * 0.45)
                p2 = p1 + (f * math.cos(curl) + n * math.sin(curl)) * (ln * L * 0.32)
                p3 = p2 + (f * math.cos(curl * 2.4) + n * math.sin(curl * 2.4)) * (ln * L * 0.25)
                P.append(dict(name=f'dedo{i}_{"l" if s > 0 else "r"}', shape='tube',
                              points=[base - f * 0.04 * L, p1, p2, p3],
                              radii=[rr * L * 1.05, rr * L, rr * L * 0.92, rr * L * 0.82], blend=0.03 * L,
                              material=hm, group=g, bone=bone))
            tb = wr + f * (0.12 * L) + w * (0.28 * pw) + n * (0.02 * L)
            t1 = tb + (w * 0.55 + f * 0.6 + n * 0.25) / np.linalg.norm([0.55, 0.6, 0.25]) * 0.24 * L
            t2 = t1 + (w * 0.15 + f * 0.85 + n * 0.45) / np.linalg.norm([0.15, 0.85, 0.45]) * 0.2 * L
            P.append(dict(name=f'pulgar_{"l" if s > 0 else "r"}', shape='tube', points=[tb, t1, t2],
                          radii=[0.085 * L, 0.06 * L, 0.052 * L], blend=0.04 * L, material=hm, group=g, bone=bone))
        return P

    def _head(self):
        hh = self.head_h
        face = self.d.get('face', {}) or {}
        nose = _getf(face, 'nose', 1.0, 0.6, 1.5, 'humanoid.face')
        jaw = _getf(face, 'jaw', 1.0, 0.7, 1.4, 'humanoid.face')
        brow = _getf(face, 'brow', 0.7 if self.sex == 'female' else 1.0, 0.5, 1.6, 'humanoid.face')
        ears = _getf(face, 'ears', 1.0, 0.6, 1.5, 'humanoid.face')
        cheeks = _getf(face, 'cheeks', 1.0, 0.5, 1.5, 'humanoid.face')
        lips = _getf(face, 'lips', 1.0, 0.6, 1.5, 'humanoid.face')
        eye_s = self.style['eyes']
        fem = self.sex == 'female'
        c = np.array([0.0, self.H - hh * 0.5, 0.0])   # centro de la cabeza
        u = hh

        def P(x, y, z):
            return (c + np.array([x, y, z]) * u).tolist()
        G, B = 'head', 'Head'
        parts = [
            dict(name='craneo', shape='ellipsoid', pos=P(0, 0.08, -0.05), radii=[0.33 * u, 0.42 * u, 0.44 * u],
                 material='skin', group=G, bone=B),
            dict(name='frente', shape='ellipsoid', pos=P(0, 0.12, 0.11), radii=[0.29 * u, 0.27 * u, 0.26 * u],
                 blend=0.08 * u, material='skin', group=G, bone=B),
            dict(name='mandibula', shape='ellipsoid', pos=P(0, -0.20, 0.07),
                 radii=[(0.26 if fem else 0.29) * jaw * u, 0.27 * u, 0.30 * u], blend=0.1 * u, material='skin',
                 group=G, bone=B),
            dict(name='menton', shape='ellipsoid', pos=P(0, -0.42, 0.24),
                 radii=[(0.075 if fem else 0.095) * jaw * u, 0.075 * u, 0.075 * u], blend=0.09 * u,
                 material='skin', group=G, bone=B),
            dict(name='angulo_mandibula', shape='capsule', a=[-(0.19 if fem else 0.215) * jaw * u, 0, 0],
                 b=[(0.19 if fem else 0.215) * jaw * u, 0, 0], radius=0.065 * u, pos=P(0, -0.32, -0.02), blend=0.1 * u, material='skin', group=G, bone=B),
            dict(name='cuello_cabeza', shape='cone', a=P(0, -0.25, -0.08), b=P(0, -0.62, -0.1),
                 ra=0.17 * u, rb=0.16 * u, blend=0.08 * u, material='skin', group=G, bone=B),
            dict(name='pomulo', shape='ellipsoid', pos=P(0.18, -0.06, 0.24), mirror='x',
                 radii=[0.11 * u, 0.075 * u * cheeks, 0.10 * u], blend=0.10 * u, material='skin', group=G, bone=B),
            dict(name='mejilla', shape='ellipsoid', pos=P(0.145, -0.19, 0.20), mirror='x',
                 radii=[0.10 * u, 0.10 * u, 0.10 * u], blend=0.10 * u, material='skin', group=G, bone=B),
            dict(name='hocico', shape='ellipsoid', pos=P(0, -0.24, 0.245), radii=[0.15 * u, 0.13 * u, 0.12 * u],
                 blend=0.07 * u, material='skin', group=G, bone=B),
            dict(name='ceja', shape='capsule', a=[-0.06 * u, 0.0, 0], b=[0.07 * u, -0.012 * u, 0], radius=0.04 * u,
                 pos=P(0.11, 0.075, 0.355), rot=[0, 14, 0], mirror='x', blend=0.05 * u * brow, material='skin',
                 group=G, bone=B),
            dict(name='cuenca_ojo', shape='sphere', radius=0.064 * u * eye_s ** 0.5, pos=P(0.105, 0.0, 0.41),
                 mirror='x', op='subtract', blend=0.05 * u, group=G),
            dict(name='parpado_sup', shape='capsule', a=[-0.05 * u * eye_s, 0, 0], b=[0.05 * u * eye_s, 0, 0],
                 radius=0.024 * u, pos=P(0.105, 0.031, 0.352), rot=[0, 8, 0], mirror='x', blend=0.018 * u,
                 material='skin', group=G, bone=B),
            dict(name='parpado_inf', shape='capsule', a=[-0.045 * u * eye_s, 0, 0], b=[0.045 * u * eye_s, 0, 0],
                 radius=0.015 * u, pos=P(0.105, -0.039, 0.346), rot=[0, 8, 0], mirror='x', blend=0.02 * u,
                 material='skin', group=G, bone=B),
            dict(name='tabique', shape='cone', a=P(0, 0.03, 0.375), b=P(0, -0.14, 0.40 + 0.05 * nose),
                 ra=0.028 * u, rb=0.042 * u * nose, blend=0.035 * u, material='skin', group=G, bone=B),
            dict(name='punta_nariz', shape='sphere', radius=0.042 * u * nose, pos=P(0, -0.145, 0.40 + 0.055 * nose),
                 blend=0.03 * u, material='skin', group=G, bone=B),
            dict(name='aleta_nariz', shape='sphere', radius=0.034 * u * nose,
                 pos=P(0.042 * nose, -0.16, 0.39 + 0.02 * nose), mirror='x', blend=0.025 * u, material='skin',
                 group=G, bone=B),
            dict(name='fosa_nasal', shape='sphere', radius=0.014 * u * nose,
                 pos=P(0.026 * nose, -0.19, 0.42 + 0.03 * nose), mirror='x', op='subtract', blend=0.01 * u, group=G),
            dict(name='labio_sup', shape='tube', smooth=True,
                 points=[P(-0.07, -0.284, 0.318), P(-0.036, -0.274, 0.342), P(0, -0.27, 0.349),
                         P(0.036, -0.274, 0.342), P(0.07, -0.284, 0.318)],
                 radii=[0.004 * u, 0.010 * u * lips, 0.0115 * u * lips, 0.010 * u * lips, 0.004 * u],
                 blend=0.014 * u, material='lips', group=G, bone=B),
            dict(name='labio_inf', shape='tube', smooth=True,
                 points=[P(-0.062, -0.292, 0.318), P(-0.031, -0.306, 0.336), P(0, -0.309, 0.341),
                         P(0.031, -0.306, 0.336), P(0.062, -0.292, 0.318)],
                 radii=[0.004 * u, 0.0115 * u * lips, 0.013 * u * lips, 0.0115 * u * lips, 0.004 * u],
                 blend=0.016 * u, material='lips', group=G, bone=B),
            dict(name='comisura', shape='tube', smooth=True,
                 points=[P(-0.074, -0.288, 0.326), P(0, -0.290, 0.366), P(0.074, -0.288, 0.326)],
                 radii=[0.004 * u, 0.0055 * u, 0.004 * u], op='subtract', blend=0.006 * u, group=G),
            dict(name='oreja', shape='ellipsoid', radii=[0.045 * u * ears, 0.125 * u * ears, 0.085 * u * ears],
                 pos=P(0.325, -0.03, -0.04), rot=[0, -18, -8], mirror='x', blend=0.025 * u, material='skin',
                 group=G, bone=B),
            dict(name='concha_oreja', shape='sphere', radius=0.045 * u * ears, pos=P(0.375, -0.04, -0.03),
                 mirror='x', op='subtract', blend=0.02 * u, group=G),
            dict(name='ojo', shape='sphere', radius=0.052 * u * eye_s, pos=P(0.105, 0.0, 0.325), mirror='x',
                 material='eye', group='eyes', bone=B),
        ]
        return parts

    def _hair(self):
        hh = self.head_h
        u = hh
        c = np.array([0.0, self.H - hh * 0.5, 0.0])
        hair = self.d.get('hair', {}) or {}
        style = hair.get('style', 'short')
        if style not in HAIR_STYLES:
            raise BuildError(f'humanoid.hair.style: usa uno de {list(HAIR_STYLES)}')
        beard = self.d.get('beard', 'none')
        if beard not in ('none', 'short', 'full'):
            raise BuildError('humanoid.beard: usa "none", "short" o "full"')
        volume = _getf(hair, 'volume', 1.0, 0.5, 2.0, 'humanoid.hair')

        def P(x, y, z):
            return (c + np.array([x, y, z]) * u).tolist()
        G, B = 'hair', 'Head'
        parts = []
        if style != 'none':
            th = {'buzz': 0.018, 'short': 0.045, 'medium': 0.06, 'long': 0.06, 'ponytail': 0.045,
                  'bun': 0.045}[style] * volume
            cut_back = {'buzz': -0.12, 'short': -0.2, 'medium': -0.36, 'long': -0.36, 'ponytail': -0.2,
                        'bun': -0.2}[style]
            parts.append(dict(name='cabello', shape='ellipsoid', pos=P(0, 0.08 + th * 0.6, -0.05 - th * 0.2),
                              radii=[(0.33 + th) * u, (0.42 + th * 0.8) * u, (0.44 + th) * u], material='hair',
                              group=G, bone=B,
                              noise={'amp': 0.012 * u * volume, 'scale': 9 / u, 'octaves': 3} if style != 'buzz'
                              else None))
            if style in ('short', 'ponytail', 'bun'):
                parts.append(dict(name='copete', shape='ellipsoid', pos=P(0, 0.30, 0.20),
                                  radii=[0.24 * u, (0.12 + th) * u, 0.18 * u], blend=0.08 * u, material='hair',
                                  group=G, bone=B, noise={'amp': 0.01 * u, 'scale': 10 / u, 'octaves': 3}))
            if style in ('medium', 'long'):
                parts.append(dict(name='melena_lados', shape='ellipsoid', pos=P(0, -0.12, -0.13),
                                  radii=[(0.355 + th) * u, 0.32 * u, (0.40 + th) * u], blend=0.1 * u, material='hair',
                                  group=G, bone=B, noise={'amp': 0.014 * u, 'scale': 8 / u, 'octaves': 3}))
            if style == 'long':
                parts.append(dict(name='melena_espalda', shape='box', size=[0.62 * u, 0.85 * u, 0.2 * u],
                                  radius=0.09 * u, pos=P(0, -0.55, -0.30), rot=[-8, 0, 0], blend=0.14 * u,
                                  material='hair', group=G, bone=B,
                                  noise={'amp': 0.015 * u, 'scale': 7 / u, 'octaves': 3}))
            # cortes: cara despejada (frente, ojos, orejas) y nuca
            face_cut_y = 0.02 if style == 'buzz' else 0.06
            parts.append(dict(name='corte_cara', shape='ellipsoid', pos=P(0, face_cut_y - 0.36, 0.42),
                              radii=[0.42 * u, 0.56 * u, 0.40 * u], op='subtract', blend=0.04 * u, group=G))
            if style not in ('medium', 'long'):
                parts.append(dict(name='corte_orejas', shape='capsule', a=[-0.5 * u, 0, 0], b=[0.5 * u, 0, 0],
                                  radius=0.13 * u, pos=P(0, -0.13, 0.04), op='subtract', blend=0.05 * u, group=G))
                parts.append(dict(name='corte_nuca', shape='box', size=[1.2 * u, 0.6 * u, 1.2 * u],
                                  pos=P(0, cut_back - 0.3, -0.1), op='subtract', blend=0.05 * u, group=G))
            else:
                parts.append(dict(name='corte_bajo', shape='box', size=[1.4 * u, 0.6 * u, 1.4 * u],
                                  pos=P(0, -1.32 if style == 'long' else -0.62, 0.0), op='subtract', blend=0.05 * u,
                                  group=G))
            if style == 'ponytail':
                parts.append(dict(name='coleta', shape='tube', smooth=True,
                                  points=[P(0, 0.12, -0.46), P(0, -0.05, -0.56), P(0, -0.35, -0.58),
                                          P(0, -0.65, -0.52)],
                                  radii=[0.07 * u, 0.075 * u, 0.06 * u, 0.03 * u], blend=0.03 * u, material='hair',
                                  group=G, bone=B, noise={'amp': 0.008 * u, 'scale': 12 / u, 'octaves': 2}))
            if style == 'bun':
                parts.append(dict(name='chongo', shape='sphere', radius=0.13 * u, pos=P(0, 0.30, -0.42),
                                  blend=0.05 * u, material='hair', group=G, bone=B,
                                  noise={'amp': 0.01 * u, 'scale': 12 / u, 'octaves': 2}))
        if beard != 'none':
            th = 0.03 if beard == 'short' else 0.07
            parts.append(dict(name='barba', shape='ellipsoid', pos=P(0, -0.26, 0.10),
                              radii=[(0.28 + th) * u, (0.27 + th) * u, (0.31 + th) * u], material='hair',
                              group=G if style != 'none' else 'beard', bone=B,
                              noise={'amp': 0.01 * u, 'scale': 12 / u, 'octaves': 3}))
            gb = G if style != 'none' else 'beard'
            parts.append(dict(name='barba_corte_arriba', shape='box', size=[1.0 * u, 0.6 * u, 1.0 * u],
                              pos=P(0, 0.12, 0.1), op='subtract', blend=0.06 * u, group=gb))
            parts.append(dict(name='barba_corte_atras', shape='box', size=[1.0 * u, 1.0 * u, 0.6 * u],
                              pos=P(0, -0.3, -0.34), op='subtract', blend=0.06 * u, group=gb))
            parts.append(dict(name='barba_boca', shape='ellipsoid', radii=[0.1 * u, 0.06 * u, 0.2 * u],
                              pos=P(0, -0.29, 0.42), op='subtract', blend=0.02 * u, group=gb))
        for p in parts:
            if p.get('noise') is None:
                p.pop('noise', None)
        return parts

    def attach(self, part, i):
        """Las partes del usuario con "bone" se posicionan relativas a la articulación de ese hueso."""
        if not isinstance(part, dict) or not part.get('bone'):
            return part
        b = part['bone']
        if b not in BONE_INDEX:
            raise BuildError(f'parts[{i}].bone: "{b}" no existe. Huesos: {", ".join(BONE_NAMES)}')
        p = dict(part)
        p['pos'] = (self.J[b] + np.asarray(part.get('pos', [0, 0, 0]), dtype=float)).tolist()
        if 'radial' in p and 'center' in p['radial']:
            p['radial'] = dict(p['radial'], center=(self.J[b] + np.asarray(p['radial']['center'], float)).tolist())
        return p

    # ------------------------------------------------------------ pesos
    def bind(self, submeshes, scene, offset=None):
        """Calcula JOINTS_0 / WEIGHTS_0 por vértice."""
        bone_parts = [p for p in scene.parts if p.op == 'union' and p.bone]
        H = self.H
        sigma = 0.018 * H
        special = ('head', 'eyes', 'hair', 'beard', 'hand_l', 'hand_r')
        off = np.zeros(3) if offset is None else np.asarray(offset)
        for sm in submeshes:
            Vall = sm['positions'] - off
            vg = sm['vgroup']
            joints = np.zeros((len(Vall), 4), dtype=np.uint16)
            weights = np.zeros((len(Vall), 4), dtype=np.float32)
            for grp in np.unique(vg):
                vsel = np.nonzero(vg == grp)[0]
                V = Vall[vsel]
                if grp in special:
                    cand = [p for p in bone_parts if p.group == grp]
                else:
                    cand = [p for p in bone_parts if p.group not in special]
                if not cand:
                    cand = [p for p in bone_parts if p.group == grp] or bone_parts
                D = np.stack([p.sdf(V) for p in cand], 1)
                D = np.maximum(D, 0)
                dmin = D.min(1, keepdims=True)
                nearest = D.argmin(1)
                W = np.exp(-(D - dmin) / sigma)
                acc = np.zeros((len(V), len(BONE_NAMES)))
                for j, p in enumerate(cand):
                    bones = self._bone_for(p, V)
                    rigid_here = (p.bind == 'rigid') & (nearest == j)
                    for bname in np.unique(bones):
                        sel = bones == bname
                        acc[sel, BONE_INDEX[bname]] += W[sel, j]
                    if rigid_here.any():
                        acc[rigid_here] = 0
                        for bname in np.unique(bones[rigid_here]):
                            sel = rigid_here & (bones == bname)
                            acc[sel, BONE_INDEX[bname]] = 1.0
                idx = np.argsort(-acc, axis=1)[:, :4]
                w = np.take_along_axis(acc, idx, 1)
                w = w / np.maximum(w.sum(1, keepdims=True), 1e-9)
                w[w < 0.01] = 0
                w = w / np.maximum(w.sum(1, keepdims=True), 1e-9)
                idx = np.where(w > 0, idx, 0)
                joints[vsel] = idx
                weights[vsel] = w
            sm['joints'] = joints
            sm['weights'] = weights

    def _bone_for(self, part, V):
        b = part.bone
        out = np.full(len(V), b, dtype=object)
        if part.mirror is not None and (b.startswith('Left') or b.startswith('Right')):
            other = ('Right' + b[4:]) if b.startswith('Left') else ('Left' + b[5:])
            side = 1 if b.startswith('Left') else -1
            out = np.where(np.sign(V[:, 0]) == -side, other, b).astype(object)
        return out

    # ------------------------------------------------------------ poses y animación
    def _pose(self, name, t):
        """Rotaciones locales (cuaterniones) y offset de cadera para la animación name en fase t (0..1)."""
        q = {b: np.array([0, 0, 0, 1.0]) for b in BONE_NAMES}
        hips_off = np.zeros(3)
        X, Y, Z = [1, 0, 0], [0, 1, 0], [0, 0, 1]
        A = self.arm_angle
        ph = 2 * math.pi * t

        def rot(b, axis, ang):
            q[b] = quat_mul(axis_angle_quat(axis, ang), q[b])

        def arms_down(amount):
            rot('LeftArm', Z, -(A - math.radians(9)) * amount)
            rot('RightArm', Z, (A - math.radians(9)) * amount)
        if name == 'idle':
            arms_down(1.0)
            br = math.sin(ph)
            rot('Spine2', X, math.radians(1.2) * br)
            rot('Neck', X, math.radians(-0.8) * br)
            rot('Head', Y, math.radians(3) * math.sin(ph * 0.5))
            rot('LeftForeArm', X, math.radians(-10))
            rot('RightForeArm', X, math.radians(-10))
            rot('LeftArm', X, math.radians(2) * br)
            rot('RightArm', X, math.radians(2) * br)
            hips_off[1] = -0.002 * self.H * (1 + br)
        elif name in ('walk', 'run'):
            run = name == 'run'
            leg = math.radians(42 if run else 24)
            s = math.sin(ph)
            arms_down(0.92)
            for side, sg in (('Left', 1), ('Right', -1)):
                phs = ph + (0.0 if sg > 0 else math.pi)
                ss = math.sin(phs)
                rot(f'{side}UpLeg', X, -leg * ss - (math.radians(14) if run else 0))
                swing = max(0.0, math.cos(phs)) ** 1.3
                knee = math.radians(95 if run else 42) * swing + math.radians(14 if run else 5)
                rot(f'{side}Leg', X, knee)
                rot(f'{side}Foot', X, -0.35 * knee * (1 - swing) + math.radians(-8 if run else -4) * ss)
                rot(f'{side}Arm', X, math.radians(38 if run else 16) * ss)
                rot(f'{side}ForeArm', X, math.radians(-88 if run else -18))
            rot('Spine', X, math.radians(10 if run else 2))
            rot('Spine1', Y, math.radians(6 if run else 3) * s)
            rot('Hips', Y, -math.radians(5 if run else 3) * s)
            rot('Neck', X, -math.radians(8 if run else 1))
            hips_off[1] = (0.022 if run else 0.012) * self.H * (math.cos(2 * ph) - 1) * 0.5
        elif name == 'aim':
            # sosteniendo un arma larga al hombro derecho, apuntando al frente (+Z)
            br = math.sin(ph)
            rot('Spine', Y, math.radians(-10))
            rot('Spine2', X, math.radians(3 + 0.8 * br))
            rot('Neck', Y, math.radians(8))
            rot('Head', X, math.radians(6))
            rot('LeftUpLeg', X, math.radians(-10))
            rot('LeftLeg', X, math.radians(14))
            rot('RightUpLeg', X, math.radians(8))
            rot('RightLeg', X, math.radians(6))
            hips_off[1] = -0.012 * self.H
            targets = {
                'RightArm': np.array([-0.30, -0.80, 0.30]),
                'RightForeArm': np.array([0.42, 0.18, 0.89]),
                'LeftArm': np.array([0.05, -0.50, 0.86]),
                'LeftForeArm': np.array([-0.32, 0.10, 0.94]),
            }
            for b2 in ('RightArm', 'RightForeArm', 'LeftArm', 'LeftForeArm'):
                parent = dict(BONES)[b2]
                pg = self._global_rot(q, parent)
                side = 1 if b2.startswith('Left') else -1
                rest = np.array([side * math.sin(A), -math.cos(A), 0.0])
                want = _quat_from_to(rest, targets[b2])
                q[b2] = quat_mul(_quat_conj(pg), want)
        elif name == 'death':
            k = min(1.0, t * 1.25)
            e = 1 - (1 - k) ** 3
            arms_down(1 - e)
            rot('Hips', X, math.radians(-82) * e)
            rot('Spine', X, math.radians(8) * e)
            rot('Head', X, math.radians(-20) * e)
            rot('LeftArm', Z, math.radians(35) * e)
            rot('RightArm', Z, -math.radians(35) * e)
            rot('LeftUpLeg', X, math.radians(-25) * e)
            rot('RightUpLeg', X, math.radians(-10) * e)
            rot('LeftLeg', X, math.radians(40) * e)
            rot('RightLeg', X, math.radians(15) * e)
            hips_off[1] = -(self.J['Hips'][1] - 0.075 * self.H) * e
            hips_off[2] = -0.12 * self.H * e
        return q, hips_off

    def _global_rot(self, q, bone):
        chain = []
        b = bone
        while b is not None:
            chain.append(b)
            b = dict(BONES)[b]
        g = np.array([0, 0, 0, 1.0])
        for b in reversed(chain):
            g = quat_mul(g, q[b])
        return g

    def animations(self):
        clips = [('idle', 2.4, 24, True), ('walk', 1.05, 24, True), ('run', 0.68, 20, True),
                 ('aim', 2.0, 12, True), ('death', 1.3, 26, False)]
        out = []
        for name, dur, n, loop in clips:
            frames = n + 1
            times = np.linspace(0, dur, frames)
            rots = {b: [] for b in BONE_NAMES}
            hips_t = []
            for i in range(frames):
                q, off = self._pose(name, i / n)
                for b in BONE_NAMES:
                    rots[b].append(q[b])
                hips_t.append(self.J['Hips'] + off)
            chans = []
            for b in BONE_NAMES:
                arr = np.array(rots[b])
                for i in range(1, len(arr)):
                    if arr[i] @ arr[i - 1] < 0:
                        arr[i] = -arr[i]
                if np.allclose(arr, [0, 0, 0, 1], atol=1e-6):
                    continue
                chans.append(dict(bone=BONE_INDEX[b], path='rotation', times=times, values=arr))
            chans.append(dict(bone=0, path='translation', times=times, values=np.array(hips_t)))
            out.append(dict(name=name, channels=chans))
        return out

    def _global(self, name, t):
        q, off = self._pose(name, t)
        G = {}
        for b, p in BONES:
            M = np.eye(4)
            M[:3, :3] = quat_to_matrix(q[b])
            M[:3, 3] = self.J[b] - (self.J[p] if p else 0)
            if b == 'Hips':
                M[:3, 3] = self.J[b] + off
            G[b] = M if p is None else G[p] @ M
        return G

    def posed_submeshes(self, submeshes, name, t):
        G = self._global(name, t)
        skin = np.stack([G[b] @ self.skeleton['inverse_bind'][i] for i, b in enumerate(BONE_NAMES)])
        out = []
        for sm in submeshes:
            V, N = sm['positions'], sm['normals']
            J, W = sm['joints'].astype(int), sm['weights']
            M = (skin[J] * W[..., None, None]).sum(1)
            Vh = np.concatenate([V, np.ones((len(V), 1))], 1)
            V2 = np.einsum('nij,nj->ni', M, Vh)[:, :3]
            N2 = np.einsum('nij,nj->ni', M[:, :3, :3], N)
            N2 /= np.maximum(np.linalg.norm(N2, axis=1, keepdims=True), 1e-9)
            d = dict(sm)
            d['positions'], d['normals'] = V2, N2
            out.append(d)
        return out

    def head_focus(self, P):
        hh = self.head_h
        lo = np.array([-0.6 * hh, self.H - hh * 1.15, -0.6 * hh])
        hi = np.array([0.6 * hh, self.H + 0.08 * hh, 0.6 * hh])
        return lo, hi


def _quat_conj(q):
    return np.array([-q[0], -q[1], -q[2], q[3]])


def _quat_from_to(a, b):
    a = np.asarray(a, float) / np.linalg.norm(a)
    b = np.asarray(b, float) / np.linalg.norm(b)
    c = np.cross(a, b)
    d = float(a @ b)
    if d < -0.9999:
        axis = np.cross(a, [1, 0, 0]) if abs(a[0]) < 0.9 else np.cross(a, [0, 1, 0])
        return axis_angle_quat(axis, math.pi)
    q = np.array([c[0], c[1], c[2], 1.0 + d])
    return q / np.linalg.norm(q)


def _euler_from_dir(d):
    return rot_y_to(d)
