# GemDroid evaluated scene adapter

`take.blend` derives from the frozen Face scene. `Armature` drives the character. The ocular joints `VIEW | Right ocular` and `VIEW | Left ocular` are children of `bone_5` and drive the corresponding solid lens meshes. The existing visor, dome, antenna shapes and Reaction remain part of the scene. The late Approach uses separate eye, head and torso keys. The add-on motions return to the source pose at frame 202 [TARGET].

The adapter exports one JSON record per one-based Blender frame. Each contains world-from-bone matrices in row-major order, both ocular joint centers and unit axes, the evaluated PLAY cap front center, and the angular error for each eye. Blender world distance is expressed in meters. The ocular forward axis is bone-local `+Y`. Image coordinates use a normalized top-left origin. The lens landmark comes from the evaluated lens mesh, while the optical axis comes from the corresponding evaluated joint. Time zero is the first frame. Camera properties describe the camera active at that frame.

Run this from the lane to sample a frame range in a private, admitted Blender background process.

```bash
env LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1 \
  python3 scope.py adapter take.blend --python scene_adapter.py -- .runtime/adapter 174 193
```

The delivery witness pairs each beauty frame with object Cryptomatte for the dome, neck and antennas, the visor assembly, and each eye. A dome shader AOV independently checks that coverage. Coverage is sampled at the Eevee shutter settings in the production scene. `evidence/render-frames.jsonl` binds the scene, camera and mask digests to the source images. The media gate checks each decoded frame against the corresponding full-frame beauty and checks render coverage where the character is in shot. The Contact and Ignition cameras can crop the head out during the insert.

`./check.sh positive` independently evaluates the scene and compares all frame facts. `./check.sh negative` substitutes the Face head plate, a matched bone-parented image card, a misbound eye and a retimed cue with its endpoints held. Each invocation leaves a receipt under `.runtime/checks`.
