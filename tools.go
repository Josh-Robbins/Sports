//go:build tools

// Package tools pins the code generators so `go mod tidy` keeps them.
package tools

import (
	_ "entgo.io/ent/cmd/ent"
	_ "connectrpc.com/connect/cmd/protoc-gen-connect-go"
	_ "google.golang.org/protobuf/cmd/protoc-gen-go"
)
