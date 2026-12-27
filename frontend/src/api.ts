/**
 * Client API : session Django (cookie HttpOnly) + jeton CSRF + société active.
 * La société active est transmise dans l'en-tête X-Company-Id ; le serveur
 * vérifie à chaque requête que l'utilisateur y a accès.
 */

export class ApiError extends Error {
  status: number
  fields: Record<string, string[]>
  constructor(status: number, message: string, fields: Record<string, string[]> = {}) {
    super(message)
    this.status = status
    this.fields = fields
  }
}

let activeCompanyId: number | null = null
export function setActiveCompanyId(id: number | null) {
  activeCompanyId = id
}

function getCookie(name: string): string | null {
  const m = document.cookie.match(new RegExp('(?:^|; )' + name + '=([^;]*)'))
  return m ? decodeURIComponent(m[1]) : null
}

let onUnauthorized: (() => void) | null = null
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorized = fn
}

function normalizeErrors(data: unknown): { message: string; fields: Record<string, string[]> } {
  if (!data || typeof data !== 'object') return { message: 'Erreur inattendue.', fields: {} }
  const fields: Record<string, string[]> = {}
  let message = ''
  for (const [k, v] of Object.entries(data as Record<string, unknown>)) {
    const list = Array.isArray(v) ? v.map(String) : [String(v)]
    if (k === 'detail' || k === 'non_field_errors') message = list.join(' ')
    else fields[k] = list
  }
  if (!message) message = Object.values(fields)[0]?.[0] ?? 'Veuillez corriger les erreurs.'
  return { message, fields }
}

export async function api<T = unknown>(
  path: string,
  options: { method?: string; body?: unknown; params?: Record<string, string | number | boolean | undefined | null> } = {},
): Promise<T> {
  const method = (options.method ?? 'GET').toUpperCase()
  let url = '/api' + path
  if (options.params) {
    const qs = new URLSearchParams()
    for (const [k, v] of Object.entries(options.params)) {
      if (v !== undefined && v !== null && v !== '') qs.set(k, String(v))
    }
    const s = qs.toString()
    if (s) url += (url.includes('?') ? '&' : '?') + s
  }
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  if (activeCompanyId) headers['X-Company-Id'] = String(activeCompanyId)
  if (method !== 'GET' && method !== 'HEAD') {
    const token = getCookie('csrftoken')
    if (token) headers['X-CSRFToken'] = token
  }
  const res = await fetch(url, {
    method,
    headers,
    credentials: 'same-origin',
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  })
  if (res.status === 204) return undefined as T
  let data: unknown = null
  const text = await res.text()
  if (text) {
    try {
      data = JSON.parse(text)
    } catch {
      data = { detail: text.slice(0, 200) }
    }
  }
  if (!res.ok) {
    if ((res.status === 401 || res.status === 403) && path !== '/auth/login/' && onUnauthorized) {
      const detail = (data as { detail?: string } | null)?.detail ?? ''
      if (/authentification|identification|Authentication credentials/i.test(detail)) onUnauthorized()
    }
    const { message, fields } = normalizeErrors(data)
    throw new ApiError(res.status, message, fields)
  }
  return data as T
}

export interface Paginated<T> {
  count: number
  next: string | null
  previous: string | null
  results: T[]
}

export async function ensureCsrf() {
  await api('/auth/csrf/')
}

function authHeaders(): Record<string, string> {
  const h: Record<string, string> = {}
  if (activeCompanyId) h['X-Company-Id'] = String(activeCompanyId)
  const token = getCookie('csrftoken')
  if (token) h['X-CSRFToken'] = token
  return h
}

/** Envoi d'un fichier (multipart) : import Excel. */
export async function upload<T = unknown>(path: string, form: FormData): Promise<T> {
  const res = await fetch('/api' + path, { method: 'POST', headers: authHeaders(), body: form, credentials: 'same-origin' })
  const text = await res.text()
  let data: unknown = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = { detail: text.slice(0, 200) }
  }
  if (!res.ok) {
    const { message, fields } = normalizeErrors(data)
    const err = new ApiError(res.status, message, fields)
    ;(err as ApiError & { data?: unknown }).data = data
    throw err
  }
  return data as T
}

/** Téléchargement d'un fichier généré (Excel, PDF). */
export async function download(path: string, params: Record<string, string | number | boolean | undefined | null> = {}) {
  const qs = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') qs.set(k, String(v))
  const res = await fetch('/api' + path + (qs.toString() ? '?' + qs : ''), { headers: authHeaders(), credentials: 'same-origin' })
  if (!res.ok) {
    let msg = 'Téléchargement impossible.'
    try {
      msg = normalizeErrors(await res.json()).message
    } catch { /* binaire */ }
    throw new ApiError(res.status, msg)
  }
  const blob = await res.blob()
  const cd = res.headers.get('Content-Disposition') ?? ''
  const name = cd.match(/filename="?([^";]+)"?/)?.[1] ?? 'export'
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 2000)
}
