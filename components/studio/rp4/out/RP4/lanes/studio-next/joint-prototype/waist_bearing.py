"""A spine seat tied into the pelvis and torso at the registered spine pivot."""
from math import asin, degrees, radians
from mathutils import Vector


def install(assembly, meta, poses, archive, rotation_envelope, weather_crown):
    pivot = assembly.CENTERS[1]
    world_up = Vector((0, 0, 1))
    pelvis_space = assembly.REST[0].inverted()
    spine_space = assembly.REST[1].inverted()
    centre = pelvis_space @ pivot
    parent_up = pelvis_space.to_3x3() @ world_up
    child_up = spine_space.to_3x3() @ world_up
    joint = {"name": "spine", "bone_parent": 0, "bone_child": 1, "ball_radius_m": .042,
             "mouth_axis_local": list(parent_up), "stem_axis_local": list(child_up)}
    stem, mouth, registered, archived = rotation_envelope(joint, poses, archive)
    swing = max(registered, archived)
    radius, clearance, ratio = .042, .00055, .135
    stop = swing + 2.
    opening = stop + degrees(asin(ratio))
    if opening < 20:
        opening = 20.
        stop = opening - degrees(asin(ratio))
    ball = assembly.bearing_ball("spine | ball", 1, radius, 6)
    socket, thickness = assembly.cup("spine | socket", 0, centre, mouth, radius,
                                     clearance, radians(opening), 32, 10)
    width = radius * ratio
    key = assembly.loft("spine | keyed stem", 1, stem*(radius-.001), stem*(radius+.045),
                        [(0, width, width), (1, width, width)], assembly.STEEL, sides=16, square=2)
    bottom = pelvis_space @ Vector((0, .003, .395))
    boss = assembly.loft("spine | rear bearing boss", 0, centre - mouth*(radius + .003), bottom,
                         [(0, .013, .013), (.36, .022, .023), (1, .028, .026)],
                         assembly.BUSH, sides=16)
    joint.update({"ball": ball.name, "socket": socket.name, "boss": boss.name, "stem": key.name,
                  "race_clearance_m": clearance, "socket_thickness_m": thickness,
                  "parent_center_local": list(centre), "mouth_axis_local": list(mouth),
                  "stem_axis_local": list(stem), "stem_ratio": ratio, "sides": 32,
                  "swing_hard_stop_deg": stop, "mouth_half_angle_deg": opening,
                  "max_fitted_swing_deg": swing, "registered_swing_deg": registered,
                  "archived_swing_deg": archived, "twist": "free axial rotation of the spherical seat"})
    joint["weather_crown"] = weather_crown(assembly, joint, 1, stem, swing).name
    meta["joints"].append(joint)
