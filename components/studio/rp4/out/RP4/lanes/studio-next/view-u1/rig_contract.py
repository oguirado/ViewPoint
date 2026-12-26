"""Shared names and spatial conventions for the GemDroid scene."""
from math import degrees
from mathutils import Vector

ARMATURE = "Armature"
ROOT_BONE = "bone_0"
TORSO = "bone_2"
HEAD = "bone_5"
EYES = {side: (f"VIEW | {side} ocular", f"FACE | {side} eye") for side in ("Right", "Left")}
DOME = "Dome | continuous enameled shell"
VISOR = "FACE | curved instrument visor"
NECK = "Articulated neck seat"
JEWELS = tuple(f"{side} visor | sealed beveled jewel" for side in EYES)
ANTENNAS = tuple(f"{side} antenna | {part}" for side in EYES
                 for part in ("machined stem", "rounded star"))
FACE_MESHES = (VISOR, "FACE | smile phosphor", *(f"{eye} recess" for _, eye in EYES.values()))
HEAD_MESHES = (DOME, NECK, *ANTENNAS, *JEWELS, *FACE_MESHES)
UP = Vector((0, 0, 1))
FRONT = Vector((-.951, -.309, 0)).normalized()
GIMBAL = Vector((0, .003, 1.171))
EYE_CUE, HEAD_CUE, TORSO_CUE = 145, 150, 156
HOLD = (174, 193)
RELEASE = 202
EYE_LIMIT, HEAD_LIMIT, TORSO_LIMIT = 46.0, 35.0, 10.0
HOLD_ERROR = 1.0

# Each Cryptomatte mask holds the coverage of one or more named objects.
MASK_GROUPS = {
    "head": (DOME, NECK, *ANTENNAS),
    "visor": (*JEWELS, *FACE_MESHES),
    "eye-right": (EYES["Right"][1],),
    "eye-left": (EYES["Left"][1],),
}

COVERAGE_OUTPUTS = (*MASK_GROUPS, "dome-aov")
DOME_AOV = "VIEW Dome Coverage"


def cap_location(scene, graph):
    """World position of the center of the evaluated front face of the PLAY cap."""
    cap = scene.objects["PLAY Button"].evaluated_get(graph)
    front = min(vertex.co.z for vertex in cap.data.vertices)
    points = [vertex.co for vertex in cap.data.vertices if vertex.co.z < front + 1e-5]
    return cap.matrix_world @ (sum(points, Vector((0, 0, 0))) / len(points))


def flatten(matrix):
    return [value for row in matrix for value in row]


def rotation_angle(a, b):
    """Angle of the shortest rotation, expressed in degrees."""
    return degrees(a.rotation_difference(b).angle) if a.dot(b) >= 0 else degrees(a.rotation_difference(-b).angle)


def smooth(frame, start, end):
    fraction = max(0.0, min(1.0, (frame - start) / (end - start)))
    return fraction * fraction * (3 - 2 * fraction)
