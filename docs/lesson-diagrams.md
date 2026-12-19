# Adaptive Interactive Lesson Diagrams

The existing lesson panel accepts validated diagram cards from the streaming tutor when visuals are enabled. See [integration and rollback](interactive-learning.md).

## Run locally

From the root of this worktree, run the server in one terminal.

```powershell
python -B tests/frontend/lesson-diagrams/serve.py
```

Open [Diagram lab](http://127.0.0.1:18764/tests/frontend/lesson-diagrams/). It serves only the simulator and its assets. No microphone, provider, credentials or external assets are used. Choosing an example simulates both a response and playback start. Custom **Render** queues a card. Press **Start** to release it. The test adapter models receipt order, while production routing stays with Visuals. The examples are authored fixtures. They do not measure the model's ability to select diagrams.

Select a node to see its immediate incoming and outgoing links. Tab or use the arrow keys, then Enter or Space. Repeat the selection or press Escape to clear. Select a non-root map branch to collapse or expand it. The text list always contains every connection. Fit gives an overview, Reset returns to 100%, and wide scenes pan inside their own scroll region. Narrow maps switch to an indented tree. No motion or external layout service is required.

## Card contract

One response contains speech, the existing pipe delimiter and at most one card. Supply only the part after the pipe to `LessonDiagrams.parse`. It returns null for ordinary text, throws a short diagnostic for invalid control data and returns a graph for valid cards. Append `LessonDiagrams.render(graph)` to any HTML container. Its custom element owns and disconnects its ResizeObserver. All listeners are local to the removed subtree.

```text
|@flow[Even or odd?;Divide by 2>Zero remainder?>Yes:Even;Zero remainder?>No:Odd]
|@map[Learning;ML>Supervised>Regression;ML>Unsupervised>Clustering]
|@graph[Water cycle;Ocean>Evaporation>Clouds>Rain>Rivers>Ocean]
|@graph[Lifecycle;Ready>Dispatch:Running>Wait:Blocked>Resume:Ready;Running>Exit]
```

- Grammar is `@kind[title;path;path]`. Each path has a starting name and one or more `>destination` or `>relationship:destination` steps. Maps allow only unlabeled steps. The title is metadata. The first path starts at the flow entry or map root. Use a question and multiple outgoing paths for a decision. Terminal flow nodes have no outgoing links.
- Names define nodes directly. There are no numeric indexes or separate references. Exact case-sensitive NFC names merge. A new spelling defines a new node, so structural checks cannot detect every model typo or unsupported fact.
- The contract permits 4,096 characters in card Content. The streaming tutor normally clips at 180 and requests 384 output tokens. The patch keeps the output budget, retains one extra character to detect overflow and discards an oversized diagram wholesale. Use at most 180 characters after the pipe, 3–8 nodes, 10 edges, 48 characters per title, 32 per name and 12 per edge tag. The browser uses UTF-16 length conservatively.
- Labels start with a Unicode letter or number. Letters, numbers, combining marks, spaces and limited mathematical punctuation are accepted. The parser rejects markup, control characters, unpaired surrogates, missing steps, self-edges, duplicate links and disconnected components. Every flow or map node must be reachable from the entry. Each non-root map node has one parent, and the root has none. Graphs require weak connectivity and may cycle.
- Flow ranks ignore DFS back edges only while placing nodes. Side channels retain return and skip links. Networks fold around a ring. Trees allocate separate leaf rows. Crowded relationship tags move to a visible key and all links remain available in text. Geometry uses measured button heights and numeric SVG paths. Labels enter the document through textContent. Untrusted data never supplies markup, executable handlers, CSS or URLs.

## Runtime integration

1. In static/index.html add `<link rel="stylesheet" href="lesson-diagrams.css">` after design-visuals.css and `<script src="lesson-diagrams.js"></script>` before visuals.js. Keep the existing lesson, card, title, step, paused, visual and lessonExpand IDs. The existing aurora.js fullscreen and overlay already expand the lesson. FastAPI serves the assets through the static mount.
2. In app.py insert the following text between the optional plain card instruction and the revision instruction, followed by a separating space. This is the exact additional prompt for `VoiceConnection.stream_tutor`.

```text
For helpful or requested diagrams replace the optional card with one suffix (≤180 characters). Processes/algorithms |@flow[Title;Start>Test?>Yes:Act;Test?>No:End], categories |@map[Title;Root>A;Root>B], cycles/dependencies |@graph[Title;A>B>C>A]. Use 3-8 short nodes in reply language, connected, exact shared names, only links explained aloud. Keep syntax after |. Skip simple facts, arithmetic, formula, code and array scenes.
```

3. The same generation selects a diagram or an ordinary response. Split deltas at the first pipe before publishing spoken clauses. Quarantine a bare diagram opener if the pipe was missed. Keep the first and latest spoken clause references. At stream end emit a complete printable diagram envelope as a normal card with the original session, turn and final clause. Keep ordinary cards on the first clause. Never assign a diagram to clause.text, formula, scene or history. Preserve the current TTS queue, retries and output ordering. The separate stem_scope.py change recognizes water cycle, जलचक्र and जल चक्र, which otherwise can be redirected before chat. Unrelated-request guards remain active.
4. Route candidate cards only inside static/visuals.js draw. Reuse the existing fragment, title, step, safe caption and HUD. Invalid input is dropped before replacing the visible scene. The backend logs a bounded invalid-envelope code, and the browser records an invalid-scene reason. Structured visuals retain queue priority and the existing array, binary-search, code, formula and matrix renderers. No new scene type, WebSocket fields, second model call, API keys or audio buffers.
5. Keep the main.js socket and worklet handlers. They match session/turn/clause, queue early cards, render on playback.start or while the same clause is active and undrawn, and reject duplicates and arrivals after playback.complete. A completed scene can remain visible. playback.cut, provider failure and speech_start freeze the visible lesson and invalidate pending work. Reset or reconnect creates a fresh queue. Turning off visuals clears the scene. No diagram is persisted as a restorable structured scene.
6. After the redesign, rerun integration and regression checks against the approved SHA. Test real provider selection, language matching, barge-in, actual latency, fullscreen, context switches, and formula/code/search questions. Only normal streaming tutor responses receive this prompt. Local calculations, structured responses, legacy chat, viva and teach-back keep their own behavior. A request intercepted before normal chat may therefore receive no diagram.

## Verification

Run the simulator server first. Browser checks use Python Playwright and installed Chrome. Set CHROME_BIN for a different executable. The Python stream check requires the repository's Python 3.11 dependencies. Run from the repository root.

```powershell
node tests/frontend/lesson-diagrams/run.js
python -B tests/frontend/lesson-diagrams/browser.py
python -B tests/frontend/lesson-diagrams/browser.py --integrated .
python -B tests/frontend/lesson-diagrams/stream_check.py .
```

Chrome 159.0.8154.59 on Windows passed 12 examples at 320, 375, 390, 768, 1024, 1366 and 1920 CSS pixels and at 200% default browser zoom (verified DPR 2). Tests checked overflow, node and tag bounds, sampled paths against nodes, highlighting, keyboard, folding, zoom, interruption, invalid input, disabled mode and observer cleanup. Seven Node tests cover grammar, graph structure, layout, split points and lifecycle. Screenshots are outside Git in the sibling aaroh-diagram-check directory, named by width and sample index (0 flow, 2 graph, 3 map).

The disposable checkout passed two Python fixture tests covering 11 streamed cases and the subject gate, real dispatcher and Visuals checks with synthetic receipts, and fullscreen. The first mock speech payload was required before the fixture released the rest of the answer. Simulated PCM text, TTS arguments and receipt-confirmed histories contained no raw diagram controls. No live LLM, physical audio or provider latency was tested.

Existing Python suites passed on both checkouts (256 core, 70 speech, 85 evaluation, 2 frontend). Both passed 60 design smoke checks. Its separate manual print and live-session checks remain unverified. Standalone base regressions also passed 57 classroom checks, 12 classroom browser sizes, 15 reconnect scenarios and both test_audio.js checks.

### Local measurements

Headless Chrome at 1366 × 880, 20 warm-ups and 100 measured replacements per case. Parse samples average 100 parses each. Render measures synchronous construction, replacement and forced layout, excluding parsing, paint, network and audio. All 240 replacements retained one observed diagram, then zero after clearing.

| Case | Parse P50 / P95 (ms) | Render P50 / P95 (ms) |
| --- | --- | --- |
| Even or odd, 4 nodes | 0.004 / 0.007 | 0.9 / 1.5 |
| Network, 8 nodes and 10 labeled links | 0.008 / 0.012 | 1.4 / 2.0 |

Production assets total 20,289 bytes (16,182 JS and 4,107 CSS), 7,251 bytes separately gzip-compressed. The prompt adds 429 characters including the separating space. **Estimate only** of about 108 tokens at four characters per token, rounded up. No matching chat tokenizer is available in the project. Actual provider counts can differ, especially for punctuation and Indic text.
