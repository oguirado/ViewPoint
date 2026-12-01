package surface

import (
	"context"
	"encoding/json"
	"os"
	"os/exec"
	"regexp"
	"slices"
	"strings"
	"testing"
)

// fakeDisplay models the capsule X server behind xinputPython: held keycodes and buttons, and
// release semantics (a release of a key that is not down is a no-op; lock keys are never touched).
type fakeDisplay struct {
	base     *fakeRunner
	noX      bool
	noXTest  bool
	noXdo    bool
	keys     map[int]HeldKey
	buttons  map[int]bool
	stuck    map[int]bool // stays down even after a release (another input device holds it)
	raw      string       // when set, the helper prints this instead of a state
	extra    []int        // keycodes the helper claims to release beyond the plan
	calls    [][]string
	plans    []string
	helperRC error
}

func (f *fakeDisplay) Run(ctx context.Context, a []string, in []byte) ([]byte, error) {
	f.calls = append(f.calls, slices.Clone(a))
	if !slices.Contains(a, xinputPython) {
		return f.base.Run(ctx, a, in)
	}
	f.plans = append(f.plans, string(in))
	if f.helperRC != nil {
		return nil, f.helperRC
	}
	if f.raw != "" {
		return []byte(f.raw), nil
	}
	st := map[string]any{"display": !f.noX, "xtest": !f.noX && !f.noXTest, "xtest_version": "", "xdotool": !f.noXdo, "keys": []HeldKey{}, "buttons": []int{}}
	if !f.noX && !f.noXTest {
		st["xtest_version"] = "2.2"
	}
	if len(in) != 0 {
		var p ReleasePlan
		if e := json.Unmarshal(in, &p); e != nil {
			return nil, e
		}
		rk, rb := []int{}, []int{}
		if !f.noX && !f.noXTest {
			for _, b := range p.Buttons {
				if f.buttons[b] {
					delete(f.buttons, b)
					rb = append(rb, b)
				}
			}
			for _, kc := range p.Keys {
				if k, ok := f.keys[kc]; ok && !IsLockKey(k) {
					if !f.stuck[kc] {
						delete(f.keys, kc)
					}
					rk = append(rk, kc)
				}
			}
		}
		st["released_keys"] = append(rk, f.extra...)
		st["released_buttons"] = rb
	}
	if !f.noX {
		var ks []HeldKey
		for _, k := range f.keys {
			ks = append(ks, k)
		}
		slices.SortFunc(ks, func(a, b HeldKey) int { return a.Keycode - b.Keycode })
		if ks != nil {
			st["keys"] = ks
		}
		var bs []int
		for b := range f.buttons {
			bs = append(bs, b)
		}
		slices.Sort(bs)
		if bs != nil {
			st["buttons"] = bs
		}
	}
	return json.Marshal(st)
}

func heldFixture() map[int]HeldKey {
	m := map[int]HeldKey{}
	for _, k := range []HeldKey{
		{Keycode: 38, Keysyms: []string{"a", "A"}},
		{Keycode: 50, Keysyms: []string{"Shift_L"}, Modifier: true},
		{Keycode: 64, Keysyms: []string{"Alt_L", "Meta_L"}, Modifier: true},
		{Keycode: 66, Keysyms: []string{"Caps_Lock"}, Modifier: true, LockRow: true},
		{Keycode: 77, Keysyms: []string{"Num_Lock"}, Modifier: true},
		{Keycode: 78, Keysyms: []string{"Scroll_Lock"}},
		{Keycode: 92, Keysyms: []string{"ISO_Level3_Shift"}, Modifier: true},
		{Keycode: 105, Keysyms: []string{"Control_R"}, Modifier: true},
		{Keycode: 133, Keysyms: []string{"Super_L"}, Modifier: true},
		{Keycode: 23, Keysyms: []string{"Tab", "ISO_Left_Tab"}},
	} {
		m[k.Keycode] = k
	}
	return m
}

var lockCodes = []int{66, 77, 78}

func releaseTool(t *testing.T) (*Tool, *fakeDisplay, string) {
	t.Helper()
	tool, r, _, _ := setup(t)
	c := start(t, tool)
	f := &fakeDisplay{base: r, keys: heldFixture(), buttons: map[int]bool{1: true, 3: true}, stuck: map[int]bool{}}
	tool.R = f
	return tool, f, c.Container
}

func TestPlanReleaseExcludesLocksAndOrdersModifiersLast(t *testing.T) {
	var keys []HeldKey
	for _, k := range heldFixture() {
		keys = append(keys, k)
	}
	plan, skipped := PlanRelease(keys, []int{3, 1})
	if want := []int{23, 38, 50, 64, 92, 105, 133}; !slices.Equal(plan.Keys, want) {
		t.Fatalf("keys %v want %v", plan.Keys, want)
	}
	if !slices.Equal(plan.Buttons, []int{1, 3}) {
		t.Fatal("buttons", plan.Buttons)
	}
	var got []int
	for _, k := range skipped {
		got = append(got, k.Keycode)
	}
	slices.Sort(got)
	if !slices.Equal(got, lockCodes) {
		t.Fatal("skipped locks", got)
	}
	for _, name := range []string{"Caps_Lock", "Shift_Lock", "Num_Lock", "Scroll_Lock", "ISO_Lock", "ISO_Level3_Lock", "ISO_Group_Lock"} {
		if !IsLockKey(HeldKey{Keycode: 9, Keysyms: []string{name}}) {
			t.Error("not a lock", name)
		}
	}
	if !IsLockKey(HeldKey{Keycode: 9, Keysyms: []string{"Shift_L"}, Modifier: true, LockRow: true}) || IsLockKey(HeldKey{Keycode: 9, Keysyms: []string{"Shift_L"}, Modifier: true}) {
		t.Error("lock row")
	}
	empty, none := PlanRelease(nil, nil)
	if b, _ := json.Marshal(empty); string(b) != `{"keys":[],"buttons":[]}` || none == nil || len(none) != 0 {
		t.Fatal("empty plan", string(b), none)
	}
}

// The exact helper traffic: one read-only probe (empty stdin), one release plan with key-ups
// for the held non-lock keys (modifiers last) and button-ups, and no xdotool at all, so no
// keydown, no key chord and no --clearmodifiers (which re-presses modifiers such as Alt).
func TestReleaseAllSendsOnlyReleasesForHeldKeys(t *testing.T) {
	tool, f, c := releaseTool(t)
	r, e := tool.ReleaseAll(context.Background(), c)
	if e != nil {
		t.Fatal(e, r)
	}
	if len(f.plans) != 2 || f.plans[0] != "" || f.plans[1] != `{"keys":[23,38,50,64,92,105,133],"buttons":[1,3]}` {
		t.Fatalf("helper stdin %q", f.plans)
	}
	for _, a := range f.calls {
		if !slices.Contains(a, xinputPython) {
			continue
		}
		if want := []string{"docker", "exec", "-i", "-u", "10001:10001", "-e", "DISPLAY=:100", c, "timeout", "--signal=TERM", "--kill-after=1s", "5s", "python3", "-I", "-c", xinputPython}; !slices.Equal(a, want) {
			t.Fatalf("helper argv %q", a)
		}
	}
	n := len(f.calls)
	for _, a := range f.calls[n-2:] {
		for _, tok := range a[:len(a)-1] {
			if tok == "xdotool" || tok == "keydown" || tok == "key" || tok == "--clearmodifiers" || tok == "mousedown" {
				t.Fatalf("press-capable token %q in %q", tok, a)
			}
		}
	}
	var released []int
	for _, k := range r.ReleasedKeys {
		released = append(released, k.Keycode)
	}
	if !slices.Equal(released, []int{23, 38, 50, 64, 92, 105, 133}) || !slices.Equal(r.ReleasedButtons, []int{1, 3}) {
		t.Fatal("released", released, r.ReleasedButtons)
	}
	for _, kc := range lockCodes {
		if strings.Contains(f.plans[1], `,`+itoa(kc)+`,`) || strings.Contains(f.plans[1], `[`+itoa(kc)+`,`) || strings.Contains(f.plans[1], `,`+itoa(kc)+`]`) {
			t.Fatal("lock key in plan", kc)
		}
		if _, ok := f.keys[kc]; !ok {
			t.Fatal("lock key state changed", kc)
		}
	}
	if len(r.SkippedLocks) != 3 || len(r.StillHeldKeys) != 0 || len(r.StillHeldButtons) != 0 {
		t.Fatal("result", r)
	}
	b, _ := json.Marshal(r)
	for _, field := range []string{`"container":"srf-id-test"`, `"released_keys":[`, `"released_buttons":[1,3]`, `"skipped_locks":[`, `"still_held_keys":[]`, `"still_held_buttons":[]`, `"keysym`} {
		if !strings.Contains(string(b), field) {
			t.Fatal("wire", field, string(b))
		}
	}
	// Second consecutive run: only locks are held, nothing is sent, and it still succeeds.
	before := len(f.plans)
	r2, e := tool.ReleaseAll(context.Background(), c)
	if e != nil || len(f.plans) != before+1 || f.plans[before] != "" || len(r2.ReleasedKeys) != 0 || len(r2.ReleasedButtons) != 0 || len(r2.SkippedLocks) != 3 {
		t.Fatal("second run", e, r2, f.plans[before:])
	}
	b, _ = json.Marshal(r2)
	if !strings.Contains(string(b), `"released_keys":[],"released_buttons":[]`) {
		t.Fatal("empty lists must encode as []", string(b))
	}
}

func itoa(n int) string { b, _ := json.Marshal(n); return string(b) }

func TestReleaseAllUnconfirmedIsRefusedWithResult(t *testing.T) {
	tool, f, c := releaseTool(t)
	f.stuck[50] = true
	r, e := tool.ReleaseAll(context.Background(), c)
	if Code(e) != 6 || e.Error() != "release not confirmed" || len(r.StillHeldKeys) != 1 || r.StillHeldKeys[0].Keycode != 50 {
		t.Fatal(e, r)
	}
}

func TestXTestProbeNamedErrors(t *testing.T) {
	for _, tc := range []struct {
		name   string
		set    func(*fakeDisplay)
		code   int
		detail string
	}{
		{"ok", func(*fakeDisplay) {}, 0, ""},
		{"no display", func(f *fakeDisplay) { f.noX = true }, 4, "x display unavailable"},
		{"no xtest", func(f *fakeDisplay) { f.noXTest = true }, 4, "xtest unavailable"},
		{"no xdotool", func(f *fakeDisplay) { f.noXdo = true }, 4, "xdotool unavailable"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			tool, f, c := releaseTool(t)
			tc.set(f)
			p, e := tool.XTestProbe(context.Background(), c)
			if Code(e) != tc.code || (e != nil && e.Error() != tc.detail) {
				t.Fatal(e)
			}
			if len(f.plans) != 1 || f.plans[0] != "" {
				t.Fatal("probe must send no plan", f.plans)
			}
			if p.Container != c || p.Display != ":100" || p.XTest != (!f.noX && !f.noXTest) || p.Xdotool != !f.noXdo || p.HeldKeys == nil || p.HeldButtons == nil {
				t.Fatal("probe result", p)
			}
			if tc.code == 0 && (p.XTestVersion != "2.2" || len(p.HeldKeys) != 10 || !slices.Equal(p.HeldButtons, []int{1, 3})) {
				t.Fatal("probe state", p)
			}
			if len(f.keys) != 10 || len(f.buttons) != 2 {
				t.Fatal("probe changed input state")
			}
		})
	}
}

func TestReleaseAllNeedsXTestAndNeverSendsAPlanWithout(t *testing.T) {
	for _, tc := range []struct {
		set    func(*fakeDisplay)
		detail string
	}{
		{func(f *fakeDisplay) { f.noX = true }, "x display unavailable"},
		{func(f *fakeDisplay) { f.noXTest = true }, "xtest unavailable"},
	} {
		tool, f, c := releaseTool(t)
		tc.set(f)
		if _, e := tool.ReleaseAll(context.Background(), c); Code(e) != 4 || e.Error() != tc.detail || len(f.plans) != 1 {
			t.Fatal(e, f.plans)
		}
	}
	// release-all does not use xdotool, so its absence does not block a release.
	tool, f, c := releaseTool(t)
	f.noXdo = true
	if _, e := tool.ReleaseAll(context.Background(), c); e != nil {
		t.Fatal(e)
	}
}

func TestReleaseAllRejectsMalformedHelper(t *testing.T) {
	for _, tc := range []struct {
		name string
		set  func(*fakeDisplay)
		code int
	}{
		{"garbage", func(f *fakeDisplay) { f.raw = "not json" }, 5},
		{"unknown field", func(f *fakeDisplay) {
			f.raw = `{"display":true,"xtest":true,"xtest_version":"2.2","xdotool":true,"keys":[],"buttons":[],"press":1}`
		}, 5},
		{"two objects", func(f *fakeDisplay) {
			f.raw = `{"display":true,"xtest":true,"xtest_version":"2.2","xdotool":true,"keys":[],"buttons":[]}{}`
		}, 5},
		{"bad keycode", func(f *fakeDisplay) {
			f.raw = `{"display":true,"xtest":true,"xtest_version":"2.2","xdotool":true,"keys":[{"keycode":3,"keysyms":[],"modifier":false,"lock_row":false}],"buttons":[]}`
		}, 5},
		{"release lists in probe", func(f *fakeDisplay) {
			f.raw = `{"display":true,"xtest":true,"xtest_version":"2.2","xdotool":true,"keys":[],"buttons":[],"released_keys":[]}`
		}, 5},
		{"released outside plan", func(f *fakeDisplay) { f.extra = []int{66} }, 5},
		{"helper failed", func(f *fakeDisplay) { f.helperRC = os.ErrDeadlineExceeded }, 6},
		{"docker missing", func(f *fakeDisplay) { f.helperRC = exec.ErrNotFound }, 4},
	} {
		t.Run(tc.name, func(t *testing.T) {
			tool, f, c := releaseTool(t)
			tc.set(f)
			if _, e := tool.ReleaseAll(context.Background(), c); Code(e) != tc.code {
				t.Fatal(e)
			}
		})
	}
}

func TestReleaseAllAndProbeRefuseVMAndUnknownCapsules(t *testing.T) {
	tool, r, _ := vmTool(t)
	t.Setenv("SRF_KVM_GID", "unchanged")
	c, e := tool.Start(context.Background(), vmSpec())
	if e != nil {
		t.Fatal(e)
	}
	f := &fakeDisplay{base: r, keys: heldFixture(), buttons: map[int]bool{}}
	tool.R = f
	if _, e = tool.ReleaseAll(context.Background(), c.Container); Code(e) != 4 || !strings.Contains(e.Error(), "vm capsules") {
		t.Fatal(e)
	}
	if _, e = tool.XTestProbe(context.Background(), c.Container); Code(e) != 4 {
		t.Fatal(e)
	}
	if _, e = tool.ReleaseAll(context.Background(), "srf-id-missing"); Code(e) != 4 {
		t.Fatal(e)
	}
	if _, e = tool.ReleaseAll(context.Background(), "../foreign"); Code(e) != 2 {
		t.Fatal(e)
	}
	if len(f.plans) != 0 {
		t.Fatal("helper reached", f.plans)
	}
	if _, e = (Tool{}).ReleaseAll(context.Background(), "srf-id-test"); Code(e) != 3 {
		t.Fatal(e)
	}
}

// xinputPython has no press path: every XTest fake event it can send passes is_press=0, it
// sends no motion or device events and never shells out (xdotool would bring --clearmodifiers
// re-presses). The lock filter guards the set of keys it will release.
func TestXinputHelperHasNoPressPath(t *testing.T) {
	calls := regexp.MustCompile(`XTestFake\w*Event\(`).FindAllStringIndex(xinputPython, -1)
	release := regexp.MustCompile(`XTestFake(Key|Button)Event\(d, (kc|b), 0, 0\)`).FindAllString(xinputPython, -1)
	if len(calls) != 2 || len(release) != 2 {
		t.Fatalf("fake event calls %d, release-only calls %d", len(calls), len(release))
	}
	for _, banned := range []string{"subprocess", "os.system", "exec(", "XTestFakeMotionEvent", "XTestFakeRelativeMotionEvent", "XTestFakeDevice", "XTestFakeProximity", "XWarpPointer", "XSendEvent", "1, 0)", "True, 0)"} {
		if strings.Contains(xinputPython, banned) {
			t.Error("banned helper construct", banned)
		}
	}
	for _, want := range []string{`down = {k["keycode"] for k in hk if not is_lock(k)}`, `n.endswith("_Lock")`, `k["lock_row"]`, `if kc in down and kc not in rk:`, `if b in hb and b not in rb:`} {
		if !strings.Contains(xinputPython, want) {
			t.Error("missing helper guard", want)
		}
	}
}

// Runs the real helper with host python3 and no X display (DISPLAY empty: Xlib fails locally,
// no socket, no network): it must parse, refuse a malformed plan with exit 2 and otherwise
// report display false. Skipped when python3 is absent.
func TestXinputHelperOffline(t *testing.T) {
	py, e := exec.LookPath("python3")
	if e != nil {
		t.Skip("python3 absent")
	}
	runPy := func(stdin string) (string, int) {
		cmd := exec.Command(py, "-I", "-c", xinputPython)
		cmd.Env = []string{"DISPLAY=", "PATH=/usr/bin:/bin"}
		cmd.Stdin = strings.NewReader(stdin)
		out, err := cmd.Output()
		code := 0
		if ee, ok := err.(*exec.ExitError); ok {
			code = ee.ExitCode()
		} else if err != nil {
			t.Fatal(err)
		}
		return string(out), code
	}
	for _, tc := range []struct {
		stdin   string
		code    int
		release bool
	}{
		{"", 0, false},
		{`{"keys":[50],"buttons":[1]}`, 0, true},
		{`{"keys":[50],"buttons":[1],"press":[50]}`, 2, true},
		{`{"keys":[7],"buttons":[]}`, 2, true},
		{`{"keys":[true],"buttons":[]}`, 2, true},
		{`{"keys":[],"buttons":[6]}`, 2, true},
		{`[1]`, 2, false},
		{`{`, 2, false},
		{strings.Repeat(" ", 4097), 2, false},
	} {
		out, code := runPy(tc.stdin)
		if code != tc.code {
			t.Fatalf("stdin %.40q: rc %d want %d (%s)", tc.stdin, code, tc.code, out)
		}
		var st xinputState
		dec := json.NewDecoder(strings.NewReader(out))
		dec.DisallowUnknownFields()
		if dec.Decode(&st) != nil || st.Display || st.XTest || len(st.Keys) != 0 {
			t.Fatalf("stdin %.40q: state %s", tc.stdin, out)
		}
		if code == 0 && !validState(st, tc.release) {
			t.Fatalf("stdin %.40q: invalid state %s", tc.stdin, out)
		}
	}
}
