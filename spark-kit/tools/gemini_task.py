#!/usr/bin/env python3
"""Eyes and hands for a Gemini Task run inside a ViewPoint Firefox capsule.

The capsule is a ViewPoint Host program (Firefox 162 + fixed profile, e.g. gemini-2)
shown through xpra on a PRIVATE Xvfb display owned by ViewPoint. This tool never
touches the desktop set in kit.env. Read examples/gemini-task/OPERATING_MEMORY.md first.

Every command prints one JSON line. Exit codes: 0 ok, 2 setup/usage, 3 timeout or
unverified step, 4 STOP (hand back to the human).
Frames are kept in RAM only: $VPKIT_RUN/<profile>/ (latest.png = live view).
"""
import argparse, json, os, re, shutil, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kitcfg  # noqa: E402

FF_WRAPPERS = kitcfg.get('VPKIT_WRAPPERS')
RUN = kitcfg.get('VPKIT_RUN')
SYS_PY = '/usr/bin/python3'  # has PIL and GTK (gi)
CONNECTOR = '@GitHub MCP Server'

# Layout constants measured on 2026-12-20 (Gemini web, 1280x900 capsule, light theme).
VPN_ICON = (1119, 63)        # green check when the Firefox VPN is on
VPN_BUTTON = (1137, 63)
NEW_CHAT = (74, 193)
TASK_TOGGLE = (812, 557)     # "Task" pill on the empty new-chat page
COMPOSER_NEW = (700, 492)    # empty new-chat page
COMPOSER_FOLLOW = (700, 819) # "Ask a follow-up" in a conversation
PAGE_BLANK = (900, 330)


def out(ok, rc=0, **kw):
    print(json.dumps(dict(ok=ok, rc=rc, **kw), ensure_ascii=False))
    sys.exit(rc)


def find_capsule(profile):
    """Locate the xpra capsule whose start-child is our wrapper for this profile."""
    want = os.path.join(FF_WRAPPERS, 'firefox-' + profile)
    find_capsule.port = find_capsule.readonly = None
    for pid in os.listdir('/proc'):
        if not pid.isdigit():
            continue
        try:
            argv = open(f'/proc/{pid}/cmdline', 'rb').read().split(b'\0')
        except OSError:
            continue
        argv = [a.decode('utf-8', 'replace') for a in argv if a]
        # exact wrapper path as a whole token: firefox-gemini-1 must not match firefox-gemini-10
        if len(argv) < 3 or 'start-desktop' not in argv or not any(re.search(r'(^|[\s=\'"])' + re.escape(want) + r'($|[\s\'"])', a) for a in argv):
            continue
        i = argv.index('start-desktop')
        if i + 1 >= len(argv):
            continue
        display = argv[i + 1]
        root = None
        for a in argv:
            m = re.match(r'--socket-dir=(/dev/shm/mv-host-xpra-[A-Za-z0-9]+)/runtime$', a)
            if m:
                root = m.group(1)
            m = re.match(r'--bind-tcp=127\.0\.0\.1:([0-9]+)$', a)
            if m:
                find_capsule.port = int(m.group(1))
            if a in ('--readonly=true', '--readonly=false'):
                find_capsule.readonly = a.endswith('true')
        if root and re.fullmatch(r':[0-9]+', display):
            return display, os.path.join(root, 'Xauthority')
    return None, None


find_capsule.port = None
find_capsule.readonly = None


class Capsule:
    def __init__(self, profile):
        self.profile = profile
        self.display, self.xauth = find_capsule(profile)
        if not self.display:
            out(False, 2, error='CAPSULE_NOT_FOUND',
                hint=f'Open ViewPoint > Add capsule > Host program > Firefox {profile.replace("gemini-", "Gemini ")}')
        self.env = dict(os.environ, DISPLAY=self.display, XAUTHORITY=self.xauth, NO_AT_BRIDGE='1')
        self.frames = os.path.join(RUN, profile)
        os.makedirs(self.frames, mode=0o700, exist_ok=True)

    def xdo(self, *args):
        subprocess.run(['xdotool', *map(str, args)], env=self.env, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def click(self, xy):
        self.xdo('mousemove', xy[0], xy[1], 'click', 1)

    def key(self, *keys):
        self.xdo('key', *keys)

    def type(self, text):
        self.xdo('type', '--delay', 25, '--', text)

    def snap(self, name='latest'):
        path = os.path.join(self.frames, name + '.png')
        tmp = path + '.tmp.png'
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'x11grab', '-video_size', '1280x900',
                        '-i', self.display, '-frames:v', '1', tmp], env=self.env, check=True)
        os.replace(tmp, path)
        if name != 'latest':
            lt = os.path.join(self.frames, f'latest.png.{os.getpid()}.tmp')
            shutil.copyfile(path, lt)
            os.replace(lt, os.path.join(self.frames, 'latest.png'))   # readers never see a half-written latest.png
        return path

    def probe(self, path, code):
        """Run a small PIL measurement on a frame with the system python."""
        r = subprocess.run([SYS_PY, '-I', '-c', 'from PIL import Image\nimport sys,json\n'
                            'im=Image.open(sys.argv[1]).convert("RGB")\n' + code, path],
                           capture_output=True, text=True, check=True)
        return json.loads(r.stdout)

    def windows(self):
        r = subprocess.run(['xdotool', 'search', '--onlyvisible', '--class', 'firefox'], env=self.env,
                           capture_output=True, text=True)
        out_ = []
        for w in r.stdout.split():
            g = subprocess.run(['xdotool', 'getwindowgeometry', w], env=self.env, capture_output=True, text=True).stdout
            m = re.search(r'Geometry: (\d+)x(\d+)', g)
            n = subprocess.run(['xdotool', 'getwindowname', w], env=self.env, capture_output=True, text=True).stdout.strip()
            out_.append({'xid': int(w), 'size': [int(m.group(1)), int(m.group(2))] if m else None, 'title': n[:60]})
        return out_

    def guard(self):
        """Exactly one visible Firefox window of 1280x900, or stop (clicks would land on the wrong window)."""
        ws = self.windows()
        big = [w for w in ws if w['size'] and w['size'][0] >= 900 and w['size'][1] >= 600]  # popups/panels are small
        if len(big) != 1 or big[0]['size'] != [1280, 900]:
            out(False, 3, error='WINDOW_LAYOUT', windows=ws, frame=self.snap('guard'),
                hint='Run close_extra_window (closes every window except the main one, by id) and retry. Never use ctrl+w.')

    def mode(self, frame):
        """'task' or 'chat' from the Chat/Task pills under the empty-page composer, else None."""
        t, c = self.probe(frame, 'print(json.dumps([im.getpixel((826,546)), im.getpixel((770,546))]))')
        white = lambda p: min(p) >= 250
        if white(t) and not white(c):
            return 'task'
        if white(c) and not white(t):
            return 'chat'
        return None

    def break_notice(self, frame):
        """Gemini 'Try a short break' modal: lavender card, dimmed page, blue 'Got it' at (840,598)."""
        card, dim, btn = self.probe(frame, 'print(json.dumps([im.getpixel((420,380)), im.getpixel((300,700)), im.getpixel((830,600))]))')
        near = lambda p, q, t=12: all(abs(a - b) <= t for a, b in zip(p, q))
        return near(card, (233, 238, 246)) and near(dim, (169, 169, 169), 20) and btn[2] > btn[0] + 80

    def clear_notices(self, frame):
        """Accept Gemini's wellbeing reminder (operator ruling 2026-12-20). Returns a new frame if it acted."""
        if self.break_notice(frame):
            self.click((840, 598)); time.sleep(1.2)
            self.xdo('mousemove', 900, 500)
            return self.snap('notice_cleared')
        return None

    def vpn_on(self, frame):
        x, y = VPN_ICON
        rgb = self.probe(frame, f'print(json.dumps(im.getpixel(({x},{y}))))')
        return rgb[1] > 100 and rgb[1] > rgb[0] + 40 and rgb[1] > rgb[2] + 10, rgb

    def busy(self, frame):
        """True while the composer shows the square STOP button (Gemini still working)."""
        code = (
            'g=im.convert("L");W,H=g.size;hit=None\n'
            'for y in list(range(470,516,2))+list(range(650,700,2))+list(range(796,846,2)):\n'
            ' for x in range(1064,1100,2):\n'
            '  c=[g.getpixel((x+i,y+j)) for i in range(-3,4) for j in range(-3,4)]\n'
            '  r=[g.getpixel((x+i,y+j)) for i in (-9,9) for j in range(-3,4)]+[g.getpixel((x+i,y+j)) for j in (-9,9) for i in range(-3,4)]\n'
            '  if max(c)<185 and min(r)>150 and sum(r)/len(r)-sum(c)/len(c)>45: hit=[x,y];break\n'
            ' if hit: break\n'
            'print(json.dumps(hit))')
        return self.probe(frame, code)

    def connector_row(self, frame):
        """Find the highlighted 'GitHub MCP Server' row of the @-picker (light grey band)."""
        # Highlighted row: flat grey (~235) at x=800 and x=1000, white (>=250) just above and
        # below it, and the dark GitHub logo near x=480-496 inside it.
        code = (
            'g=im.convert("L")\n'
            'rows=[y for y in range(380,880) if abs(g.getpixel((1000,y))-235)<=3 and abs(g.getpixel((800,y))-235)<=3]\n'
            'best=None;runs=[]\n'
            'if rows:\n'
            ' s=rows[0];p=rows[0]\n'
            ' for y in rows[1:]+[10**6]:\n'
            '  if y!=p+1: runs.append((s,p));s=y\n'
            '  p=y\n'
            'for s,e in runs:\n'
            ' if not 24<=e-s<=48: continue\n'
            ' if g.getpixel((1000,s-3))<248 or g.getpixel((1000,e+3))<248: continue\n'
            ' m=(s+e)//2\n'
            ' if min(g.getpixel((x,m)) for x in range(478,498))<90: best=m\n'
            'print(json.dumps(best))')
        return self.probe(frame, code)

    def clipboard(self, text, seconds=60):
        """Own the capsule's CLIPBOARD for a while (the host xclip shim does not persist)."""
        src = ('import sys,gi\ngi.require_version("Gtk","3.0")\nfrom gi.repository import Gtk,Gdk,GLib\n'
               'cb=Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD);cb.set_text(sys.stdin.read(),-1);cb.store()\n'
               f'GLib.timeout_add_seconds({int(seconds)},Gtk.main_quit);Gtk.main()\n')
        errf = open(os.path.join(RUN, 'clipboard.err'), 'ab')   # keep GTK stderr for diagnosis
        p = subprocess.Popen([SYS_PY, '-I', '-c', src], env=self.env, stdin=subprocess.PIPE,
                             stdout=subprocess.DEVNULL, stderr=errf, start_new_session=True)
        p.stdin.write(text.encode('utf-8'))
        p.stdin.close()
        with open(os.path.join(RUN, 'clipboard.log'), 'a') as f:   # one line per paste: when, which display, owner pid
            f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {self.display} owner_pid={p.pid} hold_s={int(seconds)} bytes={len(text.encode())}\n")
        time.sleep(1.2)


def cmd_snap(c, a):
    if a.name and not re.fullmatch(r'[A-Za-z0-9_-]+', a.name):
        out(False, 2, error='BAD_NAME')
    out(True, frame=c.snap(a.name or 'latest'), display=c.display)


def cmd_view(c, a):
    """Live view for the human: the capsule's own xpra HTML5 client (view-only while the role is Agent)."""
    if not find_capsule.port:
        out(False, 2, error='NO_XPRA_HTML_PORT')
    out(True, url=f'http://127.0.0.1:{find_capsule.port}/', human_input_blocked=find_capsule.readonly,
        note='Open in a browser on this computer; reload the page to refresh. The port changes when the capsule is recreated.')


def cmd_reload(c, a):
    """Reload after a Gemini ERROR page only (never to get around a CAPTCHA)."""
    c.key('F5'); time.sleep(8)
    out(True, frame=c.snap('reload'), verify='The page must be Gemini again, not an error.')


KEY_ALLOW = {'Return', 'Tab', 'shift+Tab', 'Up', 'Down', 'Left', 'Right', 'Page_Up', 'Page_Down',
             'Home', 'End', 'space', 'BackSpace', 'ctrl+a', 'F5'}  # never ctrl+w / ctrl+shift+w: closing the main window kills the capsule
STOP_ZONES = [(1060, 1104, 466, 520), (1060, 1104, 646, 704), (1060, 1104, 792, 850)]  # square STOP button rows


def cmd_close_extra(c, a):
    """Close every Firefox window except the main 1280x900 one (by xid, never by keyboard focus)."""
    ws = c.windows(); main = [w for w in ws if w['size'] == [1280, 900]]
    if len(main) != 1:
        out(False, 3, error='MAIN_WINDOW_AMBIGUOUS', windows=ws)
    closed = []
    for w in ws:
        if w['xid'] != main[0]['xid']:
            subprocess.run(['xdotool', 'windowclose', str(w['xid'])], env=c.env, stderr=subprocess.DEVNULL)
            closed.append(w)
    time.sleep(1)
    out(True, closed=closed, windows=c.windows(), frame=c.snap('close_extra'))


def cmd_click(c, a):
    if any(x0 <= a.x <= x1 and y0 <= a.y <= y1 for x0, x1, y0, y1 in STOP_ZONES):
        f = c.snap('click_refused')
        if c.busy(f):
            out(False, 3, error='CLICK_ON_STOP_BUTTON_REFUSED', frame=f)
    c.click((a.x, a.y)); time.sleep(a.settle)
    c.xdo('mousemove', 900, 500)
    out(True, frame=c.snap('click'))


def cmd_key(c, a):
    if a.keys not in KEY_ALLOW:
        out(False, 2, error='KEY_NOT_ALLOWED', allowed=sorted(KEY_ALLOW), note='Escape is never allowed: it stops a running Gemini task.')
    c.key(a.keys); time.sleep(a.settle)
    out(True, frame=c.snap('key'))


def cmd_scroll(c, a):
    c.xdo('mousemove', 790, 450)
    for _ in range(max(1, min(a.clicks, 20))):
        c.xdo('click', 4 if a.dir == 'up' else 5)
    time.sleep(0.8); c.xdo('mousemove', 900, 500)
    out(True, frame=c.snap('scroll'))


def cmd_look(c, a):
    """Wait up to N seconds (ends early when the STOP button disappears), clearing reminders; then a frame."""
    t0 = time.time(); f = c.snap('latest')
    while time.time() - t0 < a.seconds:
        f = c.snap('latest'); f = c.clear_notices(f) or f
        if not c.busy(f) and time.time() - t0 > 4:
            break
        time.sleep(min(10, max(2, a.seconds / 6)))
    out(True, busy=bool(c.busy(f)), waited=int(time.time() - t0), frame=c.snap('look'))


def cmd_vpn(c, a):
    f = c.snap('vpn_0')
    on, rgb = c.vpn_on(f)
    if on or not a.ensure:
        out(True, vpn='on' if on else 'off', frame=f)
    # Keyboard path: the VPN panel closes as soon as the pointer moves.
    c.click(VPN_BUTTON); time.sleep(1.5)
    c.key('Tab'); time.sleep(0.4); c.key('Tab'); time.sleep(0.6)
    f1 = c.snap('vpn_1')
    c.key('Return'); time.sleep(6)
    f2 = c.snap('vpn_2')
    on, rgb = c.vpn_on(f2)
    # Close the panel by clicking the page, never Escape (Escape also stops a running Gemini task).
    c.click(PAGE_BLANK); time.sleep(0.8)
    if not on:
        out(False, 3, vpn='off', error='VPN_NOT_ACTIVATED', frames=[f1, f2],
            hint='Look at vpn_1.png: focus must be on Activar before Enter.')
    c.key('F5'); time.sleep(7)
    out(True, vpn='on', activated=True, frame=c.snap('vpn_3'), note='page reloaded for the US location')


def cmd_new_task(c, a):
    for attempt in (1, 2):
        c.click(NEW_CHAT); time.sleep(4)
        c.click(TASK_TOGGLE); time.sleep(2)
        f = c.snap('new_task')
        if c.mode(f) == 'task':
            # Gemini persists composer drafts across new chats: leave the composer empty.
            c.click(COMPOSER_NEW); time.sleep(0.6)
            c.key('ctrl+a'); time.sleep(0.2); c.key('BackSpace'); time.sleep(0.3); c.key('BackSpace'); time.sleep(0.6)
            c.xdo('mousemove', 900, 330)
            f = c.snap('new_task')
            out(True, mode=c.mode(f) or 'task', composer_cleared=True, frame=f, verify=f'Model chip must read {a.model}; composer empty.')
    out(False, 3, mode=c.mode(f), error='TASK_MODE_NOT_SELECTED', frame=f,
        hint='The Task pill is not selected. Do NOT send. Look at the frame (VPN off? layout changed?).')


def cmd_send(c, a):
    text = open(a.file, encoding='utf-8').read().rstrip('\n')
    if CONNECTOR not in text:
        out(False, 2, error='NO_CONNECTOR_TOKEN', hint=f'The prompt file must contain "{CONNECTOR}".')
    before, after = text.split(CONNECTOR, 1)
    if a.where == 'new':
        f0 = c.snap('send_check')
        if c.mode(f0) != 'task':
            out(False, 3, error='NOT_IN_TASK_MODE', mode=c.mode(f0), frame=f0, hint='Run new-task first.')
    c.click(COMPOSER_NEW if a.where == 'new' else COMPOSER_FOLLOW); time.sleep(0.8)
    # Gemini keeps composer drafts across new chats: always start from an empty composer.
    c.key('ctrl+a'); time.sleep(0.2); c.key('BackSpace'); time.sleep(0.3); c.key('BackSpace'); time.sleep(0.5)
    if before.strip():
        c.type(before.rstrip('\n'))
        time.sleep(0.5)
    c.type('@GitHub'); time.sleep(2.2)
    f = c.snap('send_picker')
    y = c.connector_row(f)
    if y is None:
        out(False, 3, error='CONNECTOR_PICKER_NOT_FOUND', frame=f,
            hint='Nothing was sent. Clear the composer (ctrl+a, BackSpace) and retry, or pick the row yourself.')
    c.click((564, y)); time.sleep(1.2)
    if after.strip():
        if after.startswith('\n'):
            c.key('shift+Return')
            after = after[1:]
        c.clipboard(after)
        c.key('ctrl+v'); time.sleep(2.5)
    f = c.snap('send_ready')
    if a.dry_run:
        out(True, sent=False, frame=f, verify='Composer filled; NOT sent (dry run).')
    c.key('Return'); time.sleep(8)
    c.xdo('mousemove', 900, 500)  # keep the pointer away from the STOP button
    out(True, sent=True, frame=c.snap('send_done'),
        verify='The prompt must appear as your message and Gemini must be working.')


REPO = kitcfg.get('VPKIT_DELIVERY_REPO')
BRANCH = kitcfg.get('VPKIT_DELIVERY_BRANCH')
DELIVERY_PATH = kitcfg.get('VPKIT_DELIVERY_PATH')
CLAIMS_PATH = kitcfg.get('VPKIT_CLAIMS_PATH')


def order_in(order, msg):
    """Whole-ID match: P1234 must not match P12345."""
    return bool(order) and re.search(r'(?<![A-Za-z0-9])' + re.escape(order) + r'(?![0-9])', msg or '') is not None


def github_commits(path, since):
    """Commits on ai-inbox touching `path` since an ISO time (read-only, via the gh CLI)."""
    try:
        r = subprocess.run(['gh', 'api', f'repos/{REPO}/commits?sha={BRANCH}&path={path}&since={since}&per_page=100',
                            '--jq', '[.[] | {sha: .sha[0:12], date: .commit.author.date, msg: (.commit.message|split("\\n")[0])}]'],
                           capture_output=True, text=True, timeout=60)
    except (subprocess.TimeoutExpired, OSError):
        return None
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout or '[]')
    except ValueError:
        return None


def cmd_wait(c, a):
    """Gemini Task mode keeps working after the composer looks idle (it may only have CLAIMED an
    order). With --delivery-since the wait ends only when a delivery commit under $VPKIT_DELIVERY_PATH/
    appears, or when the page stays idle for --quiet polls with no new claim (e.g. no READY order)."""
    t0 = time.time(); idle = 0; n = 0
    while time.time() - t0 < a.timeout:
        f = c.snap('latest')
        f = c.clear_notices(f) or f
        if c.busy(f):
            idle = 0
        else:
            idle += 1
            if idle >= 2:
                if not a.delivery_since:
                    out(True, done=True, seconds=int(time.time() - t0), frame=c.snap('wait_done'),
                        verify='Read the answer: claimed order + delivery path/commit, or a STOP reason.')
                deliveries = github_commits(DELIVERY_PATH, a.delivery_since)
                if deliveries is not None and a.order:
                    deliveries = [d for d in deliveries if order_in(a.order, d.get('msg', ''))]
                claims = github_commits('claims', a.delivery_since)
                if deliveries:
                    out(True, done=True, delivered=True, deliveries=deliveries, claims=claims,
                        seconds=int(time.time() - t0), frame=c.snap('wait_done'))
                if idle >= a.quiet:
                    out(True, done=True, delivered=False, deliveries=deliveries, claims=claims,
                        seconds=int(time.time() - t0), frame=c.snap('wait_done'),
                        verify='No delivery yet: read the answer (no READY order? still claimed only?).')
        n += 1
        if n % 6 == 0:
            c.snap('wait_%04d' % int(time.time() - t0))
        time.sleep(a.every)
    out(False, 3, done=False, error='WAIT_TIMEOUT', frame=c.snap('wait_timeout'),
        hint='Do NOT press Escape and do NOT click the square STOP button. Look at the frame.')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--profile', default='gemini-2', help='fixed Firefox profile: gemini-1, gemini-2, ...')
    sub = p.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('snap'); s.add_argument('--name')
    sub.add_parser('view')
    sub.add_parser('close-extra')
    s = sub.add_parser('click'); s.add_argument('--x', type=int, required=True); s.add_argument('--y', type=int, required=True)
    s.add_argument('--settle', type=float, default=1.5)
    s = sub.add_parser('key'); s.add_argument('--keys', required=True); s.add_argument('--settle', type=float, default=1.0)
    s = sub.add_parser('scroll'); s.add_argument('--dir', choices=['up', 'down'], required=True); s.add_argument('--clicks', type=int, default=5)
    s = sub.add_parser('look'); s.add_argument('--seconds', type=int, default=60)
    sub.add_parser('reload')
    s = sub.add_parser('vpn'); s.add_argument('--ensure', action='store_true')
    s = sub.add_parser('new-task'); s.add_argument('--model', default='Helium')
    s = sub.add_parser('send'); s.add_argument('--file', required=True)
    s.add_argument('--where', choices=['new', 'follow'], required=True)
    s.add_argument('--dry-run', action='store_true')
    s = sub.add_parser('wait'); s.add_argument('--timeout', type=int, default=2400)
    s.add_argument('--every', type=int, default=20)
    s.add_argument('--delivery-since', help='ISO time; end only on a delivery commit or a quiet idle page')
    s.add_argument('--order', help='only count deliveries whose commit message names this order (e.g. P1008)')
    s.add_argument('--quiet', type=int, default=9, help='idle polls without delivery before giving up waiting')
    a = p.parse_args()
    if not re.fullmatch(r'[a-z]+-[0-9]+', a.profile):
        out(False, 2, error='BAD_PROFILE')
    c = Capsule(a.profile)
    if a.cmd in ('vpn', 'new-task', 'send', 'reload', 'click', 'key', 'scroll'):
        c.guard()
        c.clear_notices(c.snap('pre'))
    try:
        {'snap': cmd_snap, 'view': cmd_view, 'close-extra': cmd_close_extra, 'click': cmd_click, 'key': cmd_key, 'scroll': cmd_scroll, 'look': cmd_look, 'reload': cmd_reload, 'vpn': cmd_vpn, 'new-task': cmd_new_task, 'send': cmd_send, 'wait': cmd_wait}[a.cmd](c, a)
    except subprocess.CalledProcessError as e:
        out(False, 2, error='TOOL_FAILED', detail=str(e)[:300])


if __name__ == '__main__':
    main()
