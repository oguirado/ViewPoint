package main

import (
	"bytes"
	"encoding/json"
	"path/filepath"
	"strings"
	"testing"
)

func TestCreateThenShow(t *testing.T) {
	root := filepath.Join(t.TempDir(), "store")
	var out, errOut bytes.Buffer
	if rc := run([]string{"create", "--store-root", root, "--id", "perplexity-1", "--label", "Perplexity main", "--domains", "perplexity.ai"}, &out, &errOut); rc != 0 {
		t.Fatal(rc, errOut.String())
	}
	if !strings.Contains(out.String(), `"profile_id":"perplexity-1"`) {
		t.Fatal(out.String())
	}
	if rc := run([]string{"create", "--store-root", root, "--id", "perplexity-1", "--label", "x", "--domains", "perplexity.ai"}, &out, &errOut); rc != 4 {
		t.Fatal("duplicate identity must be refused", rc)
	}
	if rc := run([]string{"show", "--store-root", root, "--id", "absent-1"}, &out, &errOut); rc != 4 {
		t.Fatal("absent identity", rc)
	}
	if rc := run([]string{"delete"}, &out, &errOut); rc != 2 {
		t.Fatal("unknown verb", rc)
	}
}

func TestOnlyProgramAcceptsEmptyDomainList(t *testing.T) {
	for _, browser := range []string{"program", "chromium", "firefox"} {
		t.Run(browser, func(t *testing.T) {
			root := t.TempDir()
			fields := []string{"--store-root", root, "--id", "profile-one"}
			args := append([]string{"create"}, fields...)
			args = append(args, "--label", "Synthetic profile", "--browser", browser)
			var out, errOut bytes.Buffer
			want := 2
			if browser == "program" {
				want = 0
			}
			if rc := run(args, &out, &errOut); rc != want {
				t.Fatalf("create rc %d, want %d: %s", rc, want, errOut.String())
			}
			out.Reset()
			if rc := run(append([]string{"show"}, fields...), &out, &errOut); browser != "program" {
				if rc != 4 {
					t.Fatalf("browser profile was persisted: rc %d", rc)
				}
			} else if rc != 0 {
				t.Fatal(rc, errOut.String())
			} else {
				var result struct {
					Browser string   `json:"browser"`
					Domains []string `json:"allowed_domains"`
				}
				if err := json.Unmarshal(out.Bytes(), &result); err != nil || result.Browser != "program" || result.Domains == nil || len(result.Domains) != 0 {
					t.Fatalf("expected a persisted empty Program domain list: %s", out.String())
				}
			}
		})
	}
}
