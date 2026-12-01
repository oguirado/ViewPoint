package surface

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"os/exec"
	"slices"
	"strings"
)

// xinputPython reads the capsule display's input state through Xlib/XTest (ctypes, no extra
// packages) and, when stdin holds a release plan, sends XTest *release* events only, for
// keycodes and buttons that are down at that moment and are not lock keys. It has no press
// path: both XTestFake*Event calls pass is_press=0 (a test pins that). It never runs xdotool,
// so there is no --clearmodifiers re-press of Alt or any other modifier. With empty stdin it is
// a read-only probe. It prints one JSON object and exits 0; a malformed plan exits 2.
const xinputPython = `import ctypes, json, shutil, sys
plan = sys.stdin.read(4097)
state = {"display": False, "xtest": False, "xtest_version": "", "xdotool": shutil.which("xdotool") is not None, "keys": [], "buttons": []}
def emit(code):
    sys.stdout.write(json.dumps(state, sort_keys=True) + "\n")
    sys.stdout.flush()
    sys.exit(code)
p = None
if len(plan) > 4096:
    emit(2)
if plan.strip():
    try:
        p = json.loads(plan)
        ok = type(p) is dict and sorted(p) == ["buttons", "keys"] and type(p["keys"]) is list and type(p["buttons"]) is list
        ok = ok and all(type(k) is int and 8 <= k <= 255 for k in p["keys"]) and all(type(b) is int and 1 <= b <= 5 for b in p["buttons"])
    except ValueError:
        ok = False
    if not ok:
        emit(2)
    state["released_keys"] = []
    state["released_buttons"] = []
try:
    x = ctypes.CDLL("libX11.so.6")
except OSError:
    emit(0)
P = ctypes.c_void_p
I = ctypes.POINTER(ctypes.c_int)
class ModMap(ctypes.Structure):
    _fields_ = [("max_keypermod", ctypes.c_int), ("modifiermap", ctypes.POINTER(ctypes.c_ubyte))]
x.XOpenDisplay.restype = P
x.XOpenDisplay.argtypes = [ctypes.c_char_p]
x.XDefaultRootWindow.restype = ctypes.c_ulong
x.XDefaultRootWindow.argtypes = [P]
x.XQueryKeymap.argtypes = [P, ctypes.c_char_p]
x.XQueryPointer.argtypes = [P, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong), I, I, I, I, ctypes.POINTER(ctypes.c_uint)]
x.XkbKeycodeToKeysym.restype = ctypes.c_ulong
x.XkbKeycodeToKeysym.argtypes = [P, ctypes.c_ubyte, ctypes.c_int, ctypes.c_int]
x.XKeysymToString.restype = ctypes.c_char_p
x.XKeysymToString.argtypes = [ctypes.c_ulong]
x.XGetModifierMapping.restype = ctypes.POINTER(ModMap)
x.XGetModifierMapping.argtypes = [P]
x.XFreeModifiermap.argtypes = [ctypes.POINTER(ModMap)]
x.XSync.argtypes = [P, ctypes.c_int]
x.XCloseDisplay.argtypes = [P]
d = x.XOpenDisplay(None)
if not d:
    emit(0)
state["display"] = True
t = None
try:
    t = ctypes.CDLL("libXtst.so.6")
except OSError:
    pass
if t is not None:
    t.XTestQueryExtension.argtypes = [P, I, I, I, I]
    t.XTestFakeKeyEvent.argtypes = [P, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
    t.XTestFakeButtonEvent.argtypes = [P, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
    v = [ctypes.c_int() for _ in range(4)]
    if t.XTestQueryExtension(d, *[ctypes.byref(n) for n in v]):
        state["xtest"] = True
        state["xtest_version"] = "%d.%d" % (v[2].value, v[3].value)
def held():
    mm = x.XGetModifierMapping(d)
    rows = {}
    if mm:
        n = mm.contents.max_keypermod
        for row in range(8):
            for i in range(n):
                kc = mm.contents.modifiermap[row * n + i]
                if kc:
                    rows.setdefault(kc, set()).add(row)
        x.XFreeModifiermap(mm)
    buf = ctypes.create_string_buffer(32)
    x.XQueryKeymap(d, buf)
    raw = buf.raw
    keys = []
    for kc in range(8, 256):
        if raw[kc >> 3] >> (kc & 7) & 1:
            names = []
            for level in range(4):
                sym = x.XkbKeycodeToKeysym(d, kc, 0, level)
                name = x.XKeysymToString(sym) if sym else None
                if name:
                    names.append(name.decode("ascii", "replace")[:64])
            keys.append({"keycode": kc, "keysyms": names, "modifier": kc in rows, "lock_row": 1 in rows.get(kc, ())})
    w = ctypes.c_ulong()
    c = ctypes.c_int()
    mask = ctypes.c_uint()
    x.XQueryPointer(d, x.XDefaultRootWindow(d), ctypes.byref(w), ctypes.byref(w), ctypes.byref(c), ctypes.byref(c), ctypes.byref(c), ctypes.byref(c), ctypes.byref(mask))
    return keys, [b for b in range(1, 6) if mask.value & (1 << (7 + b))]
def is_lock(k):
    return k["lock_row"] or any(n.endswith("_Lock") for n in k["keysyms"])
if p is not None and state["xtest"]:
    rk, rb = state["released_keys"], state["released_buttons"]
    hk, hb = held()
    down = {k["keycode"] for k in hk if not is_lock(k)}
    for b in p["buttons"]:
        if b in hb and b not in rb:
            t.XTestFakeButtonEvent(d, b, 0, 0)
            rb.append(b)
    for kc in p["keys"]:
        if kc in down and kc not in rk:
            t.XTestFakeKeyEvent(d, kc, 0, 0)
            rk.append(kc)
    x.XSync(d, 0)
state["keys"], state["buttons"] = held()
x.XCloseDisplay(d)
emit(0)
`

// HeldKey is one keycode that is down on the capsule display's core keyboard.
type HeldKey struct {
	Keycode  int      `json:"keycode"`
	Keysyms  []string `json:"keysyms"`  // group 0, levels 0..3 (names, e.g. "Shift_L")
	Modifier bool     `json:"modifier"` // bound in the modifier map
	LockRow  bool     `json:"lock_row"` // bound to the Lock modifier (Caps/Shift Lock)
}

// InputProbe is the xtest-probe result: whether the capsule display accepts XTest injection
// and which keys and pointer buttons are down right now. It sends no input.
type InputProbe struct {
	Container    string    `json:"container"`
	Display      string    `json:"display"`
	XDisplay     bool      `json:"x_display"`
	XTest        bool      `json:"xtest"`
	XTestVersion string    `json:"xtest_version"`
	Xdotool      bool      `json:"xdotool"`
	HeldKeys     []HeldKey `json:"held_keys"`
	HeldButtons  []int     `json:"held_buttons"`
}

// ReleaseResult is the release-all result. Only key-ups and button-ups are ever sent.
type ReleaseResult struct {
	Container        string    `json:"container"`
	ReleasedKeys     []HeldKey `json:"released_keys"`
	ReleasedButtons  []int     `json:"released_buttons"`
	SkippedLocks     []HeldKey `json:"skipped_locks"`
	StillHeldKeys    []HeldKey `json:"still_held_keys"`
	StillHeldButtons []int     `json:"still_held_buttons"`
}

type xinputState struct {
	Display         bool      `json:"display"`
	XTest           bool      `json:"xtest"`
	XTestVersion    string    `json:"xtest_version"`
	Xdotool         bool      `json:"xdotool"`
	Keys            []HeldKey `json:"keys"`
	Buttons         []int     `json:"buttons"`
	ReleasedKeys    *[]int    `json:"released_keys,omitempty"`
	ReleasedButtons *[]int    `json:"released_buttons,omitempty"`
}

// ReleasePlan is the ordered set of release events release-all asks the helper to send.
type ReleasePlan struct {
	Keys    []int `json:"keys"`
	Buttons []int `json:"buttons"`
}

// IsLockKey reports whether a held key must never be touched: anything bound to the Lock
// modifier or carrying a *_Lock keysym (Caps_Lock, Shift_Lock, Num_Lock, Scroll_Lock,
// ISO_Lock, ISO_Level3_Lock, ISO_Group_Lock, ...).
func IsLockKey(k HeldKey) bool {
	if k.LockRow {
		return true
	}
	for _, s := range k.Keysyms {
		if strings.HasSuffix(s, "_Lock") {
			return true
		}
	}
	return false
}

// PlanRelease orders key-ups for the held, non-lock keys (ordinary keys first, modifiers
// last, each ascending by keycode) and button-ups for the held buttons (ascending). Buttons
// are released before keys, so a drag ends with the modifiers it started with.
func PlanRelease(keys []HeldKey, buttons []int) (ReleasePlan, []HeldKey) {
	plan := ReleasePlan{Keys: []int{}, Buttons: []int{}}
	skipped := []HeldKey{}
	var plain, mods []int
	for _, k := range keys {
		switch {
		case IsLockKey(k):
			skipped = append(skipped, k)
		case k.Modifier:
			mods = append(mods, k.Keycode)
		default:
			plain = append(plain, k.Keycode)
		}
	}
	slices.Sort(plain)
	slices.Sort(mods)
	plan.Keys = append(append(plan.Keys, plain...), mods...)
	plan.Buttons = append(plan.Buttons, buttons...)
	slices.Sort(plan.Buttons)
	return plan, skipped
}

func validState(s xinputState, release bool) bool {
	if len(s.Keys) > 248 || len(s.Buttons) > 5 {
		return false
	}
	if !s.Display && (s.XTest || s.XTestVersion != "" || len(s.Keys) != 0 || len(s.Buttons) != 0) {
		return false
	}
	if len(s.XTestVersion) > 16 || (s.XTest != (s.XTestVersion != "")) {
		return false
	}
	seen := map[int]bool{}
	for _, k := range s.Keys {
		if k.Keycode < 8 || k.Keycode > 255 || seen[k.Keycode] || len(k.Keysyms) > 4 || (k.LockRow && !k.Modifier) {
			return false
		}
		seen[k.Keycode] = true
		for _, n := range k.Keysyms {
			if n == "" || len(n) > 64 {
				return false
			}
		}
	}
	for i, b := range s.Buttons {
		if b < 1 || b > 5 || (i > 0 && b <= s.Buttons[i-1]) {
			return false
		}
	}
	if !release {
		return s.ReleasedKeys == nil && s.ReleasedButtons == nil
	}
	return s.ReleasedKeys != nil && s.ReleasedButtons != nil && len(*s.ReleasedKeys) <= 248 && len(*s.ReleasedButtons) <= 5
}

// xinput runs the helper; plan nil is the read-only probe.
func (t Tool) xinput(ctx context.Context, c string, plan *ReleasePlan) (xinputState, error) {
	var s xinputState
	in := []byte{}
	if plan != nil {
		b, e := json.Marshal(plan)
		if e != nil {
			return s, fail(6, "release plan encode")
		}
		in = b
	}
	a := []string{"docker", "exec", "-i", "-u", "10001:10001", "-e", "DISPLAY=" + Display, c, "timeout", "--signal=TERM", "--kill-after=1s", "5s", "python3", "-I", "-c", xinputPython}
	out, e := t.R.Run(ctx, a, in)
	if errors.Is(e, exec.ErrNotFound) {
		return s, fail(4, "docker not found on PATH")
	}
	if e != nil {
		return s, fail(6, "input helper failed")
	}
	if len(out) > 64<<10 {
		return s, fail(5, "input helper output exceeds bound")
	}
	dec := json.NewDecoder(bytes.NewReader(out))
	dec.DisallowUnknownFields()
	if dec.Decode(&s) != nil || dec.More() || !validState(s, plan != nil) {
		return xinputState{}, fail(5, "input helper returned invalid state")
	}
	if s.Keys == nil {
		s.Keys = []HeldKey{}
	}
	if s.Buttons == nil {
		s.Buttons = []int{}
	}
	return s, nil
}

// inputSession loads a ready capsule whose display the helper can reach. VM capsules proxy
// python3 to a hash-allowlisted guest helper set (src/vmsurface/helpers) that does not carry
// xinputPython, so they are refused by name instead of failing inside the guest.
func (t Tool) inputSession(ctx context.Context, c string) (func(), error) {
	if e := t.ports(); e != nil {
		return nil, e
	}
	unlock, e := t.lock(ctx)
	if e != nil {
		return nil, e
	}
	s, e := t.load(c)
	if e != nil {
		unlock()
		return nil, e
	}
	if !s.Ready {
		unlock()
		return nil, fail(2, "unready capsule")
	}
	if s.Capsule.Kind == "vm" {
		unlock()
		return nil, fail(4, "release-all and xtest-probe are unavailable for vm capsules")
	}
	return unlock, nil
}

// XTestProbe reports whether XTest injection is available on the capsule display. It sends
// no input. Missing pieces are named errors (exit 4) that still carry the result.
func (t Tool) XTestProbe(ctx context.Context, c string) (InputProbe, error) {
	p := InputProbe{Container: c, Display: Display, HeldKeys: []HeldKey{}, HeldButtons: []int{}}
	unlock, e := t.inputSession(ctx, c)
	if e != nil {
		return p, e
	}
	defer unlock()
	s, e := t.xinput(ctx, c, nil)
	if e != nil {
		return p, e
	}
	p.XDisplay, p.XTest, p.XTestVersion, p.Xdotool, p.HeldKeys, p.HeldButtons = s.Display, s.XTest, s.XTestVersion, s.Xdotool, s.Keys, s.Buttons
	switch {
	case !s.Display:
		return p, fail(4, "x display unavailable")
	case !s.XTest:
		return p, fail(4, "xtest unavailable")
	case !s.Xdotool:
		return p, fail(4, "xdotool unavailable")
	}
	return p, nil
}

// ReleaseAll sends key-ups for the keys currently held on the capsule display (never a lock
// key) and button-ups for the held pointer buttons, then re-reads the state. It never sends a
// press. With nothing held it sends nothing and succeeds, so repeated calls are idempotent.
func (t Tool) ReleaseAll(ctx context.Context, c string) (ReleaseResult, error) {
	r := ReleaseResult{Container: c, ReleasedKeys: []HeldKey{}, ReleasedButtons: []int{}, SkippedLocks: []HeldKey{}, StillHeldKeys: []HeldKey{}, StillHeldButtons: []int{}}
	unlock, e := t.inputSession(ctx, c)
	if e != nil {
		return r, e
	}
	defer unlock()
	before, e := t.xinput(ctx, c, nil)
	if e != nil {
		return r, e
	}
	if !before.Display {
		return r, fail(4, "x display unavailable")
	}
	if !before.XTest {
		return r, fail(4, "xtest unavailable")
	}
	plan, skipped := PlanRelease(before.Keys, before.Buttons)
	r.SkippedLocks = skipped
	if len(plan.Keys) == 0 && len(plan.Buttons) == 0 {
		return r, nil
	}
	after, e := t.xinput(ctx, c, &plan)
	if e != nil {
		return r, e
	}
	if !after.Display || !after.XTest {
		return r, fail(5, "input helper lost the display")
	}
	byCode := map[int]HeldKey{}
	for _, k := range before.Keys {
		byCode[k.Keycode] = k
	}
	for _, kc := range *after.ReleasedKeys {
		k, ok := byCode[kc]
		if !ok || !slices.Contains(plan.Keys, kc) || IsLockKey(k) {
			return r, fail(5, "input helper released a key outside the plan")
		}
		r.ReleasedKeys = append(r.ReleasedKeys, k)
	}
	for _, b := range *after.ReleasedButtons {
		if !slices.Contains(plan.Buttons, b) {
			return r, fail(5, "input helper released a button outside the plan")
		}
		r.ReleasedButtons = append(r.ReleasedButtons, b)
	}
	for _, k := range after.Keys {
		if slices.Contains(plan.Keys, k.Keycode) {
			r.StillHeldKeys = append(r.StillHeldKeys, k)
		}
	}
	for _, b := range after.Buttons {
		if slices.Contains(plan.Buttons, b) {
			r.StillHeldButtons = append(r.StillHeldButtons, b)
		}
	}
	if len(r.StillHeldKeys) != 0 || len(r.StillHeldButtons) != 0 {
		return r, fail(6, "release not confirmed")
	}
	return r, nil
}
