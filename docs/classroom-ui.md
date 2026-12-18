# Classroom interface and browser bridge

This branch adds an optional topic panel and optional local hold control to the existing plain JavaScript client. `static/classroom-ui/classroom.js` owns the panel state and input safety. `static/main.js` remains the only WebSocket and worklet dispatcher. Antigravity's `static/design-classroom.css` is linked after the existing stylesheets.

## Browser context

The topic panel appears only when `ready.features.context_v1 === true`. A valid current-session `snapshot.state.context` with `v:1` supplies up to six opaque thread IDs, labels, domains, effective language and two reviewed sources. The context revision is compared independently of `state.revision`; duplicate or older native snapshots never replace newer state. Member 01 can update effective language or reviewed sources without changing the thread revision, so a newer native snapshot may refresh those fields at the same context revision. Such a snapshot cannot confirm a pending topic switch. Invalid IDs or malformed payloads are ignored. The UI never infers a thread from speech or a domain. Same-domain threads remain distinct.

Clicking an inactive problem while idle sends one `context.select` over the existing socket with the current session, turn, thread ID and context revision. The active row changes only after a newer authoritative snapshot. `context_busy` and `context_stale` clear the pending action, retain the current panel and notes, and request a fresh snapshot. A confirmed selection can render `state.visible` with the existing safe visual renderer; this path does not produce playback receipts, TTFA events or audio. M1 must return the selected thread's matching `visible` scene in the same snapshot. Interruption keeps the current scene frozen as before.

The existing reply language selector is the preference. The panel labels that preference as automatic or manual and separately shows the confirmed `context.language` from the latest snapshot. A manual change requests a snapshot after the existing `language` event because Member 01 does not emit one automatically. It does not change the thread. The selector offers English because the pinned backend already accepts `en-IN` under the existing `language` event.

Source labels use text nodes. `source_url` is linked only when it parses as a public HTTPS URL without credentials or a custom port. Local hostnames and IPv4 literals are rendered as plain text. Links use `rel="noopener noreferrer"` and open in a new tab. The trust boundary is the reviewed-source contract: M1 must forward only M3 reviewed source references, never generated URLs. The UI cannot prove review status from the frozen three-field source payload. Sources clear on a new speech turn or displayed clause and return only with a newer authoritative context snapshot.

## Local classroom control

`classroom.query` is posted after `session.init`. A version 1 `classroom.state` with sequence zero enables the separate hold panel. Older worklets do not reply, so the panel stays hidden while ordinary listening continues. No classroom object goes to `/voice`.

`classroom.set` carries absolute `normal/false`, `hold/false` or `hold/true` state and increasing sequence numbers. The UI accepts only the matching latest acknowledgement from the current session. A browser input gain sits between the existing microphone source and worklet. Entering hold closes the input immediately; it opens only after a matching ready acknowledgement for an intentional press. Release closes the input before posting `hold/false`, supersedes a pending press and ignores a delayed press acknowledgement. Mute closes the gate and track muting remains authoritative. Tutor output uses its existing graph. Reconnection starts with the gate closed when hold was selected. A missing acknowledgement for an active hold configuration closes the session and requires an explicit restart. The initial query timeout on an older worklet leaves normal listening available unless hold was selected on reconnection.

The hold button uses pointer capture and supports mouse, touch, Space and Enter. Pointer cancel, lost capture, keyup, window blur, visibility loss, mute, disconnect and session teardown close the browser input. One toggle selects hold mode; a separate start/stop speaking toggle is available for users unable to hold a button. Nearby voices may still be captured while the hold input is open. This is not speaker recognition.

## Dependencies and compatibility

- M1 must implement `context_v1`, snapshot context, `context.select`, context errors and selected-thread `visible` scene restore. The pinned baseline does not provide these extensions.
- M2 must implement worklet `classroom.query`, `classroom.set` and `classroom.state` with release, sequence and busy behavior. The pinned baseline worklet does not provide them.
- M3 must provide reviewed source IDs, labels and approved HTTPS URLs or null through M1. The browser never fetches sources.
- Older servers, missing context, missing sources and older worklets retain the existing voice flow. The classroom panel is optional.

## Checks and rollback

Run `node tests/frontend/classroom/run.js`, `node tests/frontend/classroom/browser.js "C:\Program Files\Google\Chrome\Application\chrome.exe"`, syntax checks for the edited JavaScript, `node tests/frontend/design_smoke.js --static-only`, `node test_audio.js`, the existing frontend Python suite and the browser smoke suite. The browser fixture saves synthetic screenshots in a temporary directory outside the repository. Manually verify pointer, keyboard, mute, unplug, blur, hidden tab, reconnect, normal/hold switching, two same-domain problems, source chips, Hindi/Marathi and actual 200% browser zoom. No physical microphone or provider performance claims follow from fake-port tests.

Rollback by removing the stylesheet and script links and classroom panel from `static/index.html`, the classroom integration calls from `static/main.js`, the restore helper from `static/visuals.js`, then deleting the classroom module. Existing socket and worklet protocols remain untouched.
