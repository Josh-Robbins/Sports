import { statusTone } from "../lib/format"

export function StatusPill({ status, label }: { status: string; label?: string }) {
  const tone = statusTone(status)
  return (
    <span className={`pill pill-${tone}`}>
      {tone === "live" ? <span className="pill-dot" aria-hidden="true" /> : null}
      {label || status}
    </span>
  )
}
