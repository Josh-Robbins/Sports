import { defineConfig, loadEnv } from "vite"
import viteReact from "@vitejs/plugin-react"
import { tanstackStart } from "@tanstack/react-start/plugin/vite"

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "")
  const apiProxyTarget = env.VITE_API_PROXY_TARGET || "http://127.0.0.1:8000"

  return {
    base: "/dashboard/",
    server: {
      host: "127.0.0.1",
      port: 3000,
      proxy: {
        "/bracket": { target: apiProxyTarget, changeOrigin: true },
        "/stream-health": { target: apiProxyTarget, changeOrigin: true },
        "/watches": { target: apiProxyTarget, changeOrigin: true },
        "/watch-runs": { target: apiProxyTarget, changeOrigin: true },
        "/checkpoints": { target: apiProxyTarget, changeOrigin: true },
        "/tournaments": { target: apiProxyTarget, changeOrigin: true },
        "/stream": { target: apiProxyTarget, changeOrigin: true },
        "/docs": { target: apiProxyTarget, changeOrigin: true },
        "/openapi.json": { target: apiProxyTarget, changeOrigin: true },
        "/healthz": { target: apiProxyTarget, changeOrigin: true }
      }
    },
    build: {
      outDir: "./dist",
      emptyOutDir: true
    },
    resolve: {
      tsconfigPaths: true
    },
    plugins: [
      tanstackStart({
        spa: {
          enabled: true
        }
      }),
      viteReact()
    ]
  }
})
