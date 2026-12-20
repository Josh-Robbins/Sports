export function number(value: bigint | number | undefined | null): number {
  if (typeof value === "bigint") return Number(value)
  return value ?? 0
}

export function pct(value: number | undefined): string {
  if (!value) return "—"
  return `${Math.round(value * 100)}%`
}

export function pct1(value: number | undefined): string {
  if (!value) return "—"
  return `${(value * 100).toFixed(1)}%`
}

export function dec(value: number | undefined, digits = 3): string {
  if (value === undefined || Number.isNaN(value)) return "—"
  return value.toFixed(digits)
}

export function shortTime(value: string | undefined): string {
  if (!value) return "—"
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return "—"
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit"
  })
}

export function ago(value: string | undefined): string {
  if (!value) return "never"
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return "never"
  const minutes = Math.round((Date.now() - date.getTime()) / 60000)
  if (minutes < 1) return "just now"
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  return `${Math.round(hours / 24)}d ago`
}

export function statusTone(status: string): "live" | "final" | "scheduled" {
  if (status === "live") return "live"
  if (status === "final") return "final"
  return "scheduled"
}
