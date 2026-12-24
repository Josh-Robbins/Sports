import { Link, createFileRoute, useNavigate } from "@tanstack/react-router"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { ConnectError } from "@connectrpc/connect"
import { useState } from "react"

import { authClient, writeOptions } from "../lib/client"
import { requireGuest, sessionQueryOptions } from "../lib/session"

export const Route = createFileRoute("/login")({
  beforeLoad: async ({ context }) => {
    await requireGuest(context.queryClient)
  },
  component: LoginPage
})

function LoginPage() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [error, setError] = useState("")

  const signIn = useMutation({
    mutationFn: async () => (await authClient.signIn({ email, password }, writeOptions)).session,
    onSuccess: async (session) => {
      queryClient.setQueryData(sessionQueryOptions.queryKey, session)
      await navigate({ to: "/board" })
    },
    onError: (cause) => {
      setError(cause instanceof ConnectError ? cause.rawMessage : "Sign in failed. Try again.")
    }
  })

  return (
    <div className="auth-page">
      <section className="panel auth-card" aria-label="Sign in">
        <p className="eyebrow">Welcome back</p>
        <h1>Sign in</h1>
        <p className="muted">
          Open the live board, your bracket and the model lab with your account.
        </p>

        <form
          className="auth-form"
          onSubmit={(event) => {
            event.preventDefault()
            setError("")
            signIn.mutate()
          }}
        >
          <label className="field">
            <span>Email</span>
            <input
              type="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              autoComplete="email"
              maxLength={254}
              required
            />
          </label>
          <label className="field">
            <span>Password</span>
            <input
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete="current-password"
              maxLength={72}
              required
            />
          </label>
          {error ? (
            <p className="form-error" role="alert">
              {error}
            </p>
          ) : null}
          <button className="button auth-submit" type="submit" disabled={signIn.isPending}>
            {signIn.isPending ? "Signing in…" : "Sign in"}
          </button>
        </form>

        <p className="auth-alt">
          New to the board? <Link to="/register">Create an account</Link>
        </p>
        <p className="auth-aside">
          Team operator? <Link to="/ops">Sign in on the Ops page.</Link>
        </p>
      </section>
    </div>
  )
}
