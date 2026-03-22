import { cp, mkdir, rm } from "node:fs/promises"
import { fileURLToPath } from "node:url"
import path from "node:path"

const currentDir = path.dirname(fileURLToPath(import.meta.url))
const frontendRoot = path.resolve(currentDir, "..")
const sourceDir = path.join(frontendRoot, "dist", "client")
const targetDir = path.resolve(frontendRoot, "..", "src", "official_cbb", "static", "dashboard-app")

await rm(targetDir, { recursive: true, force: true })
await mkdir(targetDir, { recursive: true })
await cp(sourceDir, targetDir, { recursive: true })
