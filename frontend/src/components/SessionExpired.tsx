export function SessionExpired() {
  return (
    <div className="page">
      <section className="panel" role="status" aria-live="polite">
        <p className="eyebrow">Session ended</p>
        <p className="muted">Your session ended. Sending you to the sign-in page…</p>
      </section>
    </div>
  )
}
