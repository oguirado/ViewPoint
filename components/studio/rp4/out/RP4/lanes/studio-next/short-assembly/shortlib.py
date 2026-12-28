"""Shared file and media operations for the private short."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STORY = ROOT.parent / 'story-edit'
ADAPTER = ROOT.parent / 'episode-adapter'
ASSET_DB = ROOT.parent / 'asset-db'
HERO = ROOT.parent / 'hero-take'
STRATEGY = ROOT.parent / 'ctx-1127c' / 'STRATEGY_1127C.md'
FPS = 24
WIDTH, HEIGHT = 1920, 1080
FRAMES = 720
RATE = 48000
SPF = RATE // FPS
STEMS = ('room', 'door', 'steps', 'play', 'crt')
TITLE = 'GemDroid wakes the television'
FFMPEG = ('ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-xerror')
GIB = 1024**3
CUES = (
    (8, 43, '[Door slides open and clunks]'),
    (151, 281, '[Metal footsteps]'),
    (328, 381, '[PLAY clicks. CRT crackles and hums.]'),
)


class Rejected(Exception):
    """A specific acceptance criterion failed."""


def need(condition, reason):
    if not condition:
        raise Rejected(reason)


def refusal(reason, next_command, retry_when):
    print(json.dumps({'reason': str(reason), 'retry_when': retry_when,
                      'next_command': next_command}, ensure_ascii=False))


def read(path):
    return Path(path).read_text(encoding='utf-8')


def load(path):
    return json.loads(read(path))


def write(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def capture(argv):
    return subprocess.check_output([str(x) for x in argv])


def stamp(frame):
    milliseconds = (frame * 1000 + FPS // 2) // FPS
    seconds, ms = divmod(milliseconds, 1000)
    minutes, seconds = divmod(seconds, 60)
    return f'00:{minutes:02d}:{seconds:02d},{ms:03d}'


def subtitles():
    return '\n\n'.join(f'{i}\n{stamp(start)} --> {stamp(end)}\n{text}'
                       for i, (start, end, text) in enumerate(CUES, 1)) + '\n'


def mem_available():
    for line in read('/proc/meminfo').splitlines():
        if line.startswith('MemAvailable:'):
            return int(line.split()[1]) * 1024
    raise RuntimeError('MemAvailable unavailable')


def checkpoint():
    available = mem_available()
    need(available >= 20 * GIB, 'ram_checkpoint_below_floor')
    return available


def admission(purpose):
    # The host clock is read in Europe/Madrid only for the Toro admission window.
    local = capture(('env', 'TZ=Europe/Madrid', 'date', '+%H:%M')).decode().strip()
    need(not '00:10' <= local < '08:45', 'toro_lease_active')
    rows = capture(('systemctl', '--user', 'list-units', '--type=scope', '--state=running',
                    '--no-legend', '--plain')).decode().splitlines()
    names = [line.split()[0] for line in rows if line.split() and line.split()[0].endswith('.scope')]
    properties = capture(('systemctl', '--user', 'show', '-p', 'Id', '-p', 'MemoryMax',
                          '-p', 'MemoryCurrent', *names)).decode()
    reservations = []
    for block in properties.strip().split('\n\n'):
        fields = dict(line.split('=', 1) for line in block.splitlines())
        if fields.get('MemoryMax') != str(8 * GIB):
            continue
        current = int(fields['MemoryCurrent'])
        reservations.append({'scope': fields['Id'], 'current_bytes': current,
                             'held_bytes': max(0, 8 * GIB - current) if current >= 256 * 1024**2 else 0})
    available = mem_available()
    reserved = sum(item['held_bytes'] for item in reservations)
    headroom = available - reserved - 8 * GIB
    result = {'purpose': purpose, 'local_time': local, 'mem_available_bytes': available,
              'live_8g_scopes': reservations, 'outstanding_reservations_bytes': reserved,
              'new_scope_cap_bytes': 8 * GIB, 'projected_headroom_bytes': headroom,
              'projected_headroom_gib': round(headroom / GIB, 3)}
    if purpose == 'build':
        write(ROOT / 'evidence' / 'admission-build.json', result)
    need(headroom >= 20 * GIB, 'ram_admission_below_floor')


if __name__ == '__main__':
    try:
        admission(sys.argv[1])
    except Exception as error:
        refusal(error, ['./run.sh', 'build'] if sys.argv[1] == 'build' else ['./check.sh', sys.argv[1]],
                'after the local lease window and with at least 20 GiB of projected RAM headroom')
        sys.exit(2)
