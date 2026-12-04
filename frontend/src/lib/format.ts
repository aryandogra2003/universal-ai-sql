export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

export function formatCount(n: number): string {
  return new Intl.NumberFormat(undefined, { notation: 'compact' }).format(n)
}

/** "14:05" today, "3 Dec" this year, otherwise "3 Dec 2025". */
export function formatShort(iso: string): string {
  const d = new Date(iso)
  const now = new Date()
  if (d.toDateString() === now.toDateString()) return d.toLocaleTimeString(undefined, { timeStyle: 'short' })
  const opts: Intl.DateTimeFormatOptions =
    d.getFullYear() === now.getFullYear() ? { day: 'numeric', month: 'short' } : { dateStyle: 'medium' }
  return d.toLocaleDateString(undefined, opts)
}
