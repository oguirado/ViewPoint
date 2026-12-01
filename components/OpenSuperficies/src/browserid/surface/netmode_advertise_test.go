package surface

import (
	"strings"
	"testing"
)

// A client offered open would start capsules that netPreflight refuses with code 3.
func TestAdvertisedNetModesMatchOpenPreflight(t *testing.T) {
	modes := strings.Split(AdvertisedNetModes(), ",")
	has := map[string]bool{}
	for _, m := range modes {
		has[m] = true
	}
	if !has[NetLegacy] || !has[NetProxied] {
		t.Fatalf("legacy and proxied must stay advertised: %q", AdvertisedNetModes())
	}
	if has[NetOpen] != openImageReady {
		t.Fatalf("open advertised=%v but openImageReady=%v", has[NetOpen], openImageReady)
	}
	if !openImageReady {
		e := Tool{}.netPreflight(StartSpec{Net: NetOpen})
		if e == nil {
			t.Fatal("open preflight must refuse while the image lacks open support")
		}
	}
}
