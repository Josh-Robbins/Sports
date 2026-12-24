import { expect, test } from "@playwright/test"

import { register } from "./auth"

// Runs against the Go server on 127.0.0.1:18080, which serves frontend/dist,
// the seeded 2026 bracket and the ESPN news rows applied from the worker.

test("the command center seeds a local bracket and saves a changed pick", async ({ page }) => {
  await register(page)
  await page.goto("/bracket?region=East")

  await expect(page).toHaveURL(/\/board\?region=East$/)
  await expect(page.getByRole("heading", { level: 1 })).toContainText(/bracket/i)
  await expect(page.locator(".arena-card")).toContainText("points")
  await expect(page.locator(".arena-card")).toContainText("Your champion")
  await expect(page.locator(".pick-card")).toHaveCount(15)

  const key = await page.evaluate(() =>
    Object.keys(localStorage).find((name) => name.startsWith("live.bracket."))
  )
  expect(key).toMatch(/^live\.bracket\.user\.\d+\.\d+$/)

  const openCard = page.locator(".pick-card--open").filter({ has: page.locator("button.pick-team") }).first()
  const alternate = openCard.locator("button.pick-team").nth(1)
  await expect(alternate).toBeVisible()
  await alternate.click()
  await expect(alternate).toHaveAttribute("aria-pressed", "true")

  const saved = await page.evaluate((name) => {
    const value = name ? localStorage.getItem(name) : null
    return value ? (JSON.parse(value) as { picks?: Record<string, unknown> }) : null
  }, key)
  expect(saved).not.toBeNull()
  expect(Object.keys(saved?.picks ?? {}).length).toBeGreaterThan(0)

  await page.reload()
  const reloaded = page
    .locator(".pick-card--open")
    .filter({ has: page.locator("button.pick-team") })
    .first()
    .locator("button.pick-team")
    .nth(1)
  await expect(reloaded).toHaveAttribute("aria-pressed", "true")
})

test("the probability lab runs a simulation", async ({ page }) => {
  await register(page)

  await page.getByRole("button", { name: "Run 10,000 futures" }).click()

  await expect(page.locator(".odds-dial__core span")).toHaveText("title chance")
  await expect(page.locator(".odds-dial__core strong")).toContainText("%")
  await expect(page.locator(".odds-scoreline")).toContainText("Expected score")
  await expect(page.locator(".odds-mini-grid")).toContainText("Simulations")
})

test("news page shows headlines, tone and team mood", async ({ page }) => {
  await register(page)
  await page.goto("/news")

  await expect(page.getByRole("heading", { name: "News & mood" })).toBeVisible()
  await expect(page.locator(".news-card").first()).toBeVisible()
  expect(await page.locator(".news-card").count()).toBeGreaterThan(10)
  await expect(page.locator(".news-card h2 a").first()).toHaveAttribute("href", /^https?:\/\//)
  await expect(page.locator(".news-card .tone-pill").first()).toBeVisible()
  await expect(page.getByRole("heading", { name: "Headline tone" })).toBeVisible()

  await page.getByRole("tab", { name: "Negative" }).click()
  await expect(page.locator(".news-filter__count")).toContainText(/stories/)
})
