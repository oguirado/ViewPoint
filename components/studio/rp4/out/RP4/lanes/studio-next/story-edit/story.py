"""Editorial contract shared by the renderer and the technical gate."""
import hashlib
import json
import math
from pathlib import Path

from inputs import episode_bind as adapter

ROOT = Path(__file__).resolve().parent
ASSEMBLY = ROOT / 'inputs' / 'assemble-resolved.fixture.json'
FORK_CLEAR = ROOT / 'inputs' / 'assemble-resolved.fork-clear.fixture.json'
EDIT_INTENT = ROOT / 'inputs' / 'edit-intent.fixture.json'
MOTION = ROOT / 'inputs' / 'motion-clips.json'
ASSETS = ROOT / 'inputs' / 'proxy-assets.json'
CUES = ROOT / 'inputs' / 'cues.json'
EDL = ROOT / 'EDL.json'
ROSTER = (('establish', 'wide', 0, 120), ('approach-press', 'master', 120, 408),
          ('discovery', 'crt', 408, 528), ('reaction-end', 'reaction', 528, 720))
FIELDS = {'character', 'rig', 'motion', 'set', 'camera'}
KINDS = {name: ('mesh' if name == 'character' else name) for name in FIELDS}
ADAPTER = ROOT / 'inputs' / 'episode_bind.py'
POSE_CHANNELS = {'pelvis': 3, 'feet': 2, 'lift': 2, 'focus': 0, 'lean': 0, 'reach': 0,
                 'press': 0, 'look': 0, 'tilt': 0, 'gesture': 0, 'wrist_wave': 0, 'fork_lift_m': 0}
SOURCE_FILES = frozenset({'EDL.json', 'inputs/cues.json', 'inputs/assemble-resolved.fixture.json',
                          'inputs/assemble-resolved.fork-clear.fixture.json', 'inputs/edit-intent.fixture.json',
                          'inputs/motion-clips.json', 'inputs/episode_bind.py', 'inputs/proxy-assets.json',
                          'story.py', 'clay.py', 'render.py', 'build.sh', 'scope.sh'})
OUTPUT_FILES = frozenset({'animatic.mp4', 'comparison.mp4', 'picture-lossless.mkv', 'captions.en.srt',
                          'controls/fork-clear.mp4',
                          'stems/room.wav', 'stems/steps.wav', 'stems/play.wav', 'stems/crt.wav'})


class Refusal(Exception):
    def __init__(self, reason, detail=None):
        super().__init__(reason)
        self.detail = detail


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + '\n')


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def validate(edl, assembly, assets, *, fork_clear=False):
    if (assembly.get('schema'), assembly.get('snapshot'), edl.get('delivery_status')) != (
            'viewpoint.assemble-resolved/v1', 'SN-C-STORY-clay-fixture', 'fixture_only'):
        raise Refusal('fixture_binding')
    if (assembly.get('fps'), assembly.get('resolution'), assembly.get('episode_id')) != (
            edl['fps'], edl['resolution'], edl['episode_id']) or (edl['fps'], edl['resolution']) != (24, [640, 360]):
        raise Refusal('edit_clock')
    if any([shot.get('id') for shot in doc['shots']] != [s[0] for s in ROSTER] for doc in (edl, assembly)):
        raise Refusal('shot_order')
    clips = assets['motion']['clips']
    if not isinstance(clips, list) or len(clips) != len(ROSTER):
        raise Refusal('motion_clip_count')
    if fork_clear:
        clips = [*clips[:1], 'approach-press-fork-clear', *clips[2:]]
    prior_state = {'crt': 'off', 'play': 'up'}
    pins = {path: digest(path) for path in (ASSETS, MOTION)}
    for line, resolved, (_, camera, start, end), clip in zip(edl['shots'], assembly['shots'], ROSTER, clips, strict=True):
        if (line['edit'], line['scene_clock_start'], line['transition_in']) != ([start, end], start, 'cut' if start else 'start'):
            raise Refusal('cut_geometry')
        if (line['source'], line['handles'], resolved['frame_start'], resolved['frame_end']) != (
                [1, end-start], [0, 0], 1, end-start) or resolved['motion_clip'] != clip:
            raise Refusal('source_edit')
        if line['in'] != prior_state or line['out'] != {'crt': 'on' if end >= 408 else 'off', 'play': 'up'}:
            raise Refusal('cut_prop_state')
        prior_state = line['out']
        camera_def = {'id': camera, 'camera': assets['cameras'][camera]}
        if line['camera'] != camera or resolved['camera_definition'] != camera_def:
            raise Refusal('ambiguous_camera')
        if set(resolved['assets']) != FIELDS or assets['rig']['bind_geometry'] != assets['character']['id']:
            raise Refusal('asset_binding')
        for field, ref in resolved['assets'].items():
            want_id = camera if field == 'camera' else assets[field]['id']
            if ref.get('asset_id') != want_id or ref.get('kind') != KINDS[field]:
                raise Refusal('asset_binding')
            asset_path = MOTION if field == 'motion' else ASSETS
            if ref.get('sha256') != pins[asset_path] or ref.get('origins') != [{
                    'source_file': str(asset_path), 'path': str(asset_path.relative_to(ROOT)), 'dependencies': []}]:
                raise Refusal('stale_companion')
    marks = edl['marks']
    if not (120 < marks['loaded_stop'] < marks['reach_start'] < marks['first_touch'] < marks['cap_bottom']
            == marks['crt_on'] < marks['release_start'] < marks['cap_up'] < marks['hand_clear'] < 408):
        raise Refusal('prop_causality')
    if not marks['reach_start'] < edl['controls']['early_activation'] < marks['first_touch']:
        raise Refusal('negative_control_timing')


def inputs():
    edl, assembly, assets, cues = (read(path) for path in (EDL, ASSEMBLY, ASSETS, CUES))
    validate(edl, assembly, assets)
    if (cues['sample_rate'], cues['language'], cues['crt_wave_onset_frame']) != (48000, 'en', edl['marks']['crt_on']):
        raise Refusal('cue_clock')
    last_caption = 0
    stems = ('room', 'steps', 'play', 'crt')
    if tuple(cues['stems']) != stems:
        raise Refusal('cue_stems')
    for cue in cues['cues']:
        if cue['stem'] not in stems or not 0 <= cue['start'] < cue['end'] <= 720:
            raise Refusal('cue_bounds')
        if cue['caption'] is not None:
            if cue['start'] < last_caption:
                raise Refusal('caption_overlap')
            last_caption = cue['end']
    caption_clocks = {cue['stem']: cue['start'] for cue in cues['cues'] if cue['caption']}
    if caption_clocks != {'steps': edl['marks']['footfalls'][0], 'play': edl['marks']['cap_bottom'], 'crt': edl['marks']['crt_on']+25}:
        raise Refusal('caption_causality')
    return edl, assembly, assets, cues


def motion_clips(path, assets, fps):
    motion = read(path)
    if (motion['schema'], motion['fps'], motion['motion_id'], motion['rig_id'], motion['pose_channels']) != (
            'rp4.story-motion-clips/v1', fps, assets['motion']['id'], assets['rig']['id'], list(POSE_CHANNELS)):
        raise Refusal('motion_rig_binding')

    def finite(value):
        return type(value) in (int, float) and math.isfinite(value)

    clips = {}
    for name, samples in motion['clips'].items():
        clips[name] = []
        for row in samples:
            packet = dict(zip(POSE_CHANNELS, row, strict=True))
            for channel, size in POSE_CHANNELS.items():
                value = packet[channel]
                if size:
                    valid = isinstance(value, list) and len(value) == size and all(map(finite, value))
                else:
                    valid = finite(value)
                if not valid:
                    raise Refusal(f'invalid_pose_channel:{name}/{channel}')
            clips[name].append(packet)
    return clips


def bind_clay(edl, assets, cues, *, fork_clear=False):
    """Run the pinned episode binder with the procedural clay shot backend."""
    resolved_path = FORK_CLEAR if fork_clear else ASSEMBLY
    validate(edl, read(resolved_path), assets, fork_clear=fork_clear)
    motion_by_path = {}

    def bind_shot(index, shot, wish, _resolved, _catalogue, _entry):
        line = edl['shots'][index]
        start, end = line['source']
        head, tail = line['handles']
        props = {'in': line['in'], 'out': line['out']}
        adapter.need((wish.get('handle_head'), wish.get('handle_tail'), wish.get('transition_in'),
                      wish.get('prop_state')) == (head, tail, line['transition_in'], props),
                     'clay_edit_intent_mismatch', shot['id'])
        resolved_assets = adapter.resolve_assets(shot)
        clip_name = shot['motion_clip']
        motion_path = Path(resolved_assets['motion']['path'])
        if motion_path not in motion_by_path:
            motion_by_path[motion_path] = motion_clips(motion_path, assets, edl['fps'])
        samples = motion_by_path[motion_path].get(clip_name)
        adapter.need(samples and 1 <= start-head <= end+tail <= len(samples),
                     'record_outside_clip', f"{shot['id']}/{clip_name}")
        edit_start, edit_end = line['edit']
        events = [{'id': cue['stem'], 'shot': shot['id'], 'source_frame': start + cue['start'] - edit_start,
                   'sound': cue['stem'], 'caption': cue['caption'], 'end_edit_frame_exclusive': cue['end']}
                  for cue in cues['cues'] if edit_start <= cue['start'] < edit_end]
        bound = {'index': index, 'id': shot['id'], 'transition_in': wish['transition_in'],
                 'source': {'in': start, 'out': end, 'handle_head': head, 'handle_tail': tail,
                            'record_in': start-head, 'record_out': end+tail},
                 'assets': resolved_assets, 'rig_binding': {'geometry': assets['rig']['bind_geometry'],
                                                            'joints': assets['rig']['joints']},
                 'camera_definition': shot['camera_definition'], 'prop_state': props, 'events': events,
                 'clip': {'name': clip_name, 'frames': len(samples),
                          'pose_sha256': adapter.digest(adapter.canonical(samples))}}
        return bound, [{'role': 'sampled_clay_motion', 'shot': shot['id'], **adapter.pin(motion_path)}]

    entry = {'command': ['./build.sh'], 'backend': 'CPU procedural clay',
             'binder': adapter.pin(ADAPTER), 'rasterizer': adapter.pin(ROOT/'clay.py'),
             'renderer': adapter.pin(ROOT/'render.py')}
    try:
        binding = adapter.bind(resolved_path, EDIT_INTENT, None, entry, shot_binder=bind_shot)
    except adapter.Refused as exc:
        raise Refusal(f'episode_adapter: {exc.reason}: {exc.detail}') from exc
    if ([[shot['edit_start'], shot['edit_end']+1] for shot in binding['shots']] !=
            [line['edit'] for line in edl['shots']]):
        raise Refusal('adapter_layout_mismatch')
    rebound_cues = [(cue['id'], cue['edit_frame'], cue['end_edit_frame_exclusive'], cue['caption'])
                    for cue in binding['cues']]
    if rebound_cues != [(cue['stem'], cue['start'], cue['end'], cue['caption']) for cue in cues['cues']]:
        raise Refusal('adapter_cue_binding')
    binding['base_binding_schema'] = binding['schema']
    binding['schema'] = 'rp4.story-clay-bound/v2'
    binding['status'] = 'BOUND_CLAY_MOTION_AND_LAYOUT'
    binding['story_cue_sheet'] = adapter.pin(CUES)
    binding['edl'] = adapter.pin(EDL)
    return binding, motion_by_path[MOTION]


def refusal(reason, next_command, retry='with matching, readable fixture inputs', detail=None):
    witness = {'reason': reason, 'retry_when': retry, 'next_command': next_command}
    if detail is not None:
        witness['detail'] = detail
    print(json.dumps(witness))
