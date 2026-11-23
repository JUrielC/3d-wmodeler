"""Utilidades compartidas: errores, log, colores y rotaciones."""
import math
import re
import sys
import time
from pathlib import Path

import numpy as np

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
SKILL_DIR = SCRIPTS_DIR.parent
WORK_ROOT = SKILL_DIR / 'work'

_T0 = time.time()


class BuildError(Exception):
    """Error que el agente debe leer y corregir en la especificación."""


def log(msg):
    print(f'[{time.time() - _T0:6.1f}s] {msg}', flush=True)


def warn(msg):
    print(f'AVISO: {msg}', flush=True)


# ---------------------------------------------------------------- colores

_HEX = re.compile(r'^#?([0-9a-fA-F]{6})$')


def hex_to_srgb(value, where='color'):
    if isinstance(value, (list, tuple)) and len(value) == 3:
        arr = np.asarray(value, dtype=np.float64)
        if arr.max() > 1.0:
            arr = arr / 255.0
        return np.clip(arr, 0, 1)
    m = _HEX.match(str(value).strip())
    if not m:
        raise BuildError(f'{where}: "{value}" no es un color válido. Usa formato "#RRGGBB".')
    h = m.group(1)
    return np.array([int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)])


def srgb_to_linear(c):
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c):
    c = np.clip(np.asarray(c, dtype=np.float64), 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def saturation(rgb):
    mx, mn = max(rgb), min(rgb)
    return 0.0 if mx <= 1e-6 else (mx - mn) / mx


# ---------------------------------------------------------------- rotaciones

def euler_to_matrix(deg):
    """Euler XYZ en grados (primero X, luego Y, luego Z, ejes fijos del mundo)."""
    if deg is None:
        return np.eye(3)
    x, y, z = (math.radians(float(a)) for a in deg)
    cx, sx, cy, sy, cz, sz = math.cos(x), math.sin(x), math.cos(y), math.sin(y), math.cos(z), math.sin(z)
    rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return rz @ ry @ rx


def axis_angle_quat(axis, angle):
    axis = np.asarray(axis, dtype=np.float64)
    axis = axis / np.linalg.norm(axis)
    s = math.sin(angle / 2)
    return np.array([axis[0] * s, axis[1] * s, axis[2] * s, math.cos(angle / 2)])


def quat_mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return np.array([
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    ])


def quat_to_matrix(q):
    x, y, z, w = q
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])


def euler_quat(deg):
    """Cuaternión (x, y, z, w) equivalente a euler_to_matrix(deg)."""
    x, y, z = (math.radians(float(a)) for a in deg)
    q = axis_angle_quat([1, 0, 0], x)
    q = quat_mul(axis_angle_quat([0, 1, 0], y), q)
    q = quat_mul(axis_angle_quat([0, 0, 1], z), q)
    return q


def find_repo_root(start=None):
    p = Path(start or Path.cwd()).resolve()
    for cand in [p, *p.parents]:
        if (cand / 'package.json').exists() or (cand / '.git').exists():
            return cand
    return SKILL_DIR.parent.parent.parent if SKILL_DIR.parent.name == 'skills' else Path.cwd()


def die(msg, code=1):
    print(f'ERROR: {msg}', file=sys.stderr, flush=True)
    sys.exit(code)
