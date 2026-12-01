"""Registered fixed engagements and adjacent moving interfaces."""

TORSO = "GemDroid | original baked torso"


def stop_surfaces(joint, child_armor):
    name = joint["name"]
    stationary = [joint["socket"], f"{name} | fixed socket mount", joint["boss"]]
    moving = [joint["stem"], f"{name} | fixed ball mount", joint["ball"], child_armor]
    return stationary, moving


def body_mount_pairs():
    return {f"{side}.{joint}": (f"{side}.{joint} | fixed socket mount", TORSO)
            for side in ("R", "L") for joint in ("shoulder", "hip")}


def registered_pairs(spec):
    joints = {row["name"]:row for row in spec["joints"]}
    body_mounts = body_mount_pairs()
    fixed, moving, armor = [], [], {}
    for side in ("R", "L"):
        name = {part:f"{side}.{part} | pressure shell"
                for part in ("upper arm", "forearm", "upper leg", "lower leg")}
        name.update(glove=f"{side}.hand | original baked glove", boot=f"{side}.boot | armored upper",
                    sole=spec["soles"][side])
        armor[side] = name
        for label, parent, child in (
            ("shoulder", None, "upper arm"), ("elbow", "upper arm", "forearm"),
            ("wrist", "forearm", "glove"), ("hip", None, "upper leg"),
            ("knee", "upper leg", "lower leg"), ("ankle", "lower leg", "boot"),
        ):
            joint_name = f"{side}.{label}"
            joint = joints[joint_name]
            ball_mount, socket_mount = (f"{joint_name} | fixed {kind} mount" for kind in ("ball", "socket"))
            fixed.extend([(joint["ball"], joint["stem"]), (joint["socket"], joint["boss"]),
                          (joint["stem"], ball_mount), (joint["boss"], socket_mount),
                          (ball_mount, name[child])])
            if parent:
                fixed.append((socket_mount, name[parent]))
                moving.append((name[parent], name[child]))
            else:
                fixed.append(body_mounts[joint_name])
            stationary, mobile = stop_surfaces(joint, name[child])
            moving.extend((a,b) for a in mobile for b in stationary)
        fixed.append((name["sole"], name["boot"]))
        moving.extend((name[part], TORSO) for part in ("upper leg", "upper arm"))
    moving.extend((armor["L"][part], armor["R"][part]) for part in ("boot", "sole"))
    return fixed, moving
