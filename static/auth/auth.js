'use strict'
// Optional Supabase Google OAuth + PKCE adapter for Aaroh (adapted from D:\YCCE\edtech).
// Disabled by default (enabled: false). Zero runtime CDN dependencies, zero secrets.
;((root) => {
  const APPROVED_ORIGINS = new Set([
    'http://127.0.0.1:8104',
    'http://localhost:8104',
    'http://127.0.0.1:8000',
    'http://localhost:8000',
  ])
  const SESSION_KEY = 'aaroh.auth.session.v1'
  const VERIFIER_KEY = 'aaroh.auth.pkce.v1'
  const GUEST_KEY = 'aaroh.auth.guest.v1'
  const REFRESH_SKEW_MS = 60_000

  function base64Url(bytes) {
    let bin = ''
    for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i])
    return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
  }

  async function createPkcePair(cryptoApi = root.crypto) {
    if (!cryptoApi?.getRandomValues || !cryptoApi?.subtle?.digest) {
      throw new Error('Secure PKCE is unavailable in this browser.')
    }
    const raw = new Uint8Array(32)
    cryptoApi.getRandomValues(raw)
    const verifier = base64Url(raw)
    const digest = new Uint8Array(
      await cryptoApi.subtle.digest('SHA-256', new TextEncoder().encode(verifier))
    )
    return { verifier, challenge: base64Url(digest), method: 's256' }
  }

  function isApprovedOrigin(origin, extra = []) {
    try {
      const normalized = new URL(origin).origin
      return APPROVED_ORIGINS.has(normalized) || extra.includes(normalized)
    } catch {
      return false
    }
  }

  function sanitizeConfig(raw) {
    const enabled = raw?.enabled === true
    const supabaseUrl = typeof raw?.supabaseUrl === 'string' ? raw.supabaseUrl.trim().replace(/\/+$/, '') : ''
    const publishableKey = typeof raw?.publishableKey === 'string' ? raw.publishableKey.trim() : ''
    const allowedOrigins = Array.isArray(raw?.allowedOrigins)
      ? raw.allowedOrigins.filter(x => typeof x === 'string')
      : []
    const configured = Boolean(
      enabled &&
      supabaseUrl &&
      /^https:\/\//.test(supabaseUrl) &&
      publishableKey &&
      !publishableKey.startsWith('sb_secret_') &&
      !/service_role/i.test(publishableKey)
    )
    return { enabled, configured, supabaseUrl, publishableKey, allowedOrigins }
  }

  function cleanAuthParams(locationObj, historyObj) {
    const params = new URLSearchParams(locationObj.search || '')
    const fragment = new URLSearchParams((locationObj.hash || '').replace(/^#/, ''))
    const hasCode = params.has('code')
    const code = params.get('code') || ''
    const failed = params.has('error') || fragment.has('error') || fragment.has('access_token')
    if (hasCode || failed) {
      historyObj?.replaceState?.(null, '', locationObj.pathname || '/')
    }
    return { hasCode, code, failed }
  }

  function userProfile(user) {
    if (!user || typeof user !== 'object') return null
    const meta = user.user_metadata || {}
    const email = typeof user.email === 'string' ? user.email : ''
    const name = String(meta.full_name || meta.name || email.split('@')[0] || 'Student').trim()
    const rawAvatar = typeof meta.avatar_url === 'string' ? meta.avatar_url : (typeof meta.picture === 'string' ? meta.picture : '')
    const avatarUrl = /^https:\/\//.test(rawAvatar) ? rawAvatar : ''
    const parts = name.split(/\s+/).filter(Boolean)
    const initials = parts.length >= 2
      ? (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
      : (name.slice(0, 2) || 'ST').toUpperCase()
    return { id: String(user.id || ''), name, email, avatarUrl, initials }
  }

  function createAuthClient(rawConfig = root.__AAROH_AUTH__, deps = {}) {
    const config = sanitizeConfig(rawConfig)
    const storage = deps.storage ?? root.localStorage
    const sessionStore = deps.sessionStorage ?? root.sessionStorage
    const fetchFn = deps.fetch ?? root.fetch?.bind(root)
    const locationObj = deps.location ?? root.location
    const historyObj = deps.history ?? root.history
    const cryptoApi = deps.crypto ?? root.crypto
    const now = deps.now ?? (() => Date.now())
    const isSessionActive = deps.isSessionActive ?? (() => {
      const stop = root.document?.getElementById?.('stop')
      return Boolean(stop && !stop.hidden)
    })

    let currentSession = null
    let refreshTimer = null
    let loginInFlight = false
    const listeners = new Set()

    const emit = (state) => {
      for (const fn of listeners) fn(state)
    }

    const readJson = (store, key) => {
      try {
        const raw = store?.getItem?.(key)
        return raw ? JSON.parse(raw) : null
      } catch {
        return null
      }
    }

    const writeJson = (store, key, value) => {
      try {
        if (value == null) store?.removeItem?.(key)
        else store?.setItem?.(key, JSON.stringify(value))
      } catch {}
    }

    const clearRefreshTimer = () => {
      if (refreshTimer != null) {
        clearTimeout(refreshTimer)
        refreshTimer = null
      }
    }

    const stateSnapshot = (extra = {}) => ({
      enabled: config.enabled,
      configured: config.configured,
      guest: Boolean(storage?.getItem?.(GUEST_KEY) === '1' && !currentSession),
      session: currentSession,
      user: userProfile(currentSession?.user),
      ...extra,
    })

    const scheduleRefresh = () => {
      clearRefreshTimer()
      if (!currentSession?.expires_at || !currentSession?.refresh_token) return
      const delay = Math.min(2_147_483_647, Math.max(5_000, currentSession.expires_at * 1000 - now() - REFRESH_SKEW_MS))
      refreshTimer = setTimeout(() => { refreshSession().catch(() => {}) }, delay)
    }

    const applySession = (next, reason = 'update') => {
      const previousUserId = currentSession?.user?.id || null
      currentSession = next && next.access_token ? next : null
      writeJson(storage, SESSION_KEY, currentSession)
      if (currentSession) storage?.removeItem?.(GUEST_KEY)
      scheduleRefresh()
      const nextUserId = currentSession?.user?.id || null
      const switched = Boolean(previousUserId && nextUserId && previousUserId !== nextUserId)
      emit(stateSnapshot({ reason, switched }))
    }

    async function postJson(path, body, token) {
      if (!fetchFn) throw new Error('Authentication service is unavailable.')
      const headers = {
        apikey: config.publishableKey,
        'Content-Type': 'application/json',
      }
      if (token) headers.Authorization = `Bearer ${token}`
      const res = await fetchFn(`${config.supabaseUrl}${path}`, {
        method: 'POST',
        headers,
        body: JSON.stringify(body),
      })
      const data = await res.json().catch(() => null)
      if (!res.ok) {
        const msg = res.status >= 500
          ? 'Authentication service is temporarily unavailable.'
          : (data?.error_description || data?.msg || 'Authentication failed.')
        const err = new Error(msg)
        err.status = res.status
        throw err
      }
      return data
    }

    async function refreshSession() {
      if (!config.configured || !currentSession?.refresh_token) return null
      try {
        const data = await postJson('/auth/v1/token?grant_type=refresh_token', {
          refresh_token: currentSession.refresh_token,
        })
        if (!data?.access_token) throw new Error('Session expired. Please sign in again.')
        applySession(data, 'refresh')
        return currentSession
      } catch {
        applySession(null, 'expired')
        emit(stateSnapshot({ error: 'Your session expired. Continue as Guest or sign in again.' }))
        return null
      }
    }

    async function init() {
      if (!config.enabled) return stateSnapshot({ reason: 'disabled' })
      if (!config.configured) return stateSnapshot({ reason: 'unconfigured', error: 'Google sign-in is not configured. Continuing in Guest mode.' })

      const { hasCode, code, failed } = cleanAuthParams(locationObj, historyObj)
      if (failed) {
        return stateSnapshot({ reason: 'cancelled', error: 'Google sign-in was cancelled or declined. Try again.' })
      }
      if (hasCode) {
        const verifier = sessionStore?.getItem?.(VERIFIER_KEY) || ''
        sessionStore?.removeItem?.(VERIFIER_KEY)
        if (!code || !verifier) {
          return stateSnapshot({ reason: 'invalid_code', error: 'Sign-in link expired. Restart Google sign-in in this browser.' })
        }
        try {
          const data = await postJson('/auth/v1/token?grant_type=pkce', {
            auth_code: code,
            code_verifier: verifier,
          })
          applySession(data, 'login')
          return stateSnapshot({ reason: 'login' })
        } catch (err) {
          const expired = err?.status && err.status < 500
          const message = expired
            ? 'Sign-in link expired. Restart Google sign-in in this browser.'
            : 'Unable to reach the authentication service. You can continue as Guest.'
          return stateSnapshot({ reason: 'error', error: message })
        }
      }

      const saved = readJson(storage, SESSION_KEY)
      if (saved?.access_token) {
        currentSession = saved
        if (saved.expires_at && saved.expires_at * 1000 <= now() + REFRESH_SKEW_MS) {
          await refreshSession()
        } else {
          scheduleRefresh()
          emit(stateSnapshot({ reason: 'restored' }))
        }
      }
      return stateSnapshot({ reason: 'ready' })
    }

    async function signInWithGoogle() {
      if (!config.enabled || !config.configured) {
        return { ok: false, error: 'Google sign-in is not configured. Continuing in Guest mode.' }
      }
      if (isSessionActive()) {
        return { ok: false, error: 'End the active voice session before signing in with Google.' }
      }
      if (loginInFlight) return { ok: false, error: 'Sign-in is already in progress.' }
      if (!isApprovedOrigin(locationObj.origin, config.allowedOrigins)) {
        return { ok: false, error: 'This origin is not approved for Google sign-in.' }
      }
      loginInFlight = true
      try {
        const { verifier, challenge, method } = await createPkcePair(cryptoApi)
        sessionStore?.setItem?.(VERIFIER_KEY, verifier)
        const redirectTo = `${new URL(locationObj.origin).origin}/`
        const authorizeUrl = new URL(`${config.supabaseUrl}/auth/v1/authorize`)
        authorizeUrl.searchParams.set('provider', 'google')
        authorizeUrl.searchParams.set('redirect_to', redirectTo)
        authorizeUrl.searchParams.set('code_challenge', challenge)
        authorizeUrl.searchParams.set('code_challenge_method', method)
        if (deps.navigate) deps.navigate(authorizeUrl.toString())
        else locationObj.assign(authorizeUrl.toString())
        return { ok: true, url: authorizeUrl.toString() }
      } catch (err) {
        loginInFlight = false
        return { ok: false, error: err?.message || 'Unable to start Google sign-in.' }
      }
    }

    function continueAsGuest() {
      storage?.setItem?.(GUEST_KEY, '1')
      emit(stateSnapshot({ reason: 'guest' }))
    }

    async function signOut() {
      clearRefreshTimer()
      const token = currentSession?.access_token
      sessionStore?.removeItem?.(VERIFIER_KEY)
      applySession(null, 'logout')
      storage?.removeItem?.(GUEST_KEY)
      if (config.configured && token && fetchFn) {
        try {
          await postJson('/auth/v1/logout', {}, token)
        } catch {}
      }
      return stateSnapshot({ reason: 'logout' })
    }

    function onChange(fn) {
      listeners.add(fn)
      return () => listeners.delete(fn)
    }

    return {
      config,
      init,
      signInWithGoogle,
      continueAsGuest,
      refreshSession,
      signOut,
      onChange,
      getState: () => stateSnapshot(),
      destroy: clearRefreshTimer,
    }
  }

  root.AarohAuth = {
    APPROVED_ORIGINS: [...APPROVED_ORIGINS],
    createPkcePair,
    isApprovedOrigin,
    sanitizeConfig,
    cleanAuthParams,
    userProfile,
    createAuthClient,
  }
})(typeof globalThis !== 'undefined' ? globalThis : window)
