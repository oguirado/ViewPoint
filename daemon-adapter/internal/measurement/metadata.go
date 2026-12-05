package measurement

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"unicode/utf8"
)

var (
	gitRevision = regexp.MustCompile(`^[0-9a-fA-F]{40}([0-9a-fA-F]{24})?$`)
	keyPrefix   = regexp.MustCompile(`(^|[^A-Za-z0-9])(sk-|AKIA|ghp_)`)
	base64URL   = regexp.MustCompile(`[A-Za-z0-9_-]+={0,2}`)
	base64Std   = regexp.MustCompile(`[A-Za-z0-9+/]+={0,2}`)
)

func runMetadata(build string) (map[string]any, error) {
	run := os.Getenv("VP_MEAS_RUN")
	if !publicString(run) || run != filepath.Base(run) || run == "." || run == ".." || strings.ContainsRune(run, 0) {
		return nil, errors.New("measurement requires a public run ID")
	}
	if !gitRevision.MatchString(build) {
		return nil, errors.New("measurement requires a build revision")
	}
	fields := map[string]any{
		"schema": "vp.meas.row.v0", "component": component, "clock": "monotonic",
		"run_id": run, "build": build, "pid": os.Getpid(),
	}
	for key, env := range map[string]string{
		"pair_id": "VP_MEAS_PAIR", "arm": "VP_MEAS_ARM", "order": "VP_MEAS_ORDER", "block": "VP_MEAS_BLOCK",
	} {
		if v := os.Getenv(env); v != "" {
			if !publicString(v) {
				return nil, errors.New("measurement harness metadata is not public")
			}
			fields[key] = v
		}
	}
	return fields, nil
}

func fingerprint(value any) (string, error) {
	raw, err := json.Marshal(value)
	if err != nil {
		return "", err
	}
	digest := sha256.Sum256(raw)
	return hex.EncodeToString(digest[:]), nil
}

func publicString(value string) bool {
	if value == "" || !utf8.ValidString(value) || strings.Contains(value, "/home/") || strings.Contains(value, "~/") || keyPrefix.MatchString(value) {
		return false
	}
	if home, err := os.UserHomeDir(); err == nil && home != "/" && (value == home || strings.Contains(value, strings.TrimSuffix(home, "/")+"/")) {
		return false
	}
	// Qualify opaque public identifiers against the sink's token patterns.
	for _, token := range base64URL.FindAllString(value, -1) {
		if len(token) < 32 {
			continue
		}
		if strings.HasSuffix(token, "=") {
			if alignedToken(token, "-_", len(token)-1) {
				return false
			}
			continue
		}
		var upper, lower, digit bool
		for i := range len(token) {
			c := token[i]
			upper = upper || ('A' <= c && c <= 'Z')
			lower = lower || ('a' <= c && c <= 'z')
			digit = digit || ('0' <= c && c <= '9')
		}
		if upper && lower && digit {
			return false
		}
	}
	for _, token := range base64Std.FindAllString(value, -1) {
		if alignedToken(token, "/", strings.LastIndexAny(token, "+=")) {
			return false
		}
	}
	return true
}

func alignedToken(token, separators string, marker int) bool {
	for i, last := len(token)%4, min(len(token)-32, marker); i <= last; i += 4 {
		if i == 0 || strings.IndexByte(separators, token[i-1]) >= 0 {
			return true
		}
	}
	return false
}
