import { Code, ConnectError } from "@connectrpc/connect"

type UnauthorizedHandler = () => void

let handler: UnauthorizedHandler | null = null

/** True when an RPC failed because the session is missing or expired. */
export function isUnauthenticatedError(error: unknown): boolean {
  return error instanceof ConnectError && error.code === Code.Unauthenticated
}

/** Routes that need a session and should redirect to sign-in on expiry. */
export function isProtectedPath(pathname: string): boolean {
  return (
    pathname === "/board" ||
    pathname === "/bracket" ||
    pathname === "/news" ||
    pathname === "/model" ||
    pathname.startsWith("/game/")
  )
}

/** main.tsx registers the redirect handler so library modules can report expiry. */
export function setUnauthorizedHandler(next: UnauthorizedHandler | null): void {
  handler = next
}

/** Report an auth error. Returns true when the error ended the session. */
export function reportUnauthorized(error: unknown): boolean {
  if (!isUnauthenticatedError(error)) {
    return false
  }
  handler?.()
  return true
}
