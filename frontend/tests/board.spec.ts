import { expect, test } from "@playwright/test"

import { register } from "./auth"

// Runs against the Go server on 127.0.0.1:18080, which serves frontend/dist and
// the seeded 2026 bracket.

test("command center shows the East region, Duke and a projection", async ({ page }) => {
  await register(page)

  await expect(page.locator("h1").first()).toContainText(/bracket/i)
  await expect(page.getByRole("tab", { name: "East" })).toBeVisible()
  await expect(page.getByText("Duke", { exact: true }).first()).toBeVisible()
  await expect(page.locator(".pick-card")).toHaveCount(15)
  await expect(page.locator(".bracket-connector").first()).toBeAttached()
  await expect(page.locator(".pick-team .value").filter({ hasText: "%" }).first()).toBeVisible()
  await expect(page.locator(".pick-foot").first()).toContainText(
    /Your pick|Official result|Choose a winner|Locked/
  )
})

test("clicking a game card opens a detail page with a projection", async ({ page }) => {
  await register(page)

  const firstDetail = page.locator(".pick-detail").first()
  await expect(firstDetail).toBeVisible()
  const href = await firstDetail.getAttribute("href")
  expect(href).toMatch(/^\/game\/\d+$/)

  await firstDetail.click()

  await expect(page).toHaveURL(/\/game\/\d+$/)
  await expect(page.getByRole("heading", { name: "Projection" })).toBeVisible()
  await expect(page.locator(".prob-big")).toHaveText(/\d+%/)
  await expect(page.getByRole("heading", { name: /Duke|TBD/ }).first()).toBeVisible()
})

test("the live endpoint opens a text/event-stream for a registered stream id", async ({
  page,
  request
}) => {
  await register(page)

  // An anonymous caller cannot register a stream id.
  const anonymous = await request.post("/live.v1.ControlService/OpenStream", { data: {} })
  expect(anonymous.ok()).toBeFalsy()

  const handle = await page.request.post("/live.v1.ControlService/OpenStream", { data: {} })
  expect(handle.ok()).toBeTruthy()
  const opened = (await handle.json()) as { streamId?: string }
  expect(opened.streamId).toBeTruthy()

  const forFetch = await page.request.post("/live.v1.ControlService/OpenStream", { data: {} })
  const fetchStream = (await forFetch.json()) as { streamId: string }

  const result = await page.evaluate(async (streamId) => {
    const controller = new AbortController()
    const response = await fetch(`/live?stream_id=${encodeURIComponent(streamId)}`, {
      headers: { Accept: "text/event-stream" },
      signal: controller.signal
    })
    const contentType = response.headers.get("content-type") ?? ""
    const status = response.status

    const connected = await new Promise<boolean>((resolve) => {
      const source = new EventSource(`/live?stream_id=${encodeURIComponent(streamId)}`)
      const timer = setTimeout(() => {
        source.close()
        resolve(false)
      }, 5_000)
      source.addEventListener("open", () => {
        clearTimeout(timer)
        source.close()
        resolve(true)
      })
      source.addEventListener("error", () => {
        clearTimeout(timer)
        source.close()
        resolve(false)
      })
    })

    controller.abort()
    return { contentType, status, connected }
  }, fetchStream.streamId)

  expect(result.status).toBe(200)
  expect(result.contentType).toContain("text/event-stream")
  expect(result.connected).toBe(true)

  // No frame is asserted here. The server writes an `event: live` frame only
  // when the hub publishes, and a publish needs an operator session or a worker
  // run. This dev server has no worker running, so the check stops at "the
  // stream opens and stays open".
})
