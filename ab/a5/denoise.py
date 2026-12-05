# SPDX-License-Identifier: AGPL-3.0-only
"""Convert Blender's scene-linear EXRs to float PFM and run CUDA OIDN."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import subprocess
import time

INSTALL = (Path.home() / '.local/opt/oidn-build/install')
OIDN = INSTALL / 'bin/oidnDenoise'
VERSION = '2.5.1'
SOURCE_SHA = 'e71fd043a70f1cc80e301d1b90df6c1f536098c4dd94baa612742f6db3369c36'
PASSES = ('beauty', 'albedo', 'normal')


def command(folder):
    return [str(OIDN), '-d', 'cuda', '--hdr', str(folder / 'beauty.pfm'),
            '--alb', str(folder / 'albedo.pfm'), '--nrm', str(folder / 'normal.pfm'),
            '-o', str(folder / 'filtered.pfm'), '-v', '2']


def device_readback(log):
    name = re.search(r'^  Device\s*:\s*(.+)$', log, re.M)
    device = re.search(r'^    Type\s*:\s*(.+)$', log, re.M)
    backend = re.search(r'^  device=(\w+), version=([\d.]+),', log, re.M)
    return {'name': name[1].strip() if name else None,
            'type': device[1].strip().lower() if device else None,
            'backend': backend[1].lower() if backend else None,
            'version': backend[2] if backend else None}


def valid_device(device):
    return device == {'name': 'NVIDIA GB10', 'type': 'cuda', 'backend': 'cuda', 'version': VERSION}


def is_allocation_failure(log):
    return 'Initializing device' in log and 'Error: out of memory' in log and 'Denoising\n' not in log


def write_pfm(path, pixels):
    import numpy as np

    height, width, _ = pixels.shape
    with path.open('xb') as stream:
        stream.write(f'PF\n{width} {height}\n-1.0\n'.encode('ascii'))
        # Blender Image.pixels and PFM both start at the lower-left.
        np.ascontiguousarray(pixels, dtype='<f4').tofile(stream)


def read_pfm(path, width, height, check):
    import numpy as np

    with path.open('rb') as stream:
        check(stream.readline().strip() == b'PF'
              and stream.readline().split() == [str(width).encode(), str(height).encode()]
              and float(stream.readline()) == -1.0, 'HOLD_COLOR', 'PFM header')
        pixels = np.fromfile(stream, dtype='<f4')
    check(pixels.size == width * height * 3 and np.isfinite(pixels).all(), 'HOLD_COLOR', 'PFM payload')
    return pixels.reshape(height, width, 3)


def display_scene(bpy, source, width, height):
    """Use Render Result's display conversion and dither, as in A2's PNG save."""
    scene = bpy.data.scenes.new('A5 display conversion')
    camera = bpy.data.objects.new('A5 display camera', bpy.data.cameras.new('A5 display camera'))
    scene.collection.objects.link(camera)
    scene.camera = camera
    scene.render.engine = 'BLENDER_WORKBENCH'
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.threads_mode = source.render.threads_mode
    scene.render.threads = source.render.threads
    scene.render.dither_intensity = source.render.dither_intensity
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.image_settings.color_depth = '8'
    scene.render.image_settings.compression = source.render.image_settings.compression
    scene.render.image_settings.color_management = source.render.image_settings.color_management
    scene.display_settings.display_device = source.display_settings.display_device
    for name in ('view_transform', 'look', 'exposure', 'gamma', 'use_curve_mapping'):
        setattr(scene.view_settings, name, getattr(source.view_settings, name))
    scene.use_nodes = True
    tree = scene.node_tree
    tree.nodes.clear()
    image = tree.nodes.new('CompositorNodeImage')
    composite = tree.nodes.new('CompositorNodeComposite')
    tree.links.new(image.outputs['Image'], composite.inputs['Image'])
    return scene, image


def convert_frame(bpy, folder, width, height, check, digest):
    import numpy as np

    conversion_started = time.monotonic()
    stages = [{'stage': 'linear_exr', 'ns': time.time_ns()}]
    files = {}
    for name in PASSES:
        exr = folder / f'{name}.exr'
        image = bpy.data.images.load(str(exr), check_existing=False)
        try:
            check(image.is_float and tuple(image.size) == (width, height) and image.channels == 4,
                  'HOLD_COLOR', f'{name} EXR pixel layout')
            # EXR samples are already in the scene reference space. Data channels
            # carry numeric albedo and signed normal values without a view transform.
            image.colorspace_settings.name = 'Non-Color'
            pixels = np.empty((height, width, 4), dtype=np.float32)
            image.pixels.foreach_get(pixels.ravel())
            rgb = pixels[:, :, :3]
            check(np.isfinite(rgb).all(), 'HOLD_COLOR', f'{name} contains non-finite EXR samples')
            if name == 'normal':
                check(float(rgb.min()) < -0.01 and float(rgb.max()) > 0.01,
                      'HOLD_COLOR', 'signed normal data missing')
            if name == 'albedo':
                check(float(rgb.max()) > 0.01, 'HOLD_COLOR', 'empty albedo data')
            pfm = folder / f'{name}.pfm'
            write_pfm(pfm, rgb)
            files[exr.name], files[pfm.name] = digest(exr), digest(pfm)
        finally:
            bpy.data.images.remove(image)
    stages.append({'stage': 'linear_pfm', 'ns': time.time_ns()})
    return {'stages': stages, 'files': files, 'conversion_s': time.monotonic() - conversion_started}


def filter_frame(folder, record, use_oidn, check, digest):
    result, argv, device, denoise_s = folder / 'beauty.pfm', None, None, 0.0
    retries = 0
    if use_oidn:
        argv = command(folder)
        start = time.monotonic()
        env = os.environ | {'LD_LIBRARY_PATH': str(INSTALL / 'lib')}
        log = folder / 'oidn.log'
        result = folder / 'filtered.pfm'
        for attempt in range(2):
            with log.open('xb') as stream:
                run = subprocess.run(argv, env=env, stdin=subprocess.DEVNULL, stdout=stream,
                                     stderr=subprocess.STDOUT, check=False, timeout=30)
            observed = log.read_text(errors='replace')
            device = device_readback(observed)
            if run.returncode == 0 and valid_device(device):
                break
            # GB10 may briefly refuse context allocation between CLI processes.
            # Preserve the failed launch and charge the retry to measured wall cost.
            check(attempt == 0 and run.returncode != 0 and not result.exists()
                  and is_allocation_failure(observed), 'HOLD_DEVICE', f'OIDN CUDA readback at {folder.name}')
            failed = folder / 'oidn-attempt-1.log'
            log.rename(failed)
            record['files'][failed.name] = digest(failed)
            retries += 1
            time.sleep(0.5)
        denoise_s = time.monotonic() - start
        record['files'][log.name], record['files'][result.name] = digest(log), digest(result)
        record['stages'].append({'stage': 'cuda_oidn', 'ns': time.time_ns()})
    return result, record | {'oidn_argv': argv, 'oidn_device': device, 'oidn_retries': retries, 'denoise_s': denoise_s}


def save_display(bpy, scene, compositor_input, target, result, record, width, height, check):
    import numpy as np

    save_started = time.monotonic()
    pixels = read_pfm(result, width, height, check)
    output = bpy.data.images.new('A5 linear beauty', width=width, height=height, alpha=False, float_buffer=True)
    try:
        output.colorspace_settings.name = 'Linear Rec.709'
        rgba = np.ones((height, width, 4), dtype=np.float32)
        rgba[:, :, :3] = pixels
        output.pixels.foreach_set(rgba.ravel())
        output.update()
        compositor_input.image = output
        check(bpy.ops.render.render(scene=scene.name) == {'FINISHED'}, 'HOLD_COLOR', 'display compositor')
        bpy.data.images['Render Result'].save_render(str(target), scene=scene)
    finally:
        compositor_input.image = None
        bpy.data.images.remove(output)
    record['stages'].append({'stage': 'agx_srgb_png', 'ns': time.time_ns()})
    return record | {'display_write_s': time.monotonic() - save_started}


def process_frames(bpy, source, phase, frames, shot, use_oidn, check, digest, read_display):
    width, height = shot['resolution']
    scene, compositor_input = display_scene(bpy, source, width, height)

    def finish(frame, folder, pending):
        target = folder.with_suffix('.png')
        scene.frame_set(frame)
        result, record = pending.result()
        record = save_display(bpy, scene, compositor_input, target, result, record, width, height, check)
        return {'frame': frame, 'png_sha256': digest(target), **record}

    rows = []
    previous = None
    # Overlap host conversion/display with one CUDA subprocess. bpy stays on the main thread.
    with ThreadPoolExecutor(max_workers=1) as worker:
        for frame in frames:
            source.frame_set(frame)
            check(read_display(source) == shot['display'], 'HOLD_COLOR', f'display at {frame}')
            folder = phase / 'frames' / f'{frame:04d}'
            record = convert_frame(bpy, folder, width, height, check, digest)
            pending = worker.submit(filter_frame, folder, record, use_oidn, check, digest)
            if previous is not None:
                rows.append(finish(*previous))
            previous = frame, folder, pending
        if previous is not None:
            rows.append(finish(*previous))
    return {'display': read_display(scene), 'frames': rows}
