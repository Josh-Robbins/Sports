#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
mkdir -p .tools/bin
export GOBIN="$(pwd)/.tools/bin"
export PATH="$GOBIN:$PATH"
go install github.com/bufbuild/buf/cmd/buf@v1.47.2
go install google.golang.org/protobuf/cmd/protoc-gen-go@v1.36.12
go install connectrpc.com/connect/cmd/protoc-gen-connect-go@v1.21.1
npm --prefix frontend ci --no-audit --no-fund
buf generate
