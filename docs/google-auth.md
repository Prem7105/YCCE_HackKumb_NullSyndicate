# Optional Google Authentication (Glacier Glass)

Status: **Isolated optional module on `feature/google-auth` — disabled by default (`AAROH_AUTH_ENABLED=0`).**
Live Google OAuth browser consent has **not** been executed in this automated run and remains **UNVERIFIED** until tested manually with the configured Supabase dashboard redirects.

## Reused from `D:\YCCE\edtech` (`b48e2e91f868dbfa333d9eff496caf81bd80c426`)

Adapted directly from `src/notebook/auth.js` and `src/notebook/auth.test.js` without introducing React, Vite, or runtime CDN scripts:
- PKCE S256 flow (`code_challenge_method=s256`), verifier held in `sessionStorage` only
- URL cleaned via `history.replaceState` **before** exchanging the one-time authorization code
- Rejects `error` query/hash params and implicit `#access_token` fragments
- Origin-only return address (`origin + '/'`) restricted to approved origins
- Persistent session storage with automatic refresh ahead of expiry and recoverable error messages

## Files Added (strictly isolated)

- `static/auth/auth.js` — Zero-dependency Supabase GoTrue REST PKCE client
- `static/auth/auth-ui.js` — Glacier Glass login overlay + header profile menu (name, email, avatar with initials fallback, Sign out) + active-session redirect guard + account-switch UI clearing
- `static/auth/auth.css` — Glacier Glass styles, 44px touch targets, blue focus rings, reduced-motion support
- `tests/frontend/auth/run.js` — Node unit/contract tests (`11` checks)
- `docs/google-auth.md` — Configuration, security notes, and integration guide

No existing Aaroh files (`app.py`, `static/index.html`, `main.js`, `audio.js`, `vad-worker.js`, `verify.js`) were modified on this branch so the freeze demo candidate stays 100% untouched.

## Environment Variables (ignored local `.env` — never commit real values)

```env
AAROH_AUTH_ENABLED=0
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_PUBLISHABLE_KEY=<sb_publishable_...>
```

Only the **publishable** key may ever be sent to the browser. `auth.js` rejects `sb_secret_*` and `service_role` strings automatically.

## Supabase Dashboard Changes (manual — preserve existing EdTech settings!)

In **Authentication → URL Configuration → Redirect URLs**, **add** (do NOT replace existing EdTech Site URL or redirect URLs):
- `http://127.0.0.1:8104/`
- `http://localhost:8104/`
- `http://127.0.0.1:8000/`
- `http://localhost:8000/`

Do not modify EdTech tables, RLS policies, or existing users. Aaroh does **not** upload audio, transcripts, or notes to Supabase.

## Security Guarantees

- No OAuth tokens passed in WebSocket URLs
- Existing WebSocket origin validation preserved
- Active voice session (`#stop` visible) blocks OAuth redirect until ended
- Logout and account switching clear transcript (`#log`), notes (`#markdown`), and classroom topic list (`#classroomTopics`)
- Missing/invalid configuration safely falls back to Guest mode

## Post-Freeze Integration Instructions for Codex

1. Cherry-pick `static/auth/*`, `tests/frontend/auth/*`, and `docs/google-auth.md` only after the demo freeze.
2. Add a minimal public config endpoint or template injection in `app.py` that outputs `window.__AAROH_AUTH__ = { enabled: false, ... }` when `AAROH_AUTH_ENABLED=0`.
3. Include `<link rel="stylesheet" href="auth/auth.css">`, `<script src="auth/auth.js"></script>`, and `<script src="auth/auth-ui.js"></script>` in `static/index.html` and update `tests/frontend/classroom/verify.js` line 43's expected asset list.
4. Run manual live Google OAuth consent on `http://127.0.0.1:8104/` and `http://localhost:8000/`.
