"""Ruido de gradiente 3D (tipo Perlin) vectorizado con numpy."""
import numpy as np

_GRADS = np.array([
    [1, 1, 0], [-1, 1, 0], [1, -1, 0], [-1, -1, 0],
    [1, 0, 1], [-1, 0, 1], [1, 0, -1], [-1, 0, -1],
    [0, 1, 1], [0, -1, 1], [0, 1, -1], [0, -1, -1],
], dtype=np.float64)


def _hash(ix, iy, iz, seed):
    h = (ix * 73856093) ^ (iy * 19349663) ^ (iz * 83492791) ^ (seed * 2654435761)
    h = h & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    h = h ^ (h >> 16)
    return h % 12


def _fade(t):
    return t * t * t * (t * (t * 6 - 15) + 10)


def perlin(p, seed=0):
    """p: (N, 3). Devuelve valores aproximadamente en [-1, 1]."""
    p = np.asarray(p, dtype=np.float64)
    pi = np.floor(p)
    pf = p - pi
    pi = pi.astype(np.int64)
    u = _fade(pf)
    out = np.zeros(len(p))
    vals = {}
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                g = _GRADS[_hash(pi[:, 0] + dx, pi[:, 1] + dy, pi[:, 2] + dz, seed)]
                d = pf - np.array([dx, dy, dz])
                vals[(dx, dy, dz)] = (g * d).sum(1)
    x0 = vals[(0, 0, 0)] + u[:, 0] * (vals[(1, 0, 0)] - vals[(0, 0, 0)])
    x1 = vals[(0, 1, 0)] + u[:, 0] * (vals[(1, 1, 0)] - vals[(0, 1, 0)])
    x2 = vals[(0, 0, 1)] + u[:, 0] * (vals[(1, 0, 1)] - vals[(0, 0, 1)])
    x3 = vals[(0, 1, 1)] + u[:, 0] * (vals[(1, 1, 1)] - vals[(0, 1, 1)])
    y0 = x0 + u[:, 1] * (x1 - x0)
    y1 = x2 + u[:, 1] * (x3 - x2)
    out = y0 + u[:, 2] * (y1 - y0)
    return out


def fbm(p, octaves=4, seed=0, lacunarity=2.0, gain=0.5):
    p = np.asarray(p, dtype=np.float64)
    total = np.zeros(len(p))
    amp, freq, norm = 1.0, 1.0, 0.0
    for o in range(octaves):
        total += amp * perlin(p * freq + o * 17.31, seed + o * 101)
        norm += amp
        amp *= gain
        freq *= lacunarity
    return total / norm
