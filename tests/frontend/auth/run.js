'use strict'
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const crypto = require('node:crypto')

const src = fs.readFileSync(path.resolve(__dirname, '../../../static/auth/auth.js'), 'utf8')
const ctx = vm.createContext({
  URL,
  URLSearchParams,
  TextEncoder,
  btoa: s => Buffer.from(s, 'binary').toString('base64'),
  setTimeout: () => 1,
  clearTimeout: () => {},
  crypto: crypto.webcrypto,
})
vm.runInContext(src, ctx)
const A = ctx.AarohAuth

function makeStore() {
  const m = new Map()
  return {
    getItem: k => m.get(k) ?? null,
    setItem: (k, v) => m.set(k, String(v)),
    removeItem: k => m.delete(k),
  }
}

const cfg = {
  enabled: true,
  supabaseUrl: 'https://example.supabase.co',
  publishableKey: 'sb_publishable_test_only',
}

let passed = 0
async function test(name, fn) {
  await fn()
  passed++
  console.log('ok ' + passed + ' ' + name)
}

async function main() {
  await test('disabled by default keeps auth inert', async () => {
    const c = A.createAuthClient({ enabled: false }, { storage: makeStore(), sessionStorage: makeStore(), location: { origin: 'http://127.0.0.1:8104', search: '', pathname: '/' } })
    const s = await c.init()
    assert.equal(s.enabled, false)
    assert.equal(s.reason, 'disabled')
  })

  await test('missing Supabase config safely falls back to guest', async () => {
    const c = A.createAuthClient({ enabled: true }, { storage: makeStore(), sessionStorage: makeStore(), location: { origin: 'http://127.0.0.1:8104', search: '', pathname: '/' } })
    const s = await c.init()
    assert.equal(s.configured, false)
    assert.equal(s.reason, 'unconfigured')
    assert.match(s.error, /Guest/)
  })

  await test('rejects secret/service_role keys in browser config', () => {
    assert.equal(A.sanitizeConfig({ enabled: true, supabaseUrl: 'https://x.supabase.co', publishableKey: 'sb_secret_nope' }).configured, false)
    assert.equal(A.sanitizeConfig({ enabled: true, supabaseUrl: 'https://x.supabase.co', publishableKey: 'service_role_jwt' }).configured, false)
  })

  await test('guest mode works immediately', async () => {
    const storage = makeStore()
    const c = A.createAuthClient(cfg, { storage, sessionStorage: makeStore(), location: { origin: 'http://localhost:8104', search: '', pathname: '/' } })
    c.continueAsGuest()
    assert.equal(c.getState().guest, true)
  })

  await test('PKCE S256 redirect uses approved origin only', async () => {
    const sessionStorage = makeStore()
    let target = ''
    const c = A.createAuthClient(cfg, {
      storage: makeStore(),
      sessionStorage,
      crypto: crypto.webcrypto,
      location: { origin: 'http://127.0.0.1:8104', search: '', pathname: '/' },
      isSessionActive: () => false,
      navigate: u => { target = u },
    })
    const res = await c.signInWithGoogle()
    assert.equal(res.ok, true)
    const u = new URL(target)
    assert.equal(u.searchParams.get('provider'), 'google')
    assert.equal(u.searchParams.get('redirect_to'), 'http://127.0.0.1:8104/')
    assert.equal(u.searchParams.get('code_challenge_method'), 's256')
    assert.ok(u.searchParams.get('code_challenge').length >= 43)
    assert.ok(sessionStorage.getItem('aaroh.auth.pkce.v1'))
  })

  await test('unapproved origin is rejected', async () => {
    const c = A.createAuthClient(cfg, {
      storage: makeStore(),
      sessionStorage: makeStore(),
      crypto: crypto.webcrypto,
      location: { origin: 'https://evil.example', search: '', pathname: '/' },
      isSessionActive: () => false,
    })
    const res = await c.signInWithGoogle()
    assert.equal(res.ok, false)
    assert.match(res.error, /not approved/)
  })

  await test('active voice session blocks OAuth redirect', async () => {
    const c = A.createAuthClient(cfg, {
      storage: makeStore(),
      sessionStorage: makeStore(),
      location: { origin: 'http://localhost:8000', search: '', pathname: '/' },
      isSessionActive: () => true,
    })
    const res = await c.signInWithGoogle()
    assert.equal(res.ok, false)
    assert.match(res.error, /End the active voice session/)
  })

  await test('duplicate login clicks are blocked', async () => {
    let navs = 0
    const c = A.createAuthClient(cfg, {
      storage: makeStore(),
      sessionStorage: makeStore(),
      crypto: crypto.webcrypto,
      location: { origin: 'http://localhost:8000', search: '', pathname: '/' },
      isSessionActive: () => false,
      navigate: () => { navs++ },
    })
    const r1 = await c.signInWithGoogle()
    const r2 = await c.signInWithGoogle()
    assert.equal(r1.ok, true)
    assert.equal(r2.ok, false)
    assert.equal(navs, 1)
  })

  await test('cleans URL before code exchange and rejects cancelled/fragment tokens', async () => {
    const calls = []
    const c1 = A.createAuthClient(cfg, {
      storage: makeStore(),
      sessionStorage: makeStore(),
      location: { origin: 'http://localhost:8000', pathname: '/', search: '?error=access_denied', hash: '' },
      history: { replaceState: (_, __, p) => calls.push('clean:' + p) },
    })
    const s1 = await c1.init()
    assert.equal(s1.reason, 'cancelled')
    assert.deepEqual(calls, ['clean:/'])

    const s2 = await A.createAuthClient(cfg, {
      storage: makeStore(),
      sessionStorage: makeStore(),
      location: { origin: 'http://localhost:8000', pathname: '/', search: '', hash: '#access_token=implicit' },
      history: { replaceState: () => {} },
    }).init()
    assert.equal(s2.reason, 'cancelled')
  })

  await test('successful PKCE exchange, refresh, account switch, and logout', async () => {
    const storage = makeStore()
    const sessionStorage = makeStore()
    sessionStorage.setItem('aaroh.auth.pkce.v1', 'test-verifier')
    const events = []
    let bodySent = null
    const fetchMock = async (url, opts) => {
      if (url.includes('grant_type=pkce')) {
        bodySent = JSON.parse(opts.body)
        return { ok: true, status: 200, json: async () => ({ access_token: 'tok1', refresh_token: 'ref1', expires_at: 9999999999, user: { id: 'u1', email: 'a@example.com', user_metadata: { full_name: 'Aarav Rao' } } }) }
      }
      if (url.includes('grant_type=refresh_token')) {
        return { ok: true, status: 200, json: async () => ({ access_token: 'tok2', refresh_token: 'ref2', expires_at: 9999999999, user: { id: 'u2', email: 'b@example.com', user_metadata: { full_name: 'Meera Nair' } } }) }
      }
      return { ok: true, status: 200, json: async () => ({}) }
    }
    const c = A.createAuthClient(cfg, {
      storage,
      sessionStorage,
      fetch: fetchMock,
      location: { origin: 'http://localhost:8104', pathname: '/', search: '?code=one-time', hash: '' },
      history: { replaceState: () => events.push('cleaned') },
    })
    c.onChange(st => events.push(st))
    const initState = await c.init()
    assert.equal(events[0], 'cleaned')
    assert.equal(bodySent.auth_code, 'one-time')
    assert.equal(bodySent.code_verifier, 'test-verifier')
    assert.equal(initState.user.initials, 'AR')
    assert.equal(sessionStorage.getItem('aaroh.auth.pkce.v1'), null)

    await c.refreshSession()
    assert.equal(c.getState().user.id, 'u2')
    assert.equal(events.some(e => e && e.switched === true), true)

    await c.signOut()
    assert.equal(c.getState().user, null)
    assert.equal(storage.getItem('aaroh.auth.session.v1'), null)
  })

  await test('offline or expired exchange returns recoverable error', async () => {
    const sessionStorage = makeStore()
    sessionStorage.setItem('aaroh.auth.pkce.v1', 'v')
    const c = A.createAuthClient(cfg, {
      storage: makeStore(),
      sessionStorage,
      fetch: async () => ({ ok: false, status: 503, json: async () => ({}) }),
      location: { origin: 'http://localhost:8104', pathname: '/', search: '?code=abc', hash: '' },
      history: { replaceState: () => {} },
    })
    const s = await c.init()
    assert.equal(s.reason, 'error')
    assert.match(s.error, /Guest/)
  })

  console.log(`${passed} auth checks passed`)
}

main().catch(e => { console.error(e); process.exit(1) })
