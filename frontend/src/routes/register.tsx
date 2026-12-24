import { Link, createFileRoute, useNavigate } from "@tanstack/react-router"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { ConnectError } from "@connectrpc/connect"
import { useState } from "react"

import { authClient, writeOptions } from "../lib/client"
import { requireGuest, sessionQueryOptions } from "../lib/session"

export const Route = createFileRoute("/register")({
  beforeLoad: async ({ context }) => {
    await requireGuest(context.queryClient)
  },
  component: RegisterPage
})

function RegisterPage() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [name, setName] = useState("")
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [confirm, setConfirm] = useState("")
  const [error, setError] = useState("")

  const register = useMutation({
    mutationFn: async () =>
      (await authClient.register({ name, email, password }, writeOptions)).session,
    onSuccess: async (session) => {
      queryClient.setQueryData(sessionQueryOptions.queryKey, session)
      await navigate({ to: "/board" })
    },
    onError: (cause) => {
      setError(cause instanceof ConnectError ? cause.rawMessage : "Sign up failed. Try again.")
    }
  })

  return (
    <div className="auth-page">
      <section className="panel auth-card" aria-label="Create your account">
        <p className="eyebrow">Free account</p>
        <h1>Create your account</h1>
        <p className="muted">
          Use a name, an email and a password of at least 8 characters. No email confirmation is
          needed.
        </p>

        <form
          className="auth-form"
          onSubmit={(event) => {
            event.preventDefault()
            setError("")
            if (password.length < 8) {
              setError("password must be at least 8 characters")
              return
            }
            if (password !== confirm) {
              setError("passwords do not match")
              return
            }
            register.mutate()
          }}
        >
          <label className="field">
            <span>Name</span>
            <input
              type="text"
              value={name}
              onChange={(event) => setName(event.target.value)}
              autoComplete="name"
              maxLength={80}
              required
            />
          </label>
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
              autoComplete="new-password"
              minLength={8}
              maxLength={72}
              required
            />
          </label>
          <label className="field">
            <span>Confirm password</span>
            <input
              type="password"
              value={confirm}
              onChange={(event) => setConfirm(event.target.value)}
              autoComplete="new-password"
              minLength={8}
              maxLength={72}
              required
            />
          </label>
          {error ? (
            <p className="form-error" role="alert">
              {error}
            </p>
          ) : null}
          <button className="button auth-submit" type="submit" disabled={register.isPending}>
            {register.isPending ? "Creating account…" : "Create account"}
          </button>
        </form>

        <p className="auth-alt">
          Already have an account? <Link to="/login">Sign in</Link>
        </p>
        <p className="auth-aside">
          Your bracket saves to your account and syncs across devices. This browser keeps a copy
          as a fallback.
        </p>
      </section>
    </div>
  )
}
