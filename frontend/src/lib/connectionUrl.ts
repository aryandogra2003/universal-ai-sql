import type { ConnectionCreate, SslMode } from '../api/types'

const SSL_MODES: SslMode[] = ['disable', 'prefer', 'require', 'verify-full']

// Hosted providers that only accept encrypted connections.
const PROVIDERS: { suffix: string; name: string }[] = [
  { suffix: '.supabase.co', name: 'Supabase' },
  { suffix: '.supabase.com', name: 'Supabase' },
  { suffix: '.neon.tech', name: 'Neon' },
]

export function hostedProvider(host: string): string | null {
  const h = host.trim().toLowerCase()
  return PROVIDERS.find((p) => h.endsWith(p.suffix))?.name ?? null
}

/** Parse a postgres:// URL (as Supabase and Neon show it) into form fields.
 *  Runs in the browser only; the password never leaves the form until it's saved. */
export function parsePostgresUrl(
  raw: string,
): { ok: true; fields: Partial<ConnectionCreate>; provider: string | null } | { ok: false; error: string } {
  let url: URL
  try {
    url = new URL(raw.trim())
  } catch {
    return { ok: false, error: 'That doesn’t look like a connection string.' }
  }
  if (url.protocol !== 'postgres:' && url.protocol !== 'postgresql:') {
    return { ok: false, error: 'Paste a string that starts with postgresql://' }
  }
  if (!url.hostname) return { ok: false, error: 'The connection string has no host.' }

  const provider = hostedProvider(url.hostname)
  const sslParam = url.searchParams.get('sslmode')
  // libpq's verify-ca is closest to our verify-full; "allow" is closest to prefer.
  const mapped = sslParam === 'verify-ca' ? 'verify-full' : sslParam === 'allow' ? 'prefer' : sslParam
  const ssl_mode: SslMode = SSL_MODES.includes(mapped as SslMode)
    ? (mapped as SslMode)
    : provider
      ? 'require'
      : 'prefer'

  return {
    ok: true,
    provider,
    fields: {
      host: url.hostname,
      port: url.port ? Number(url.port) : 5432,
      database: decodeURIComponent(url.pathname.replace(/^\//, '')) || 'postgres',
      username: decodeURIComponent(url.username),
      // Supabase shows "[YOUR-PASSWORD]" in place of the real one.
      password: /^\[.*\]$/.test(decodeURIComponent(url.password)) ? '' : decodeURIComponent(url.password),
      ssl_mode,
    },
  }
}
