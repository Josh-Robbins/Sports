//go:build tools

// Package tools pins the code generators so `go mod tidy` keeps them.
package tools

import (
	_ "entgo.io/ent/cmd/ent"
	_ "github.com/bufbuild/buf/cmd/buf"
	_ "google.golang.org/protobuf/cmd/protoc-gen-go"
)
