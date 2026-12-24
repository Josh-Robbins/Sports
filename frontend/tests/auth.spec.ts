import { expect, test } from "@playwright/test"

import { TEST_PASSWORD, register, signIn, uniqueEmail } from "./auth"

test("the front page advertises the app and guards the board", async ({ page }) => {
  await page.goto("/")

  await expect(page.getByRole("heading", { level: 1 })).toContainText(/bracket/i)
  await expect(page.getByText("Pick every game to the champion")).toBeVisible()
  await expect(page.getByText("Run 10,000 futures").first()).toBeVisible()
  await expect(page.getByText("Graded only on pregame calls")).toBeVisible()
  await expect(page.getByText("Headlines with honest context")).toBeVisible()
  await expect(page.getByRole("link", { name: "Create free account" }).first()).toBeVisible()

  await page.goto("/board")
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible()

  await page.goto("/game/1")
  await expect(page).toHaveURL(/\/login$/)
})

test("register, sign out and sign in again", async ({ page }) => {
  const email = await register(page, uniqueEmail("flow"), "Casey Fan")
  await expect(page.locator(".nav-user")).toHaveText("Casey Fan")
  await expect(page.locator(".arena-card")).toContainText("points")

  await page.getByRole("button", { name: "Sign out" }).click()
  await expect(page).toHaveURL(/\/$/)
  await expect(page.getByRole("heading", { level: 1 })).toContainText(/bracket/i)

  await page.goto("/login")
  await page.getByLabel("Email", { exact: true }).fill(email)
  await page.getByLabel("Password", { exact: true }).fill("wrong-password")
  await page.getByRole("button", { name: "Sign in" }).click()
  await expect(page.locator(".form-error")).toContainText(/wrong email or password/i)

  await page.getByLabel("Password", { exact: true }).fill(TEST_PASSWORD)
  await page.getByRole("button", { name: "Sign in" }).click()
  await expect(page).toHaveURL(/\/board$/)
  await expect(page.locator(".nav-user")).toHaveText("Casey Fan")
})

test("operator sign-in unlocks the Ops page", async ({ page }) => {
  await page.goto("/ops")

  await expect(page.getByRole("heading", { name: "Operations" })).toBeVisible()
  await expect(page.getByRole("heading", { name: "Jobs" })).toHaveCount(0)

  await page.getByLabel("Operator password").fill("test-operator")
  await page.getByRole("button", { name: "Sign in" }).click()

  await expect(page.locator(".nav-user")).toHaveText("Operator")
  await expect(page.getByRole("heading", { name: "Jobs" })).toBeVisible()
})

test("an expired session sends board, news, model and game pages to sign in", async ({ page }) => {
  const email = await register(page)
  await expect(page.locator(".arena-card__local")).toHaveText("SYNCED")
  await page.context().clearCookies()

  const openCard = page.locator(".pick-card--open").filter({ has: page.locator("button.pick-team") }).first()
  const buttons = openCard.locator("button.pick-team")
  const target = (await buttons.nth(0).getAttribute("aria-pressed")) === "true" ? 1 : 0
  await buttons.nth(target).click()
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible()

  await signIn(page, email)
  await expect(page.locator(".arena-card__local")).toHaveText("SYNCED")
  await page.context().clearCookies()
  await page.getByRole("link", { name: "News" }).click()
  await expect(page).toHaveURL(/\/login$/)

  await signIn(page, email)
  await expect(page.locator(".arena-card__local")).toHaveText("SYNCED")
  await page.context().clearCookies()
  await page.getByRole("link", { name: "Model" }).click()
  await expect(page).toHaveURL(/\/login$/)

  await signIn(page, email)
  await expect(page.locator(".arena-card__local")).toHaveText("SYNCED")
  await page.context().clearCookies()
  await page.locator(".pick-detail").first().click()
  await expect(page).toHaveURL(/\/login$/)
})

test("a saved bracket follows the account to another browser", async ({ browser }) => {
  const baseURL = "http://127.0.0.1:18080"
  const email = uniqueEmail("sync")

  const contextA = await browser.newContext({ baseURL })
  const pageA = await contextA.newPage()
  await register(pageA, email, "Sync Fan")
  await expect(pageA.locator(".arena-card__local")).toHaveText("SYNCED")

  const openA = pageA.locator(".pick-card--open").filter({ has: pageA.locator("button.pick-team") }).first()
  const buttonsA = openA.locator("button.pick-team")
  const target = (await buttonsA.nth(0).getAttribute("aria-pressed")) === "true" ? 1 : 0
  const savedPick = pageA.waitForResponse(
    (response) =>
      response.url().includes("/live.v1.BoardService/SaveBracket") && response.ok()
  )
  await buttonsA.nth(target).click()
  await savedPick
  await expect(buttonsA.nth(target)).toHaveAttribute("aria-pressed", "true")
  await expect(pageA.locator(".arena-card__local")).toHaveText("SYNCED")
  await contextA.close()

  const contextB = await browser.newContext({ baseURL })
  const pageB = await contextB.newPage()
  await signIn(pageB, email)
  const openB = pageB.locator(".pick-card--open").filter({ has: pageB.locator("button.pick-team") }).first()
  await expect(openB.locator("button.pick-team").nth(target)).toHaveAttribute("aria-pressed", "true")
  await expect(pageB.locator(".arena-card__local")).toHaveText("SYNCED")
  await contextB.close()
})
