# SPDX-License-Identifier: AGPL-3.0-only
"""Headless production rendering and per-frame GPU evidence."""
import json
import os
import tempfile
import time
from pathlib import Path

from . import common as C
from . import host
from .oidn import Denoiser, install_root

PASSES = ("Image", "Denoising Albedo", "Denoising Normal")


def samples(value=None):
    raw = os.environ.get("VP_GPU_SAMPLES", "8") if value is None else str(value)
    C.require(raw.isascii() and raw.isdecimal() and 4 <= int(raw) <= 16,
              "HOLD_DEVICE", "production samples must be in [4,16]")
    return int(raw)


def engine(value=None):
    value = value or os.environ.get("VP_GPU_ENGINE", "cycles-oidn")
    C.require(value in ("cycles-oidn", "eevee-egl"), "HOLD_DEVICE", "unknown production renderer")
    return value


def open_cuda_nodes():
    devices = set(host.cuda_devices())
    opened = set()
    for fd in Path("/proc/self/fd").iterdir():
        try:
            target = os.readlink(fd)
        except FileNotFoundError:
            continue
        if target in devices:
            opened.add(target)
    return sorted(opened)


def frame_device(bpy, scene):
    nodes = open_cuda_nodes()
    C.require("/dev/nvidiactl" in nodes and any(
        name.removeprefix("/dev/nvidia").isdigit() for name in nodes), "HOLD_DEVICE", "GPU handles missing")
    if scene.render.engine == "CYCLES":
        prefs = bpy.context.preferences.addons["cycles"].preferences
        active = [d for d in prefs.devices if d.use]
        C.require(scene.cycles.device == "GPU" and prefs.compute_device_type == "CUDA"
                  and len(active) == 1 and active[0].type == "CUDA", "HOLD_DEVICE", "Cycles CUDA readback")
        return {"backend": "CUDA", "name": active[0].name, "nodes": nodes}
    import gpu

    vendor, renderer = gpu.platform.vendor_get(), gpu.platform.renderer_get()
    C.require("NVIDIA" in vendor.upper() and "GB10" in renderer.upper(), "HOLD_DEVICE", "EEVEE NVIDIA EGL readback")
    return {"backend": "EGL", "vendor": vendor, "name": renderer, "nodes": nodes}


def require_guided_cuda(row):
    cuda, oidn = row.get("device", {}), row.get("oidn", {})
    nodes = cuda.get("nodes", [])
    C.require(cuda.get("backend") == "CUDA" and cuda.get("name")
              and "/dev/nvidiactl" in nodes and any(
                  name.removeprefix("/dev/nvidia").isdigit() for name in nodes)
              and oidn.get("backend") == "CUDA" and oidn.get("name") and oidn.get("version", 0) > 0,
              "HOLD_DEVICE", "frame lacks Cycles and OIDN CUDA readbacks")



def allocation_error(detail):
    detail = detail.lower()
    return ("out of memory" in detail or "out_of_memory" in detail
            or ("cudeviceprimaryctxretain" in detail and ("status 2" in detail or "error 2" in detail)))


def retry_allocation(operation, retries, stage, reset=lambda: None):
    for attempt in range(2):
        try:
            return operation()
        except (RuntimeError, C.Refusal) as exc:
            if attempt or not allocation_error(str(exc)):
                raise
            retries.append({"stage": stage, "reason": str(exc)})
            print("VP_GPU_RETRY " + json.dumps(retries[-1]), flush=True)
            reset()
            time.sleep(0.5)


def configure_with_retry(bpy, scene, selected=None, sample_count=None):
    retries = []
    device = retry_allocation(lambda: configure(bpy, scene, selected, sample_count), retries, "cuda-configuration")
    return device | {"retries": retries}


def checked_render(bpy, **kwargs):
    C.require(bpy.ops.render.render(**kwargs) == {"FINISHED"}, "HOLD_DEVICE", "incomplete Blender render")


def configure(bpy, scene, selected=None, sample_count=None):
    selected = engine(selected)
    if selected == "eevee-egl":
        scene.render.engine = "BLENDER_EEVEE"
        return {"backend": "EGL", "denoiser": "OFF"}
    result = host.report_cuda(bpy, scene, denoise=False)
    scene.cycles.samples = samples(sample_count)
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_animated_seed = False
    return result | {"denoiser": "OIDN_CUDA_GUIDED", "samples": scene.cycles.samples}


def verify_backend(scene, selected, sample_count):
    expected = "CYCLES" if selected == "cycles-oidn" else "BLENDER_EEVEE"
    C.require(scene.render.engine == expected and
              (expected != "CYCLES" or (scene.cycles.device == "GPU" and scene.cycles.samples == sample_count)),
              "HOLD_REOPEN", "saved production renderer settings changed")


def report_frame(row):
    print("VP_FRAME_DEVICE " + json.dumps(row, sort_keys=True), flush=True)
    return row


class Renderer:
    def __init__(self, bpy, scene, *, guided=True):
        self.bpy, self.scene = bpy, scene
        self.denoiser = None
        self.guided = guided and scene.render.engine == "CYCLES"
        self.output = self.display = self.image = self.mix = self.source_mix = None
        if self.guided:
            self.prepare()

    def prepare(self):
        bpy, scene = self.bpy, self.scene
        layers = [layer for layer in scene.view_layers if layer.use]
        C.require(len(layers) == 1, "HOLD_COLOR", "guided OIDN requires one active view layer")
        layer = layers[0]
        layer.cycles.denoising_store_passes = True
        render = scene.render
        C.require(not (render.use_border or render.use_sequencer and scene.sequence_editor),
                  "HOLD_COLOR", "guided OIDN requires an uncropped render layer")
        existing = scene.use_nodes and render.use_compositing
        scene.use_nodes = render.use_compositing = True
        tree = scene.node_tree
        if existing:
            composites = [node for node in tree.nodes if node.type == "COMPOSITE"]
            C.require(len(composites) == 1, "HOLD_COLOR", "expected one retained composite")
            composite = composites[0]
            links = composite.inputs["Image"].links
            C.require(len(links) == 1 and not composite.inputs["Alpha"].is_linked,
                      "HOLD_COLOR", "unsupported retained composite inputs")
            upstream = links[0].from_node
            if upstream.type == "MIX_RGB":
                C.require(not upstream.mute and upstream.blend_type == "MIX" and not upstream.use_alpha
                          and not upstream.use_clamp and not upstream.inputs[0].is_linked
                          and not tree.animation_data and not render.film_transparent,
                          "HOLD_COLOR", "unsupported retained Mix")
                self.source_mix = upstream
            else:
                C.require(upstream.type == "R_LAYERS" and upstream.layer == layer.name
                          and links[0].from_socket.name == "Image",
                          "HOLD_COLOR", "unsupported retained composite")
        source = next((node for node in tree.nodes if node.type == "R_LAYERS" and node.layer == layer.name
                       and node.scene in (None, scene)), None)
        if source is None:
            source = tree.nodes.new("CompositorNodeRLayers")
            source.layer = layer.name
        # The source compositor stays in place. File outputs other than the three
        # linear passes are disabled for the lifetime of this worker.
        pending, seen = [tree], set()
        while pending:
            current = pending.pop()
            if current in seen:
                continue
            seen.add(current)
            for node in current.nodes:
                if node.type == "OUTPUT_FILE":
                    node.mute = True
                elif node.type == "GROUP" and node.node_tree is not None:
                    pending.append(node.node_tree)
        self.output = tree.nodes.new("CompositorNodeOutputFile")
        self.output.mute = True
        self.output.format.file_format = "OPEN_EXR"
        self.output.format.color_depth = "32"
        self.output.format.color_mode = "RGBA"
        self.output.format.exr_codec = "NONE"
        self.output.file_slots.clear()
        for index, name in enumerate(PASSES):
            socket = source.outputs.get(name)
            C.require(socket is not None and socket.enabled, "HOLD_COLOR", f"missing Cycles pass {name}")
            tree.links.new(socket, self.output.file_slots.new(f"pass{index}-"))

        self.display = bpy.data.scenes.new("Production display conversion")
        dest = self.display.render
        dest.engine = "BLENDER_WORKBENCH"
        width, height = (value * render.resolution_percentage // 100
                         for value in (render.resolution_x, render.resolution_y))
        dest.resolution_x, dest.resolution_y, dest.resolution_percentage = width, height, 100
        dest.threads_mode, dest.threads = render.threads_mode, render.threads
        dest.film_transparent = render.film_transparent
        camera = bpy.data.objects.new("Production display camera", bpy.data.cameras.new("Production display camera"))
        self.display.collection.objects.link(camera)
        self.display.camera = camera
        self.image = bpy.data.images.new("OIDN linear beauty", width, height, alpha=True, float_buffer=True)
        self.image.colorspace_settings.name = "Non-Color"
        self.image.alpha_mode = "PREMUL"
        self.display.use_nodes = True
        tree = self.display.node_tree
        tree.nodes.clear()
        image = tree.nodes.new("CompositorNodeImage")
        image.image = self.image
        composite = tree.nodes.new("CompositorNodeComposite")
        socket = image.outputs["Image"]
        if self.source_mix is not None:
            self.mix = tree.nodes.new("CompositorNodeMixRGB")
            for mix_input in self.mix.inputs[1:]:
                tree.links.new(socket, mix_input)
            socket = self.mix.outputs["Image"]
        tree.links.new(socket, composite.inputs["Image"])

    def read_pass(self, path):
        import numpy as np

        C.require(path.is_file(), "HOLD_COLOR", f"missing full-float pass {path.name}")
        image = self.bpy.data.images.load(str(path), check_existing=False)
        try:
            C.require(image.is_float and tuple(image.size) == tuple(self.image.size) and image.channels == 4,
                      "HOLD_COLOR", "unexpected full-float pass layout")
            image.colorspace_settings.name = "Non-Color"
            width, height = image.size
            rgba = np.empty((height, width, 4), dtype=np.float32)
            image.pixels.foreach_get(rgba.ravel())
            C.require(np.isfinite(rgba).all(), "HOLD_COLOR", "nonfinite Cycles pass")
            return rgba
        finally:
            self.bpy.data.images.remove(image)

    def filter(self, beauty, albedo, normal):
        if self.denoiser is None:
            library = os.environ.get("VP_OIDN_LIBRARY") or install_root() / "lib/libOpenImageDenoise.so"
            self.denoiser = Denoiser(library)
        return self.denoiser.execute(beauty, albedo, normal)

    def reset_oidn(self):
        if self.denoiser is not None:
            self.denoiser.close()
            self.denoiser = None

    def display_save(self, rgba, target):
        source, display = self.scene, self.display
        C.require(not source.view_settings.use_curve_mapping, "HOLD_COLOR", "unsupported display curve mapping")
        display.frame_set(source.frame_current)
        display.display_settings.display_device = source.display_settings.display_device
        for key in ("view_transform", "look", "exposure", "gamma", "use_curve_mapping"):
            setattr(display.view_settings, key, getattr(source.view_settings, key))
        dest = display.render
        dest.film_transparent = source.render.film_transparent
        dest.dither_intensity = source.render.dither_intensity
        for key in ("file_format", "color_mode", "color_depth", "compression", "color_management"):
            setattr(dest.image_settings, key, getattr(source.render.image_settings, key))
        if self.mix is not None:
            self.mix.inputs[0].default_value = self.source_mix.inputs[0].default_value
        self.image.pixels.foreach_set(rgba.ravel())
        self.image.update()
        checked_render(self.bpy, scene=display.name)
        self.bpy.data.images["Render Result"].save_render(str(target), scene=display)

    def capture(self, frame, target, work):
        scene, bpy = self.scene, self.bpy
        retries = []
        scene.frame_set(frame)
        scene.render.filepath = str(target)
        render = scene.render
        width, height = (value * render.resolution_percentage // 100
                         for value in (render.resolution_x, render.resolution_y))
        if tuple(self.image.size) != (width, height):
            self.image.scale(width, height)
            self.display.render.resolution_x, self.display.render.resolution_y = width, height
        paths = [work / f"pass{index}-{frame:04d}.exr" for index in range(len(PASSES))]
        self.output.base_path = str(work)

        def render_passes():
            for path in paths:
                path.unlink(missing_ok=True)
            checked_render(bpy, scene=scene.name)

        start = time.monotonic()
        self.output.mute = False
        try:
            retry_allocation(render_passes, retries, "cycles")
        finally:
            self.output.mute = True
        device = frame_device(bpy, scene)
        return paths, {"frame": frame, "device": device, "retries": retries, "render_s": time.monotonic() - start}

    def finish(self, paths, row, target):
        import numpy as np

        start = time.monotonic()
        self.scene.frame_set(row["frame"])
        rgba, albedo, normal = (self.read_pass(path) for path in paths)
        for path in paths:
            path.unlink()
        beauty, albedo, normal = (np.ascontiguousarray(pixels[:, :, :3]) for pixels in (rgba, albedo, normal))
        max_albedo = float(albedo.max())
        # A5C found no RGB8 changes from this clamp. The API requires guides in range.
        np.clip(albedo, 0, 1, out=albedo)
        np.clip(normal, -1, 1, out=normal)
        denoise_start = time.monotonic()
        filtered, oidn = retry_allocation(lambda: self.filter(beauty, albedo, normal),
                                          row["retries"], "oidn", self.reset_oidn)
        denoise_s = time.monotonic() - denoise_start
        rgba[:, :, :3] = filtered
        self.display_save(rgba, target)
        row.update(oidn=oidn, denoise_s=denoise_s, albedo_max_before_clamp=max_albedo,
                   mix_factor=float(self.mix.inputs[0].default_value) if self.mix else None,
                   write_s=time.monotonic() - start)
        require_guided_cuda(row)
        return report_frame(row)

    def render_batch(self, targets):
        """Keep consecutive Cycles renders together before switching to display conversion."""
        if not self.guided:
            for frame, target in targets:
                yield self.render(frame, target)
            return
        with tempfile.TemporaryDirectory(prefix=".oidn-", dir=targets[0][1].parent) as work:
            pending = [(self.capture(frame, target, Path(work)), target) for frame, target in targets]
            for (paths, row), target in pending:
                yield self.finish(paths, row, target)

    def render(self, frame, target, *, raw=False):
        if self.guided and not raw:
            with tempfile.TemporaryDirectory(prefix=".oidn-", dir=target.parent) as work:
                paths, row = self.capture(frame, target, Path(work))
                return self.finish(paths, row, target)
        scene, bpy = self.scene, self.bpy
        scene.frame_set(frame)
        scene.render.filepath = str(target)
        retries = []
        start = time.monotonic()
        retry_allocation(lambda: checked_render(bpy, scene=scene.name), retries, "render")
        device = frame_device(bpy, scene)
        rendered = time.monotonic()
        bpy.data.images["Render Result"].save_render(str(target), scene=scene)
        return report_frame({"frame": frame, "device": device, "retries": retries,
                             "render_s": rendered - start, "write_s": time.monotonic() - rendered})

    def close(self):
        self.reset_oidn()
