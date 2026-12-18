'use strict'
// Glacier Glass optional Google Auth UI. Completely inert when AAROH_AUTH_ENABLED=0
// (i.e. when window.__AAROH_AUTH__.enabled is not true).
;(() => {
  const api = globalThis.AarohAuth
  if (!api || globalThis.__AAROH_AUTH__?.enabled !== true) return

  const client = api.createAuthClient(globalThis.__AAROH_AUTH__)
  const doc = document
  let lastUserId = null

  function node(tag, cls = '', text = '') {
    const el = doc.createElement(tag)
    if (cls) el.className = cls
    if (text) el.textContent = text
    return el
  }

  function clearAccountUiState() {
    const log = doc.getElementById('log')
    if (log) {
      const empty = node('p', '', 'Your conversation will appear here.')
      empty.id = 'empty'
      log.replaceChildren(empty)
    }
    const md = doc.getElementById('markdown')
    if (md) md.textContent = ''
    const topics = doc.getElementById('classroomTopics')
    if (topics) topics.replaceChildren()
  }

  function buildOverlay() {
    const wrap = node('div', 'auth-overlay')
    wrap.id = 'aarohAuthOverlay'
    wrap.setAttribute('role', 'dialog')
    wrap.setAttribute('aria-modal', 'true')
    wrap.setAttribute('aria-labelledby', 'aarohAuthTitle')
    wrap.hidden = true

    const card = node('section', 'auth-card')
    const head = node('div', 'auth-brand')
    head.append(node('span', 'auth-orb-mini'), node('strong', '', 'Aaroh'))
    const title = node('h1', 'auth-title', 'Learn in your language.')
    title.id = 'aarohAuthTitle'
    const copy = node('p', 'auth-copy', 'Ask questions, interrupt explanations and explore STEM concepts through natural conversation.')
    const alert = node('p', 'auth-error')
    alert.id = 'aarohAuthError'
    alert.setAttribute('role', 'alert')
    alert.hidden = true

    const actions = node('div', 'auth-actions')
    const googleBtn = node('button', 'auth-btn auth-btn-primary', 'Continue with Google')
    googleBtn.id = 'aarohGoogleBtn'
    googleBtn.type = 'button'
    const guestBtn = node('button', 'auth-btn auth-btn-secondary', 'Continue as Guest')
    guestBtn.id = 'aarohGuestBtn'
    guestBtn.type = 'button'
    actions.append(googleBtn, guestBtn)

    const note = node('small', 'auth-note', 'Guest mode works immediately without signing in.')
    card.append(head, title, copy, alert, actions, note)
    wrap.append(card)
    doc.body.append(wrap)

    googleBtn.onclick = async () => {
      alert.hidden = true
      googleBtn.disabled = true
      const res = await client.signInWithGoogle()
      if (!res.ok) {
        googleBtn.disabled = false
        alert.textContent = res.error
        alert.hidden = false
      }
    }
    guestBtn.onclick = () => {
      client.continueAsGuest()
      wrap.hidden = true
    }
    return { wrap, alert, googleBtn }
  }

  function buildHeaderControl(overlay) {
    const meta = doc.querySelector('.header-meta')
    if (!meta) return null
    const host = node('div', 'auth-profile')
    host.id = 'aarohAuthProfile'
    const trigger = node('button', 'auth-profile-btn')
    trigger.type = 'button'
    trigger.setAttribute('aria-expanded', 'false')
    trigger.setAttribute('aria-haspopup', 'menu')

    const menu = node('div', 'auth-menu')
    menu.setAttribute('role', 'menu')
    menu.hidden = true
    host.append(trigger, menu)
    meta.append(host)

    trigger.onclick = () => {
      const open = menu.hidden
      menu.hidden = !open
      trigger.setAttribute('aria-expanded', String(open))
    }
    doc.addEventListener('click', (e) => {
      if (!host.contains(e.target)) {
        menu.hidden = true
        trigger.setAttribute('aria-expanded', 'false')
      }
    })
    doc.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !menu.hidden) {
        menu.hidden = true
        trigger.setAttribute('aria-expanded', 'false')
        trigger.focus()
      }
    })

    return {
      render(state) {
        trigger.replaceChildren()
        menu.replaceChildren()
        if (state.user) {
          if (state.user.avatarUrl) {
            const img = node('img', 'auth-avatar')
            img.src = state.user.avatarUrl
            img.alt = ''
            img.referrerPolicy = 'no-referrer'
            img.onerror = () => img.replaceWith(node('span', 'auth-avatar auth-initials', state.user.initials))
            trigger.append(img)
          } else {
            trigger.append(node('span', 'auth-avatar auth-initials', state.user.initials))
          }
          trigger.setAttribute('aria-label', `Account menu for ${state.user.name}`)
          const info = node('div', 'auth-menu-info')
          info.append(node('strong', '', state.user.name), node('small', '', state.user.email))
          const outBtn = node('button', 'auth-menu-item', 'Sign out')
          outBtn.type = 'button'
          outBtn.setAttribute('role', 'menuitem')
          outBtn.onclick = async () => {
            menu.hidden = true
            await client.signOut()
            clearAccountUiState()
          }
          menu.append(info, outBtn)
        } else {
          trigger.append(node('span', 'auth-guest-label', 'Sign in'))
          trigger.setAttribute('aria-label', 'Sign in with Google')
          const inBtn = node('button', 'auth-menu-item', 'Continue with Google')
          inBtn.type = 'button'
          inBtn.setAttribute('role', 'menuitem')
          inBtn.onclick = () => {
            menu.hidden = true
            overlay.wrap.hidden = false
            overlay.googleBtn.focus()
          }
          menu.append(inBtn)
        }
      },
    }
  }

  const overlay = buildOverlay()
  const header = buildHeaderControl(overlay)

  function sync(state) {
    if (state.switched || (lastUserId && !state.user)) clearAccountUiState()
    lastUserId = state.user?.id || null
    header?.render(state)
    if (state.error) {
      overlay.alert.textContent = state.error
      overlay.alert.hidden = false
      overlay.wrap.hidden = false
    } else if (state.user || state.guest) {
      overlay.wrap.hidden = true
    } else {
      overlay.wrap.hidden = false
    }
  }

  client.onChange(sync)
  client.init().then(sync)
})()
