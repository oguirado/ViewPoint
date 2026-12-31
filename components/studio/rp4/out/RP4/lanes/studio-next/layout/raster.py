"""Software ID rasteriser for the proxy soup (search tool). Final numbers come from Cycles masks."""
import math

import numpy as np

from snlayout_model import project

NEAR = 0.2
_X = {}
_Y = {}


def _centres(w, h):
    if w not in _X:
        _X[w] = np.arange(w) + 0.5
    if h not in _Y:
        _Y[h] = np.arange(h) + 0.5
    return _X[w], _Y[h]


def _clip(poly, near):
    """Sutherland-Hodgman clip of a camera-space polygon against the near plane (depth > near)."""
    out = []
    for a, b in zip(poly, poly[1:] + poly[:1]):
        da, db = -a[2], -b[2]
        ina, inb = da > near, db > near
        if ina:
            out.append(a)
        if ina != inb:
            t = (near - da) / (db - da)
            out.append(a + t * (b - a))
    return out


def render_ids(verts, faces, parts, cam, w, h, select=None, cull=True):
    """ID image (h, w) of part classes; `select` is a boolean over faces (solo masks)."""
    img = np.zeros((h, w), np.int32)
    zbuf = np.zeros((h, w))
    if select is not None:
        faces, parts = faces[select], parts[select]
    if len(faces) == 0:
        return img
    tri = verts[faces]
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    front = (np.einsum("ij,ij->i", normal, cam["pos"] - tri.mean(axis=1)) > 0) if cull else np.ones(len(faces), dtype=bool)
    cam_tri = (tri - cam["pos"]) @ cam["rot"]
    depth = -cam_tri[:, :, 2]
    front &= depth.max(axis=1) > NEAR
    whole = front & (depth.min(axis=1) > NEAR)
    whole_idx = np.nonzero(whole)[0]
    ct, cp = [cam_tri[whole_idx]], [parts[whole_idx]]
    extra_v, extra_p = [], []
    for i in np.nonzero(front & ~whole)[0]:
        poly = _clip([cam_tri[i, k] for k in range(3)], NEAR)
        for k in range(1, len(poly) - 1):
            extra_v.append([poly[0], poly[k], poly[k + 1]])
            extra_p.append(parts[i])
    if extra_v:
        ct.append(np.array(extra_v))
        cp.append(np.array(extra_p))
    cam_tri = np.vstack(ct)
    parts = np.concatenate(cp)
    z = -cam_tri[:, :, 2]
    f_px = cam["lens"] / 18.0 * (w / 2)
    tu = cam_tri[:, :, 0] / z * f_px + w / 2
    tv = h / 2 - cam_tri[:, :, 1] / z * f_px
    invz = 1.0 / z
    area = (tu[:, 1] - tu[:, 0]) * (tv[:, 2] - tv[:, 0]) - (tu[:, 2] - tu[:, 0]) * (tv[:, 1] - tv[:, 0])
    xs, ys = _centres(w, h)
    for i in np.nonzero(area != 0)[0]:
        x0, x1, x2 = tu[i]
        y0, y1, y2 = tv[i]
        xmin = max(int(math.floor(min(x0, x1, x2) - 0.5)), 0)
        xmax = min(int(math.ceil(max(x0, x1, x2) - 0.5)), w)
        ymin = max(int(math.floor(min(y0, y1, y2) - 0.5)), 0)
        ymax = min(int(math.ceil(max(y0, y1, y2) - 0.5)), h)
        if xmin >= xmax or ymin >= ymax:
            continue
        X = xs[xmin:xmax][None, :]
        Y = ys[ymin:ymax][:, None]
        w0 = (x1 - x0) * (Y - y0) - (y1 - y0) * (X - x0)
        w1 = (x2 - x1) * (Y - y1) - (y2 - y1) * (X - x1)
        w2 = (x0 - x2) * (Y - y2) - (y0 - y2) * (X - x2)
        inside = ((w0 >= 0) & (w1 >= 0) & (w2 >= 0)) | ((w0 <= 0) & (w1 <= 0) & (w2 <= 0))
        if not inside.any():
            continue
        # edge function of edge (k, k+1) is the barycentric weight of vertex k+2
        dep = (w1 * invz[i, 0] + w2 * invz[i, 1] + w0 * invz[i, 2]) / area[i]
        wz = zbuf[ymin:ymax, xmin:xmax]
        wi = img[ymin:ymax, xmin:xmax]
        upd = inside & (dep > wz)
        wz[upd] = dep[upd]
        wi[upd] = parts[i]
    return img
