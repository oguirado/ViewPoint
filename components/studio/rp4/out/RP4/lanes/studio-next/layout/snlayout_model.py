"""SN-C-LAYOUT dimensioned proxy: SET, cap mechanism, GemDroid proxy, motion stub, cameras.

Pure numpy. Blender objects are built from these same arrays (blend_build.py), and the
software rasteriser (raster.py) consumes the triangle soup, so search and package share
one geometry. Units: metres, Z up. SET dims follow the qualified E2E-SET contract; robot
dims were measured on the frozen incumbent take (see UPSTREAM in LAYOUT.json).
"""
import json
import math

import numpy as np

W_PX, H_PX = 1920, 1080
FPS, LAST_FRAME = 24, 288
SENSOR_MM = 36.0

# ---- part classes used by every mask and metric -------------------------------------------
BG, SET, SCREEN, BODY, ARM, HAND, CAP = 1, 2, 3, 4, 5, 6, 7
PART_NAME = {BG: "bg", SET: "set", SCREEN: "screen", BODY: "body", ARM: "arm", HAND: "hand", CAP: "cap"}
ID_COLOUR = {BG: (1, 1, 1), SET: (1, 0, 1), SCREEN: (0, 1, 0), BODY: (0, 1, 1),
             ARM: (0, 0, 1), HAND: (1, 0, 0), CAP: (1, 1, 0)}

# ---- SET contract (E2E-SET/SET.json) --------------------------------------------------------
CAP_REST = np.array([0.22, 0.100, 1.05])      # cap face centre at rest (this package)
HAND_CONTACT = np.array([0.22, 0.100, 0.955])  # glove end-face centre at contact (95 mm below the cap centre)
CAP_AXIS = np.array([0.0, 1.0, 0.0])          # inward travel axis (world +Y)
CAP_TRAVEL = 0.038                            # qualified stroke [CITED]
MARKERS = {"APPROACH": 1, "PLANT_AND_JAB": 121, "HAND_CONTACT": 163, "BUTTON_BOTTOMED": 169,
           "PLAY_HOLD_END": 172, "BUTTON_RELEASED": 180, "RECOVERY_AND_SCREEN": 193}

# ---- cap mechanism (independently authored; local frame +Z = CAP_AXIS, origin = CAP_REST) ----
CAP_R, CAP_LEN, CAP_CHAMFER = 0.170, 0.110, 0.012
COLLAR_BORE, COLLAR_OUT, LIP_Z, COLLAR_BACK = 0.178, 0.210, 0.050, 0.202
GLYPH = ((0.100, 0.120), (0.000, 0.075), (0.100, 0.030))                 # PLAY triangle, upper-left of the face as seen from CAM_M (local x = -world x)
BRACKET = ((0.26, 0.44), (0.302, 0.364), (0.95, 1.15))                     # plate joining housing back to the TV

# ---- GemDroid proxy (rest, facing +X, origin on the floor under the pelvis joint) -----------
ROBOT = {
    "pelvis_z": 0.443,
    "torso": ((-0.46, 0.476), (-0.469, 0.469), (0.364, 1.145)),
    "dome": (1.142, 0.436, 0.44, 0.656),                 # base z (3 mm into the torso top), semi-x, semi-y, height
    "shoulder": (-0.011, -0.565, 1.055), "elbow": (-0.011, -0.682, 0.852),
    "L_upper": 0.234, "L_fore": 0.19, "L_glove": 0.172,
    "r_upper": 0.105, "r_fore": 0.107, "glove": (0.23, 0.218, 0.172),
    "hip": (0.0, 0.19, 0.389), "L_leg": 0.30, "ankle_z": 0.089, "r_leg": 0.11,
    "boot": (0.232, 0.234, 0.194),                      # forward depth, width, height
}
RIGHT, LEFT = "R", "L"
SETTLE_TWIST = 2.0                                   # resting torso twist after the walk


def unit(vector):
    vector = np.asarray(vector, dtype=float)
    return vector / np.linalg.norm(vector)


def rot_z(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def axis_frame(axis, up=(0.0, 0.0, 1.0)):
    """Rotation whose local +Z is `axis`, local +Y as close to `up` as possible."""
    z = unit(axis)
    up = np.asarray(up, dtype=float)
    if abs(float(np.dot(z, unit(up)))) > 0.98:
        up = np.array([0.0, 1.0, 0.0]) if abs(z[1]) < 0.9 else np.array([1.0, 0.0, 0.0])
    y = unit(up - np.dot(up, z) * z)
    x = np.cross(y, z)
    return np.column_stack([x, y, z])


def mat(rot=None, pos=(0.0, 0.0, 0.0)):
    m = np.eye(4)
    if rot is not None:
        m[:3, :3] = rot
    m[:3, 3] = pos
    return m


# ---- triangle soup ----------------------------------------------------------------------------
def _outward(verts, faces):
    """Flip windings so face normals point away from the shape centre (convex shapes only)."""
    tri = verts[faces]
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    centre = verts.mean(axis=0)
    reference = tri.mean(axis=1) - centre
    flip = np.einsum("ij,ij->i", normal, reference) < 0
    faces = faces.copy()
    faces[flip] = faces[flip][:, [0, 2, 1]]
    return faces


def box(size, open_back=False):
    """Axis-aligned box; open_back drops the -Z face (glove at the wrist line)."""
    hx, hy, hz = (s / 2 for s in size)
    v = np.array([[x, y, z] for x in (-hx, hx) for y in (-hy, hy) for z in (-hz, hz)])  # 4*ix + 2*iy + iz
    quads = ((0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5))
    f = []
    for a, b, c, d in quads:
        f += [(a, b, c), (a, c, d)]
    f = np.array(f, dtype=np.int64)
    f = _outward(v, f)
    if open_back:
        tri = v[f]
        normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        f = f[normal[:, 2] > -1e-9]
    return v, f


def revolve(profile, segments=48):
    """Revolve an (r, z) profile about local Z; r == 0 makes a pole. Windings come out outward."""
    verts, rings = [], []
    for r, z in profile:
        if r <= 1e-9:
            rings.append([len(verts)])
            verts.append((0.0, 0.0, z))
        else:
            ring = []
            for i in range(segments):
                a = 2 * math.pi * i / segments
                ring.append(len(verts))
                verts.append((r * math.cos(a), r * math.sin(a), z))
            rings.append(ring)
    faces = []
    for low, high in zip(rings, rings[1:]):
        if len(low) == 1 and len(high) == 1:
            continue
        if len(low) == 1:
            faces += [(low[0], high[(i + 1) % segments], high[i]) for i in range(segments)]
        elif len(high) == 1:
            faces += [(low[i], low[(i + 1) % segments], high[0]) for i in range(segments)]
        else:
            for i in range(segments):
                j = (i + 1) % segments
                faces += [(low[i], low[j], high[j]), (low[i], high[j], high[i])]
    return np.array(verts, dtype=float), np.array(faces, dtype=np.int64)


def prism(points2d, depth):
    """Triangle prism in the local XY plane; front face at z = -depth (outward, toward the viewer), back at z = 0."""
    n = len(points2d)
    v = np.array([(x, y, -depth) for x, y in points2d] + [(x, y, 0.0) for x, y in points2d])
    f = []
    for i in range(1, n - 1):
        f += [(0, i + 1, i), (n, n + i, n + i + 1)]
    for i in range(n):
        j = (i + 1) % n
        f += [(i, j, n + j), (i, n + j, n + i)]
    f = np.array(f, dtype=np.int64)
    return v, _outward(v, f)


class Primitive:
    __slots__ = ("name", "part", "verts", "faces", "matrix", "bevel", "smooth", "role", "in_solo")

    def __init__(self, name, part, mesh, matrix=None, bevel=0.0, smooth=False, role=None, in_solo=True):
        self.name, self.part = name, part
        self.verts, self.faces = mesh
        self.matrix = np.eye(4) if matrix is None else np.asarray(matrix, dtype=float)
        self.bevel, self.smooth, self.role, self.in_solo = bevel, smooth, role, in_solo

    def world(self):
        return (self.matrix[:3, :3] @ self.verts.T).T + self.matrix[:3, 3]


def cap_frame_matrix(travel=0.0, origin=CAP_REST, axis=CAP_AXIS):
    return mat(axis_frame(axis), np.asarray(origin, dtype=float) + travel * unit(axis))


def build_set():
    """Static SET primitives: TV + stand at the qualified dims; pod, collar, room authored here."""
    prims = []

    def add(name, part, centre, size, bevel=0.0):
        prims.append(Primitive(name, part, box(size), mat(None, centre), bevel))

    add("Floor", BG, (0.0, 0.0, -0.072), (16.0, 14.0, 0.144))
    add("Back wall", BG, (0.0, 2.31, 2.504), (15.0, 0.18, 5.0))
    add("Left wall", BG, (-3.42, -2.63, 2.5), (0.18, 10.0, 5.0))
    add("Back skirting", BG, (0.0, 2.194, 0.079), (14.0, 0.044, 0.158), 0.004)
    add("Left skirting", BG, (-3.309, -2.596, 0.079), (0.042, 9.64, 0.158), 0.004)
    add("CRT cabinet", SET, (0.935, 0.694, 1.12), (1.03, 0.66, 0.666), 0.10)
    add("CRT rear housing", SET, (0.935, 1.005, 1.13), (0.78, 0.47, 0.51), 0.12)
    add("CRT front trim", SET, (0.935, 0.365, 1.114), (0.969, 0.125, 0.597), 0.06)
    add("CRT glass gasket", SET, (0.935, 0.317, 1.157), (0.827, 0.057, 0.502), 0.025)
    screen = (np.array([[x, 0.277, z] for x in (0.552, 1.318) for z in (0.935, 1.379)]),
             np.array([[0, 2, 3], [0, 3, 1]], dtype=np.int64))   # normal -Y, toward the audience
    prims.append(Primitive("CRT Screen", SCREEN, screen, role="screen"))
    add("Stand deck", SET, (0.819, 0.602, 0.746), (1.56, 0.87, 0.084), 0.012)
    add("Stand lower shelf", SET, (0.819, 0.611, 0.244), (1.44, 0.71, 0.042), 0.008)
    for i, (x, y) in enumerate(((0.19, 0.2925), (0.19, 0.923), (1.4475, 0.2925), (1.4475, 0.923))):
        add(f"Stand upright {i}", SET, (x, y, 0.365), (0.052, 0.055, 0.696), 0.004)
        add(f"Stand foot {i}", SET, (x, y, 0.021), (0.078, 0.083, 0.042), 0.006)
    add("PLAY bracket", SET, tuple((lo + hi) / 2 for lo, hi in BRACKET), tuple(hi - lo for lo, hi in BRACKET), 0.008)
    housing = revolve([(COLLAR_BORE, LIP_Z), (COLLAR_OUT, LIP_Z), (COLLAR_OUT, COLLAR_BACK),
                       (0.0, COLLAR_BACK), (0.0, COLLAR_BACK - 0.006), (COLLAR_BORE, COLLAR_BACK - 0.006),
                       (COLLAR_BORE, LIP_Z)], 64)
    prims.append(Primitive("PLAY housing", SET, housing, cap_frame_matrix(), 0.0, True, "collar"))
    return prims


def cap_primitives(travel=0.0):
    face = cap_frame_matrix(travel=travel)
    cap = revolve([(0.0, 0.0), (CAP_R - CAP_CHAMFER, 0.0), (CAP_R, CAP_CHAMFER), (CAP_R, CAP_LEN - CAP_CHAMFER),
                   (CAP_R - CAP_CHAMFER, CAP_LEN), (0.0, CAP_LEN)], 64)
    return [Primitive("PLAY cap", CAP, cap, face, 0.0, True, "cap"),
            Primitive("PLAY glyph", CAP, prism(GLYPH, 0.004), face, 0.0, False, "glyph")]


# ---- robot proxy --------------------------------------------------------------------------------
def two_bone(shoulder, target, l1, l2, pole):
    """Elbow for a 2-bone chain. Returns (elbow, clamped reach, true distance)."""
    d = np.asarray(target, dtype=float) - np.asarray(shoulder, dtype=float)
    dist = float(np.linalg.norm(d))
    reach = min(max(dist, abs(l1 - l2) + 1e-4), l1 + l2 - 1e-4)
    dh = d / dist if dist > 1e-9 else np.array([0.0, 0.0, -1.0])
    a = (l1 * l1 - l2 * l2 + reach * reach) / (2 * reach)
    h = math.sqrt(max(l1 * l1 - a * a, 0.0))
    p = np.asarray(pole, dtype=float)
    side = p - np.dot(p, dh) * dh
    if np.linalg.norm(side) < 1e-6:
        side = np.array([0.0, 0.0, -1.0]) - dh[2] * dh
    return np.asarray(shoulder, dtype=float) + a * dh + h * unit(side), reach, dist


def capsule_mesh(radius, length, flat_top=False, steps=6, segments=24):
    """Metre capsule along local Z: pole at -radius, cylinder 0..length; round or flat top."""
    profile = [(0.0, -radius)]
    profile += [(radius * math.sin(math.pi / 2 * k / steps), -radius * math.cos(math.pi / 2 * k / steps))
                for k in range(1, steps + 1)]
    if flat_top:
        profile += [(radius, length), (0.0, length)]
    else:
        profile += [(radius * math.cos(math.pi / 2 * k / steps), length + radius * math.sin(math.pi / 2 * k / steps))
                    for k in range(1, steps + 1)]
        profile[-1] = (0.0, length + radius)
    return revolve(profile, segments)


def capsule_between(name, part, start, end, radius, role=None, flat_top=False):
    start, end = np.asarray(start, dtype=float), np.asarray(end, dtype=float)
    length = float(np.linalg.norm(end - start))
    return Primitive(name, part, capsule_mesh(radius, length, flat_top), mat(axis_frame(end - start), start), 0.0, True, role)


def dome_mesh():
    base, rx, ry, h = ROBOT["dome"]
    rings = 10
    # quarter ellipsoid: phi = 0 at the base rim (r = 1), phi = 90 deg at the pole (r = 0)
    profile = [(math.cos(math.pi / 2 * k / rings), base + h * math.sin(math.pi / 2 * k / rings))
               for k in range(rings + 1)]
    profile[0], profile[-1] = (1.0, base), (0.0, base + h)
    v, f = revolve(profile, 40)
    return v * np.array([rx, ry, 1.0]), f


class Pose:
    def __init__(self, root_xy, yaw, feet, twist=0.0, lean=(0.0, 0.0), hand=None, hand_dir=None,
                 acting=RIGHT, pole=None):
        self.root_xy, self.yaw = tuple(root_xy), yaw
        self.feet = feet                      # {"R": (x, y, yaw, lift), "L": (x, y, yaw, lift)} world
        self.twist, self.lean = twist, tuple(lean)
        self.hand, self.hand_dir = hand, hand_dir
        self.acting, self.pole = acting, pole
        self.reach = {}


def robot_primitives(pose):
    """Dimensioned proxy in one pose; every part is a rigid Primitive with a world matrix."""
    r = ROBOT
    pz = r["pelvis_z"]
    yaw = rot_z(pose.yaw)
    hips = {s: np.array([pose.root_xy[0], pose.root_xy[1], pz - 0.054])
            + yaw @ np.array([r["hip"][0], sy * r["hip"][1], 0.0]) for s, sy in ((RIGHT, -1.0), (LEFT, 1.0))}
    pelvis = np.array([pose.root_xy[0], pose.root_xy[1], pelvis_height(pose.root_xy, pose.yaw, pose.feet)])
    hips = {s: h - np.array([0.0, 0.0, pz - pelvis[2]]) for s, h in hips.items()}
    lean = lean_rotation(*pose.lean)
    torso_rot = yaw @ rot_z(pose.twist) @ lean
    drop = pz - pelvis[2]

    def torso_point(local):
        return pelvis + torso_rot @ np.array(local, dtype=float)

    prims = []
    (tx0, tx1), (ty0, ty1), (tz0, tz1) = r["torso"]
    prims.append(Primitive("Torso", BODY, box((tx1 - tx0, ty1 - ty0, tz1 - tz0)),
                           mat(torso_rot, torso_point(((tx0 + tx1) / 2, 0.0, (tz0 + tz1) / 2 - drop))), 0.03))
    prims.append(Primitive("Dome", BODY, dome_mesh(), mat(torso_rot, torso_point((0.004, 0.0, -drop))), 0.0, True))
    for s, sy in ((RIGHT, -1.0), (LEFT, 1.0)):
        foot = pose.feet[s]
        ankle = np.array([foot[0], foot[1], r["ankle_z"] + foot[3]])
        prims.append(capsule_between(f"Leg {s}", BODY, hips[s], ankle, r["r_leg"], "leg"))
        fd, fw, fh = r["boot"]
        fy = math.radians(foot[2])
        prims.append(Primitive(f"Boot {s}", BODY, box((fd, fw, fh)),
                               mat(rot_z(foot[2]), (foot[0] + 0.012 * math.cos(fy), foot[1] + 0.012 * math.sin(fy), fh / 2 + foot[3])), 0.03))
    for side, sign in ((RIGHT, -1.0), (LEFT, 1.0)):
        shoulder = torso_point((r["shoulder"][0], sign * abs(r["shoulder"][1]), r["shoulder"][2] - pz))
        if side != pose.acting or pose.hand is None:
            elbow = torso_point((r["elbow"][0], sign * abs(r["elbow"][1]), r["elbow"][2] - pz))
            fore_end = elbow + torso_rot @ np.array([0.0, 0.0, -r["L_fore"]])
            direction = torso_rot @ np.array([0.0, 0.0, -1.0])
        else:
            direction = unit(pose.hand_dir)
            wrist = np.asarray(pose.hand, dtype=float) - r["L_glove"] * direction
            pole = pose.pole if pose.pole is not None else torso_rot @ np.array([0.8, sign * 0.3, -0.8])
            elbow, reach, dist = two_bone(shoulder, wrist, r["L_upper"], r["L_fore"], pole)
            pose.reach[side] = {"shoulder": shoulder, "wrist": wrist, "elbow": elbow,
                                "reach_m": round(reach, 4), "target_distance_m": round(dist, 4),
                                "clamped": bool(dist > reach + 1e-6)}
            fore_end = elbow + unit(wrist - elbow) * r["L_fore"]
        axis = unit(fore_end - elbow)
        prims.append(capsule_between(f"Upper arm {side}", ARM, shoulder, elbow, r["r_upper"], "upper"))
        prims.append(capsule_between(f"Forearm {side}", ARM, elbow, fore_end + axis * 0.001, r["r_fore"], "fore", True))
        gx, gy, gz = r["glove"]
        up = np.array([1.0, 0.0, 0.0]) if abs(float(direction[2])) > 0.95 else np.array([0.0, 0.0, 1.0])
        frame = mat(axis_frame(direction, up), fore_end)
        glove_part = HAND if side == pose.acting else ARM      # only the acting glove is "hand"
        prims.append(Primitive(f"Glove {side}", glove_part, box((gy, gx, gz), True),
                               frame @ mat(None, (0.0, 0.0, gz / 2)), 0.03))
        # wrist plate closes the open back; it is excluded from the hand's solo reference
        prims.append(Primitive(f"Glove {side} wrist", glove_part, box((gy, gx, 0.0002)),
                               frame @ mat(None, (0.0, 0.0, -0.0009)), 0.0, False, None, False))
    return prims


# ---- easing -------------------------------------------------------------------------------------
def lean_rotation(lx_deg, ly_deg):
    lx, ly = math.radians(lx_deg), math.radians(ly_deg)
    lean = np.array([[1, 0, 0], [0, math.cos(lx), -math.sin(lx)], [0, math.sin(lx), math.cos(lx)]])
    return lean @ np.array([[math.cos(ly), 0, math.sin(ly)], [0, 1, 0], [-math.sin(ly), 0, math.cos(ly)]])


def sign_of(side):
    return 1.0 if side == LEFT else -1.0


def pelvis_height(root_xy, yaw_deg, feet):
    """Pelvis-joint height that lets the longer leg reach its planted ankle (feet lift ignored)."""
    r = ROBOT
    yaw = rot_z(yaw_deg)
    worst = 0.0
    for s, sy in ((RIGHT, -1.0), (LEFT, 1.0)):
        hip = np.array([root_xy[0], root_xy[1], r["pelvis_z"] - 0.054]) + yaw @ np.array([r["hip"][0], sy * r["hip"][1], 0.0])
        ankle = np.array([feet[s][0], feet[s][1], r["ankle_z"] + feet[s][3]])
        worst = max(worst, float(np.linalg.norm((ankle - hip)[:2])))
    return min(r["pelvis_z"], r["ankle_z"] + 0.054 + math.sqrt(max(r["L_leg"] ** 2 - worst ** 2, 0.04)))


def clamp01(t):
    return min(max(t, 0.0), 1.0)


def smoothstep(t):
    t = clamp01(t)
    return t * t * (3 - 2 * t)


def ease_in(t, power=2.0):
    return clamp01(t) ** power


def slerp(a, b, t):
    a, b = unit(a), unit(b)
    ang = math.acos(min(max(float(np.dot(a, b)), -1.0), 1.0))
    if ang < 1e-6:
        return unit(a * (1 - t) + b * t)
    return unit((math.sin((1 - t) * ang) * a + math.sin(t * ang) * b) / math.sin(ang))


def bezier(p0, p1, p2, p3, t):
    return ((1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t * t * p2 + t ** 3 * p3)


# ---- motion stub (performance contract stub; the performance unit replaces it) ------------------
BASE_MOTION = {
    "name": "PERF_STUB_v1",
    "arm": LEFT,
    "contact_point": [0.22, 0.10, 0.955],      # glove end-face centre at the contact frame (world)
    "plant_yaw": -30.0, "walk_len": 1.70, "shoulder_bearing_deg": 200.0, "reach_m": 0.40,
    "stance": {"R": (0.20, -0.19), "L": (-0.20, 0.19)},            # (forward, left) in the plant frame
    "antic_frame": 150, "contact": 163, "bottomed": 169, "hold_end": 172, "release": 180, "settle": 205,
    "walk_end": 121, "antic_ramp": 14.0,
    "antic_offset": (-0.06, -0.30, 0.10),     # glove end relative to CAP_REST at anticipation (world)
    "press_twist": 4.0, "antic_twist": -5.0, "press_lean": (2.0, 6.0),
    "release_offset": (-0.08, -0.30, 0.10),   # glove end relative to CAP_REST at the release frame
    "jab_power": 2.0, "straight_run": 0.14, "hover_frames": 0, "hover_gap": 0.004,
    "pole": None, "screen_on": 193,
}


def make_motion(**overrides):
    motion = json.loads(json.dumps(BASE_MOTION))
    motion.update(overrides)
    motion["plant_xy"] = list(plant_for(motion))
    return motion


def torso_rotation(motion, twist):
    return rot_z(motion["plant_yaw"]) @ rot_z(twist) @ lean_rotation(*motion["press_lean"])


def plant_for(motion):
    """Root (x, y) that puts the acting shoulder `reach_m` from the wrist-line point at contact.

    `shoulder_bearing_deg` is the world bearing (from +X) from the wrist-line point to the shoulder.
    """
    sign = 1.0 if motion["arm"] == LEFT else -1.0
    offset = np.array([ROBOT["shoulder"][0], sign * abs(ROBOT["shoulder"][1]), ROBOT["shoulder"][2] - ROBOT["pelvis_z"]])
    rot = torso_rotation(motion, motion["press_twist"])
    wrist = np.array(motion["contact_point"], dtype=float) - ROBOT["L_glove"] * unit(CAP_AXIS)
    vertical = float((rot @ offset)[2])
    horizontal = math.sqrt(max(motion["reach_m"] ** 2 - (vertical - (wrist[2] - 0.40)) ** 2, 0.01))
    bearing = math.radians(motion["shoulder_bearing_deg"])
    shoulder = np.array([wrist[0] + horizontal * math.cos(bearing), wrist[1] + horizontal * math.sin(bearing), 0.0])
    return [round(float(v), 4) for v in (shoulder - (rot @ offset))[:2]]


def start_xy(motion):
    yaw = math.radians(motion["plant_yaw"])
    return (motion["plant_xy"][0] - motion["walk_len"] * math.cos(yaw),
            motion["plant_xy"][1] - motion["walk_len"] * math.sin(yaw))


def motion_pose(motion, frame):
    """Robot Pose for one frame of a motion description."""
    c, a = np.array(motion["contact_point"], dtype=float), unit(CAP_AXIS)
    up = np.array([0.0, 0.0, 1.0])
    plant = np.array([*motion["plant_xy"], 0.0])
    yaw0 = motion["plant_yaw"]
    yaw = rot_z(yaw0)
    f_antic, f_c, f_b, f_h, f_r, f_set = (motion[k] for k in ("antic_frame", "contact", "bottomed", "hold_end", "release", "settle"))
    walk_end, ramp = motion["walk_end"], motion["antic_ramp"]
    begin = np.array([*start_xy(motion), 0.0])
    steps = 6

    # root, feet
    feet = {}
    if frame <= walk_end:
        u = smoothstep((frame - 1) / max(walk_end - 1, 1))
        root = begin * (1 - u) + plant * u
        span = walk_end - 1
        for side, first in ((RIGHT, 0), (LEFT, 1)):
            local = yaw @ np.array([motion["stance"][side][0], motion["stance"][side][1], 0.0])
            at, height = begin + local, 0.0
            for k in (k for k in range(steps) if k % 2 == first):
                k0, k1 = k * span / steps + 1, (k + 1) * span / steps + 1
                u_end = smoothstep((k1 - 1) / span)
                landing = begin * (1 - u_end) + plant * u_end + local
                if frame >= k1:
                    at = landing
                elif frame > k0:
                    w = smoothstep((frame - k0) / (k1 - k0))
                    at = at * (1 - w) + landing * w
                    height = 0.07 * math.sin(math.pi * w)
                    break
                else:
                    break
            feet[side] = (float(at[0]), float(at[1]), yaw0, height)
        root[2] = -0.012 * abs(math.sin(u * math.pi * steps))
    else:
        root = plant.copy()
        for side in (RIGHT, LEFT):
            p = plant + yaw @ np.array([motion["stance"][side][0], motion["stance"][side][1], 0.0])
            feet[side] = (float(p[0]), float(p[1]), yaw0, 0.0)

    # torso twist / lean
    twist = lx = ly = 0.0
    if frame > walk_end:
        twist = SETTLE_TWIST * smoothstep((frame - walk_end) / 20.0)
    if f_antic - ramp <= frame <= f_antic:
        w = smoothstep((frame - (f_antic - ramp)) / ramp)
        twist = twist * (1 - w) + motion["antic_twist"] * w
    elif f_antic < frame <= f_c:
        w = ease_in((frame - f_antic) / (f_c - f_antic), 1.4)
        twist = motion["antic_twist"] * (1 - w) + motion["press_twist"] * w
        lx, ly = (v * w for v in motion["press_lean"])
    elif f_c < frame <= f_h:
        twist, (lx, ly) = motion["press_twist"], motion["press_lean"]
    elif f_h < frame <= f_set:
        w = smoothstep((frame - f_h) / (f_set - f_h))
        twist = motion["press_twist"] * (1 - w) + SETTLE_TWIST * w
        lx, ly = motion["press_lean"][0] * (1 - w), motion["press_lean"][1] * (1 - w)

    # acting glove end point and direction
    c = np.array(motion["contact_point"], dtype=float)
    antic = c + np.array(motion["antic_offset"], dtype=float)
    release = c + np.array(motion["release_offset"], dtype=float)
    down = np.array([0.0, 0.0, -1.0])
    ready = unit(a + 0.35 * up)
    rot = rot_z(yaw0) @ rot_z(twist) @ lean_rotation(lx, ly)
    hang = (np.array([root[0], root[1], pelvis_height(root[:2], yaw0, feet)])
            + rot @ (np.array([ROBOT["elbow"][0], sign_of(motion["arm"]) * abs(ROBOT["elbow"][1]), ROBOT["elbow"][2] - ROBOT["pelvis_z"]])
                     + np.array([0.0, 0.0, -(ROBOT["L_fore"] + ROBOT["L_glove"])])))
    hang_dir = rot @ down
    hand = direction = None
    if f_antic - ramp <= frame <= f_set:
        if frame <= f_antic:
            w = smoothstep((frame - (f_antic - ramp)) / ramp)
            hand, direction = hang * (1 - w) + antic * w, slerp(hang_dir, ready, w)
        elif frame <= f_c:
            w = ease_in((frame - f_antic) / (f_c - f_antic), motion["jab_power"])
            p0, p3 = antic, c
            p2 = p3 - a * motion["straight_run"]
            p1 = p0 + unit(p2 - p0) * 0.12
            hand, direction = bezier(p0, p1, p2, p3, w), slerp(ready, a, smoothstep(w * 1.6))
            hover = motion.get("hover_frames", 0)
            if hover and frame > f_c - hover:
                hand, direction = c - a * motion["hover_gap"], a
        elif frame <= f_h:
            t = 0.0 if frame <= f_c else CAP_TRAVEL * smoothstep((frame - f_c) / max(f_b - f_c, 1))
            hand, direction = c + a * t, a
        else:
            w = smoothstep((frame - f_h) / (f_r - f_h))
            w2 = smoothstep((frame - f_r) / (f_set - f_r))
            hand = (c + a * CAP_TRAVEL) * (1 - w) + release * w
            hand = hand * (1 - w2) + hang * w2
            direction = slerp(slerp(a, ready, w), hang_dir, w2)
    pose = Pose(root[:2], yaw0, feet, twist, (lx, ly), hand, direction, motion["arm"])
    if motion.get("pole") is not None:
        pose.pole = np.array(motion["pole"], dtype=float)
    return pose


def cap_travel_at(motion, frame):
    f_c, f_b, f_h, f_r = motion["contact"], motion["bottomed"], motion["hold_end"], motion["release"]
    if frame < f_c:
        return 0.0
    if frame <= f_h:
        return CAP_TRAVEL * smoothstep((frame - f_c) / max(f_b - f_c, 1))
    if frame <= f_r:
        return CAP_TRAVEL * (1 - smoothstep((frame - f_h) / max(f_r - f_h, 1)))
    return 0.0


def scene_primitives(motion, frame):
    prims = build_set() + cap_primitives(cap_travel_at(motion, frame)) + robot_primitives(motion_pose(motion, frame))
    return prims


def soup(prims):
    """Flatten primitives: world verts, triangles, part class, owner index and solo-reference flag."""
    verts, faces, parts, owner, ref = [], [], [], [], []
    offset = 0
    for i, prim in enumerate(prims):
        w = prim.world()
        verts.append(w)
        faces.append(prim.faces + offset)
        parts.append(np.full(len(prim.faces), prim.part, dtype=np.int32))
        owner.append(np.full(len(prim.faces), i, dtype=np.int32))
        ref.append(np.full(len(prim.faces), prim.in_solo, dtype=bool))
        offset += len(w)
    return np.vstack(verts), np.vstack(faces), np.concatenate(parts), np.concatenate(owner), np.concatenate(ref)


# ---- cameras ------------------------------------------------------------------------------------
def camera_matrix(target, theta_deg, elev_deg, dist, lens_mm=40.0):
    """Camera on a sphere about `target`; theta from world -Y toward +X, elev above the horizon."""
    t, e = math.radians(theta_deg), math.radians(elev_deg)
    offset = dist * np.array([math.sin(t) * math.cos(e), -math.cos(t) * math.cos(e), math.sin(e)])
    pos = np.asarray(target, dtype=float) + offset
    rot = rot_z(theta_deg) @ np.array([[1, 0, 0], [0, math.cos(math.pi / 2 - e), -math.sin(math.pi / 2 - e)],
                                       [0, math.sin(math.pi / 2 - e), math.cos(math.pi / 2 - e)]])
    world_to_cam = np.eye(4)
    world_to_cam[:3, :3] = rot.T
    world_to_cam[:3, 3] = -rot.T @ pos
    return {"pos": pos, "rot": rot, "euler": (math.pi / 2 - e, 0.0, t), "theta": theta_deg, "elev": elev_deg,
            "dist": dist, "lens": lens_mm, "target": np.asarray(target, dtype=float), "world_to_cam": world_to_cam}


def camera_direct(pos, euler, lens_mm, name="CAM"):
    """Camera from a Blender XYZ Euler (radians) and position; rot = Rz.Ry.Rx as Blender applies it."""
    ex, ey, ez = euler
    rx = np.array([[1, 0, 0], [0, math.cos(ex), -math.sin(ex)], [0, math.sin(ex), math.cos(ex)]])
    ry = np.array([[math.cos(ey), 0, math.sin(ey)], [0, 1, 0], [-math.sin(ey), 0, math.cos(ey)]])
    rot = rot_z(math.degrees(ez)) @ ry @ rx
    pos = np.asarray(pos, dtype=float)
    world_to_cam = np.eye(4)
    world_to_cam[:3, :3] = rot.T
    world_to_cam[:3, 3] = -rot.T @ pos
    return {"name": name, "pos": pos, "rot": rot, "euler": tuple(euler), "lens": lens_mm, "world_to_cam": world_to_cam,
            "theta": None, "elev": None, "dist": None, "target": None}


def project(cam, points, w=W_PX, h=H_PX):
    """World points -> pixel (u from left, v from top) and view depth. Matches Blender AUTO sensor fit."""
    pc = (np.asarray(points, dtype=float) - cam["pos"]) @ cam["rot"]
    z = -pc[:, 2]
    f_px = cam["lens"] / (SENSOR_MM / 2) * (w / 2)
    return pc[:, 0] / z * f_px + w / 2, h / 2 - pc[:, 1] / z * f_px, z
