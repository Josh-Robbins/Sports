import { create } from "@bufbuild/protobuf"
import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query"
import { redirect, useNavigate } from "@tanstack/react-router"

import { SessionSchema, type Session } from "../gen/live/v1/domain_pb"
import { authClient, writeOptions } from "./client"
import { liveClient } from "./live"

export const signedOutSession: Session = create(SessionSchema, {
  operator: false,
  userId: 0n
})

export const sessionQueryOptions = {
  queryKey: ["session"] as const,
  queryFn: async (): Promise<Session | undefined> => (await authClient.getSession({})).session,
  staleTime: 30_000,
  refetchInterval: 60_000,
  refetchOnWindowFocus: true
}

export function useSession() {
  return useQuery(sessionQueryOptions)
}

export function isSignedIn(session?: Session): boolean {
  return Boolean(session && (session.operator || session.userId))
}

export function sessionLabel(session?: Session): string {
  if (!session) return ""
  if (session.operator) return "Operator"
  return session.name || session.email
}

/** Drop private data and mark the cached session as signed out. */
export function clearSessionData(queryClient: QueryClient): void {
  queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== "session" })
  queryClient.setQueryData(sessionQueryOptions.queryKey, signedOutSession)
}

/** Route guard: send anonymous visitors to the sign-in page. */
export async function requireAccount(queryClient: QueryClient): Promise<Session> {
  const session = await queryClient.ensureQueryData(sessionQueryOptions)
  if (!session || !isSignedIn(session)) {
    throw redirect({ to: "/login" })
  }
  return session
}

/** Route guard: send signed-in visitors from the public pages to the board. */
export async function requireGuest(queryClient: QueryClient): Promise<void> {
  const session = await queryClient.ensureQueryData(sessionQueryOptions)
  if (session && isSignedIn(session)) {
    throw redirect({ to: "/board" })
  }
}

/** Sign out, drop cached account data and return to the front page. */
export function useSignOut() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  return useMutation({
    mutationFn: async () => (await authClient.logout({}, writeOptions)).ok,
    onSuccess: async () => {
      liveClient.stop()
      queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== "session" })
      await queryClient.invalidateQueries({ queryKey: ["session"] })
      await navigate({ to: "/" })
    }
  })
}
