import { expect, type Page } from "@playwright/test"

export const TEST_PASSWORD = "bracket-pass-123"

export function uniqueEmail(label = "fan"): string {
  return `${label}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`
}

export async function register(
  page: Page,
  email = uniqueEmail(),
  name = "Test Fan"
): Promise<string> {
  await page.goto("/register")
  await expect(
    page.getByRole("heading", { level: 1, name: "Create your account" })
  ).toBeVisible()
  await page.getByLabel("Name", { exact: true }).fill(name)
  await page.getByLabel("Email", { exact: true }).fill(email)
  await page.getByLabel("Password", { exact: true }).fill(TEST_PASSWORD)
  await page.getByLabel("Confirm password", { exact: true }).fill(TEST_PASSWORD)
  await page.getByRole("button", { name: "Create account" }).click()
  await expect(page).toHaveURL(/\/board$/)
  return email
}

export async function signIn(
  page: Page,
  email: string,
  password = TEST_PASSWORD
): Promise<void> {
  await page.goto("/login")
  await page.getByLabel("Email", { exact: true }).fill(email)
  await page.getByLabel("Password", { exact: true }).fill(password)
  await page.getByRole("button", { name: "Sign in" }).click()
  await expect(page).toHaveURL(/\/board$/)
}
