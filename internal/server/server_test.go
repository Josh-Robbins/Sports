package server

import (
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
)

func TestSPACacheAndMissingAssets(t *testing.T) {
	dir := t.TempDir()
	if err := os.Mkdir(filepath.Join(dir, "assets"), 0o755); err != nil {
		t.Fatal(err)
	}
	for name, content := range map[string]string{"index.html": "<html>board</html>", "assets/app-hash.js": "console.log('board')"} {
		if err := os.WriteFile(filepath.Join(dir, name), []byte(content), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	for _, tc := range []struct {
		path   string
		status int
		cache  string
	}{
		{"/", 200, "no-cache"},
		{"/news", 200, "no-cache"},
		{"/assets/app-hash.js", 200, "public, max-age=31536000, immutable"},
		{"/assets/missing.js", 404, ""},
		{"/live.v1.Missing/Method", 404, ""},
	} {
		response := httptest.NewRecorder()
		spaHandler(dir)(response, httptest.NewRequest("GET", tc.path, nil))
		if response.Code != tc.status || response.Header().Get("Cache-Control") != tc.cache {
			t.Errorf("%s: status=%d cache=%q", tc.path, response.Code, response.Header().Get("Cache-Control"))
		}
	}
}
