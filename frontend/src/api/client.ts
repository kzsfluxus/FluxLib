// Vékony fetch-burkoló az API-hoz. A `/api` előtag mögött szól a backendhez
// (production: nginx proxy; fejlesztés: Vite dev-proxy). A JWT-t a localStorage
// tárolja, és minden kéréshez Bearer-fejlécként csatoljuk.

const BASE = '/api'
const TOKEN_KEY = 'fluxlib.token'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

export function setToken(token: string | null): void {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

function authHeaders(): Record<string, string> {
  const token = getToken()
  return token ? { Authorization: `Bearer ${token}` } : {}
}

async function parse<T>(res: Response): Promise<T> {
  if (res.status === 204) return undefined as T
  const text = await res.text()
  const body = text ? JSON.parse(text) : null
  if (!res.ok) {
    if (res.status === 401) setToken(null)
    const detail =
      body && typeof body.detail === 'string' ? body.detail : res.statusText
    throw new ApiError(res.status, detail)
  }
  return body as T
}

export const api = {
  async get<T>(path: string): Promise<T> {
    const res = await fetch(BASE + path, { headers: { ...authHeaders() } })
    return parse<T>(res)
  },

  async post<T>(path: string, body?: unknown): Promise<T> {
    const res = await fetch(BASE + path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
    return parse<T>(res)
  },

  // OAuth2 jelszavas bejelentkezés: űrlap-kódolt törzs (username/password).
  async postForm<T>(path: string, fields: Record<string, string>): Promise<T> {
    const res = await fetch(BASE + path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams(fields).toString(),
    })
    return parse<T>(res)
  },
}
