"""Source-to-GemDroid anatomical bindings used by the build and its rest audit."""

CHAINS = {
    "right": ("r", (6, 7, 8, 9), (14, 15, 16, 17)),
    "left": ("l", (10, 11, 12, 13), (18, 19, 20, 21)),
}
SPINE = ("pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "Head")
ARMS = ("clavicle", "upperarm", "lowerarm", "hand")
LEGS = ("thigh", "calf", "foot", "ball")
MAP = {name: f"bone_{i}" for i, name in enumerate(SPINE)}
for suffix, arm, leg in CHAINS.values():
    for part, index in zip((*ARMS, *LEGS), (*arm, *leg), strict=True):
        MAP[f"{part}_{suffix}"] = f"bone_{index}"

