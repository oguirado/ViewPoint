package surface

import (
	"context"
	"encoding/json"
	"os/exec"
	"strings"
	"testing"
	"time"
	"unicode/utf8"
)

// Exercise the actual offline shim mapper, not a Go reimplementation of it.
// The contenteditable fixture has a wrapper with no StaticText descendants.
func TestAXEditableContenteditableFixture(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, "python3", "-B", "-c", `
import sys, json
sys.path.insert(0, '../../../scripts/identity')
from test_ax_shim import ax, composer_fixture
w, tree, dom, metrics = composer_fixture('first\n  second 😀é\n')
selector = ax.node_id(w['id'], 3)
assert ax.map_snapshot(w, 1, tree, dom, metrics, text_container=ax.node_id(w['id'], 2))['text']['text'] == ''
print(json.dumps(ax.map_snapshot(w, 1, tree, dom, metrics, text_of=selector)))
`)
	raw, err := cmd.Output()
	if err != nil {
		t.Fatal(err)
	}
	var m map[string]any
	if err := json.Unmarshal(raw, &m); err != nil {
		t.Fatal(err)
	}
	text := m["editable_text"].(map[string]any)
	selector := text["id"].(string)
	out, err := validateAXRead(raw, Window{ID: "w1", W: 1280, H: 900}, 1, "", selector)
	if err != nil {
		t.Fatal(err)
	}
	var got map[string]any
	_ = json.Unmarshal(out, &got)
	if got["editable_text"].(map[string]any)["text"] != "first\n  second 😀é\n" {
		t.Fatal("contenteditable exact text lost")
	}
	// Negative controls: empty text with positive length and a length from
	// another observation must both fail the production validator.
	for _, mutation := range []func(){
		func() { text["text"], text["bytes"] = "", 0 },
		func() { text["value_len"] = 999 },
	} {
		_ = json.Unmarshal(raw, &m)
		text = m["editable_text"].(map[string]any)
		mutation()
		bad, _ := json.Marshal(m)
		if _, err := validateAXRead(bad, Window{ID: "w1", W: 1280, H: 900}, 1, "", selector); Code(err) != 5 {
			t.Fatal("readback mutant survived", Code(err))
		}
	}
}

func TestAXEditableValidationAndTransport(t *testing.T) {
	value := "line one\n 😀é\n"
	for _, mode := range []string{"exact", "cap", "unicode-cap", "empty", "different-row-length", "noneditable", "missing-row", "wrong-id", "false-truncation", "missing-truncation"} {
		t.Run(mode, func(t *testing.T) {
			tool, r, _, _ := setup(t)
			c := start(t, tool)
			s, _ := tool.load(c.Container)
			s.Seq["w1"] = 1
			if err := tool.save(s); err != nil {
				t.Fatal(err)
			}
			m := axFixture()
			el := m["elements"].([]any)[0].(map[string]any)
			text := map[string]any{"id": "ab12cd34", "text": value, "bytes": len(value), "value_len": utf8.RuneCountInString(value), "length_unit": "unicode_code_points", "truncated": false}
			el["value_len"] = text["value_len"]
			m["editable_text"] = text
			code := 0
			switch mode {
			case "cap", "unicode-cap":
				prefix, length := strings.Repeat("x", 65536), 65537
				if mode == "unicode-cap" {
					prefix, length = strings.Repeat("€", 21845), 22000
				}
				text["text"], text["bytes"], text["value_len"], text["truncated"] = prefix, len(prefix), length, true
				el["value_len"] = length
			case "empty":
				text["text"], text["bytes"] = "", 0
				code = 5
			case "different-row-length":
				el["value_len"] = 1
				code = 5
			case "noneditable":
				el["role"], el["value_len"] = "button", nil
				code = 5
			case "missing-row":
				m["elements"] = []any{}
				code = 5
			case "wrong-id":
				text["id"] = "aa12"
				code = 5
			case "false-truncation":
				text["truncated"] = true
				code = 5
			case "missing-truncation":
				delete(text, "truncated")
				code = 5
			}
			raw, _ := json.Marshal(m)
			ar := &axFakeRunner{fakeRunner: r, reply: raw}
			tool.R = ar
			if _, err := tool.AXTextOf(context.Background(), c.Container, "w1", "ab12cd34"); Code(err) != code {
				t.Fatal("unexpected readback code", Code(err), code)
			}
			var q map[string]any
			if json.Unmarshal(ar.request, &q) != nil || q["text_of"] != "ab12cd34" || q["text_container"] != nil {
				t.Fatal("wrong selector transport")
			}
		})
	}
}
