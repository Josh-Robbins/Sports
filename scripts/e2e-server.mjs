import { mkdtempSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { basename, dirname, join, resolve } from "node:path"
import { fileURLToPath } from "node:url"
import { spawn, spawnSync } from "node:child_process"

const root = fileURLToPath(new URL("../", import.meta.url))
const scratchRoot = resolve(tmpdir())
const scratch = mkdtempSync(join(scratchRoot, "ncaa-e2e-"))
const cleanup = () => {
  if (dirname(resolve(scratch)) !== scratchRoot || !basename(scratch).startsWith("ncaa-e2e-")) {
    throw new Error("Unexpected test directory")
  }
  rmSync(scratch, { recursive: true, force: true, maxRetries: 3 })
}
const binary = join(scratch, process.platform === "win32" ? "server.exe" : "server")
const env = { ...process.env, LIVE_ENV: "development", LIVE_ADDR: "127.0.0.1:18080",
  LIVE_DATABASE_URL: `file:${join(scratch, "live.db")}?_pragma=foreign_keys(1)&_pragma=busy_timeout(5000)`, LIVE_SEASON: "2026",
  LIVE_OPERATOR_PASSWORD: "test-operator", LIVE_SESSION_KEY: "test-session-key",
  LIVE_STATIC_DIR: join(root, "frontend", "dist") }
const run = (command, args) => {
  const result = spawnSync(command, args, { cwd: root, env, stdio: "inherit" })
  if (result.error || result.status !== 0) throw result.error ?? new Error(`${command} failed`)
}
let server
try {
  run("go", ["run", "./cmd/seed", "-demo", "-season", "2026"])
  run("uv", ["run", "--frozen", "--project", "worker", "python", "scripts/seed-e2e.py"])
  run("go", ["build", "-o", binary, "./cmd/server"])
  server = spawn(binary, [], { cwd: root, env, stdio: "inherit" })
  for (const signal of ["SIGINT", "SIGTERM"]) process.on(signal, () => server.kill(signal))
  server.on("exit", (code) => {
    cleanup()
    process.exitCode = code ?? 0
  })
} catch (error) {
  cleanup()
  throw error
}
