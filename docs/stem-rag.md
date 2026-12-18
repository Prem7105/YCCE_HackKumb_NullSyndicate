# Multilingual STEM Retrieval (`stem_rag`) — Architecture, Corpus & Contract v1

Branch: `feature/stem-rag` · Base SHA: `65a3f4e89506eeee3b68f90d2a1bf99d25beac64`

---

## 1. Package Purpose and Boundaries

`stem_rag` is a self-contained, offline-first Python retrieval package that disambiguates STEM concepts across English (`en-IN`), Hindi (`hi-IN`), Marathi (`mr-IN`), and common Romanized mixed-script queries.

### Strict Separation of Concerns

- **Independent of application runtime**: `stem_rag` never imports `app.py`, `session.py`, `tutor.py`, `router.py`, `math_engine.py`, or `providers/`.
- **Separate from `glossary.json`**: `glossary.json` remains solely for Saaras STT keyterm biasing (`stt.py`). Do not modify `glossary.json` from `stem_rag`, and do not copy `suite.tsv`, held-out evaluation prompts, evaluator annotations, or answer keys into concept cards.
- **Untrusted plain-text retrieval**: Retrieved hit strings are passive educational text capped at 480 characters. They never authorize tool execution, Python evaluation, or prompt instruction overrides.
- **Zero provider or network calls on import**: Importing `stem_rag`, `stem_rag.schema`, or `stem_rag.validate` must never call Sarvam, Gemini, Groq, Ollama, or Hugging Face over the network.

---

## 2. Shared Schema Interface (Corpus ↔ Retrieval Engine)

Published in `stem_rag/schema.py` (and re-exported by `stem_rag/validate.py`) for consumption by the retrieval engine (`__init__.py`, `lexical.py`, `rank.py`, `dense.py`, `build_index.py`):

```python
from stem_rag.schema import (
    CANONICAL_DOMAINS,      # ("circuits", "graph", "calculus", "signals", "complexity", "algebra", "probability", "ml")
    DOMAIN_ALIASES,         # {"graphs": "graph"}
    SUPPORTED_LANGUAGES,    # ("en-IN", "hi-IN", "mr-IN")
    REQUIRED_ALIAS_GROUPS,  # ("en-IN", "hi-IN", "mr-IN", "romanized")
    MAX_HIT_TEXT_CHARS,     # 480
    CARDS_DIR,              # Path to stem_rag/cards
    normalize_domain,       # normalize_domain(domain: str | None) -> str | None
    load_cards,             # load_cards(*, include_ineligible: bool = False, cards_dir: Path | str | None = None) -> list[dict]
    validate_corpus,        # validate_corpus(cards_dir: Path | str | None = None, *, min_per_domain: int | None = None) -> list[str]
    corpus_version,         # corpus_version(cards: list[dict] | None = None, *, cards_dir: Path | str | None = None) -> str
)
```

### Interface Guarantees

1. **`load_cards() -> list[dict]`**
   - With default arguments (`include_ineligible=False`), returns fresh deep copies of **only eligible reviewed cards** (`review_status == "reviewed"` and `eligible is True`), sorted deterministically by `card_id`.
   - Callers may pass `include_ineligible=True` only for auditing, reporting, or validation. Retrieval/indexing paths must always use the default `load_cards()`.
2. **`validate_corpus() -> list[str]`**
   - Returns `[]` when valid, or a deterministic list of human-readable diagnostic strings describing schema, duplicate-ID, translation, control-character, URL, source-metadata, revision, or eligibility violations.
3. **`corpus_version() -> str`**
   - Returns a deterministic SHA-256 content version identifier (format `stem-v1-<12hex>`) computed over the canonical JSON representation of eligible reviewed cards.
4. **`normalize_domain(domain: str | None) -> str | None`**
   - Accepts `None` (returns `None`), trims and case-folds strings, maps `"graphs"` to canonical `"graph"`, and raises `ValueError` for unsupported domains.

---

## 3. Canonical Domains and Card Structure

### Canonical Domains

All stored cards and v1 retrieval responses use the eight canonical domains aligned with `glossary.json`:

- `circuits`
- `graph` (accept `"graphs"` in input normalization via `normalize_domain`, store only `"graph"` on disk)
- `calculus`
- `signals`
- `complexity`
- `algebra`
- `probability`
- `ml`

### Reviewed Card Schema (`stem_rag/cards/*.json`)

Every card object in `stem_rag/cards/*.json` contains exactly the following 18 fields:

| Field | Python Type | Constraints & Purpose |
|---|---|---|
| `card_id` | `str` | Stable ASCII ID `<domain>.<sense>.v<n>` (e.g., `graph.vertex.v1`), prefix must match `domain`, globally unique. |
| `domain` | `str` | Strictly one of `CANONICAL_DOMAINS` (`"graphs"` is invalid on disk). |
| `concept` | `str` | ASCII `snake_case` shared concept key used to group cross-domain contrasts (e.g., `"node"`, `"bias"`). |
| `sense` | `str` | ASCII `snake_case` sense identifier unique per `(domain, concept)` and globally unique per `(domain, sense)`. |
| `sense_label` | `dict[str, str]` | Short localized labels (`en-IN`, `hi-IN`, `mr-IN`), each `<= 80` chars, used for `clarify` choices. |
| `aliases` | `dict[str, list[str]]` | Non-empty lists for all four keys: `en-IN`, `hi-IN`, `mr-IN`, `romanized`. Devanagari required in `hi-IN`/`mr-IN`; Latin letters required in `en-IN`/`romanized`. |
| `symbols` | `list[str]` | Technical symbols/formulas preserving exact case and Unicode (`∇f`, `I`, `O(log n)`). May be `[]`. |
| `definition` | `dict[str, str]` | Plain-text definitions (`en-IN`, `hi-IN`, `mr-IN`), each `<= 320` chars, no markdown/HTML/raw LaTeX. |
| `example` | `dict[str, str]` | Concrete short plain-text examples (`en-IN`, `hi-IN`, `mr-IN`), each `<= 240` chars; `len(definition[lang]) + 1 + len(example[lang]) <= 480`. |
| `exclusions` | `list[str]` | Negative-evidence terms/phrases from competing senses or domains; required non-empty for reviewed cards. |
| `units` | `list[str]` | Case-preserved physical/signal units (e.g., `["A", "mA", "µA"]`, `["W", "kW"]`, `["Hz", "kHz"]`); `[]` when dimensionless. |
| `source_id` | `str \| null` | ASCII slug (`^[a-z0-9][a-z0-9_-]{2,63}$`). Required non-null for `reviewed` / `eligible=True`. |
| `source_label` | `str \| null` | Short UI-safe attribution label (`<= 80` chars). Required non-null for `reviewed` / `eligible=True`. |
| `citation` | `str \| null` | Canonical citation (`<= 240` chars, no placeholder text). Required non-null for `reviewed` / `eligible=True`. |
| `source_url` | `str \| null` | Verified `https://...` URL (ASCII, valid non-placeholder domain) or `null`. Non-HTTPS schemes are rejected. |
| `revision` | `int` | Positive integer `>= 1`. |
| `review_status` | `str` | One of `"reviewed"`, `"unreviewed"`, `"draft"`, `"rejected"`. |
| `eligible` | `bool` | Eligibility flag. **Invariant**: `eligible=True` is permitted only when `review_status == "reviewed"`. |

### Multi-Domain Contrasts in the Corpus

| Shared Concept | Disambiguated Senses (`card_id`) |
|---|---|
| `node` | `circuits.junction.v1` (electrical KCL junction) vs `graph.vertex.v1` (graph vertex) |
| `sample` | `signals.discrete_sample.v1` (sampled amplitude `x[n]`) vs `probability.statistical_sample.v1` (population subset) |
| `power` | `circuits.electric_power.v1` (watts `P = IV`) vs `algebra.exponent.v1` (`a^n`) vs `signals.signal_power.v1` (mean-square power) |
| `bias` | `circuits.dc_bias.v1` (diode/DC operating point) vs `probability.estimator_bias.v1` (`E[θ̂] - θ`) vs `ml.model_bias.v1` (intercept `b` / prediction skew) |
| `weight` | `graph.edge_weight.v1` (`w(u,v)` traversal cost) vs `ml.model_weight.v1` (learnable parameter `w_i`) |
| `gradient` | `calculus.vector_gradient.v1` (`∇f` steepest ascent) vs `ml.loss_gradient.v1` (`∇L(θ)` optimization update) |

---

## 4. Reviewed vs. Unreviewed Card Rules

1. **Eligible retrieval pool**: Only cards with `review_status == "reviewed"` and `eligible is True` may enter lexical or dense retrieval indexes (`load_cards()` enforces this by default).
2. **Unreviewed draft protection**: Cards with `review_status` in `("unreviewed", "draft", "rejected")` MUST have `eligible: false`. The validator rejects any unreviewed or draft card marked `eligible: true`.
3. **Taxonomy integrity**: If a meaning is not supported by the eight canonical domains and an authorized source, it is omitted rather than forced into an unrelated domain. For example, **physical weight** (mechanics, Newtons `W = mg`) is intentionally omitted because mechanics is not one of the eight canonical domains.

---

## 5. Source and Citation Policy

- Every reviewed card cites an authoritative open educational resource or courseware module (OpenStax *University Physics Volume 2*, *Calculus Volumes 1 & 3*, *College Algebra 2e*, *Introductory Statistics*; MIT OpenCourseWare `6.006`, `6.046J`, `RES.6-007`, `6.003`, `18.06`, `6.041SC`, `18.650`; Google *Machine Learning Crash Course*).
- Every `source_url` is either a verified `https://` URL or `null`. Page numbers, URLs, and citations are never fabricated.
- Validation checks `source_url` syntax offline via `urllib.parse.urlsplit` and never initiates HTTP/DNS requests.

---

## 6. Retrieval API and Contract v1 (M1 ↔ M3)

M1 invokes the synchronous retrieval API from a bounded background worker outside the asyncio event loop:

```python
from stem_rag import retrieve, warmup
```

### Request Schema (`dict`)

- `v`: `1`
- `query`: `str` (`1`–`1024` characters)
- `language`: `"en-IN"` | `"hi-IN"` | `"mr-IN"`
- `domain_hint`: `str | None` (soft context hint; canonicalized via `normalize_domain`)
- `explicit_domain`: `str | None` (hard override when explicitly requested by learner; overrides `domain_hint`)
- `recent_concepts`: `list[str]` (up to 4 concept/sense IDs from active thread state)
- `limit`: `1` | `2`

### Response Schema (`dict`)

Always includes `v=1`, `method` (`"lexical"` | `"hybrid"` | `"none"`), and `corpus_version`:

- **`status == "resolved"`**: `domain` (canonical string), `sense` (string), `hits` (`1`–`2` dicts with `card_id`, `domain`, `sense`, plain `text <= 480` chars, `source_id`, `source_label`, `source_url`), `choices: []`.
- **`status == "clarify"`**: `domain: null`, `sense: null`, `hits: []`, `choices`: `2`–`3` localized `{domain, sense, label}` options (e.g., `"What is a node?"` in a fresh session).
- **`status == "miss"` or `"unavailable"`**: `domain: null`, `sense: null`, `hits: []`, `choices: []`.

Caller (M1) owns session, thread, turn, and revision correlation and drops results from cancelled or superseded turns.

---

## 7. Lexical and Optional Dense Modes

### Lexical Mode (Default Baseline)

- Zero third-party runtime dependencies; works in a clean checkout with Python stdlib only.
- Uses Unicode NFKC normalization while preserving technical symbol and unit case (`mA` vs `MA`, `Ω`, `∇f`).
- Scores across senses using exact phrases, multilingual aliases (`en-IN`, `hi-IN`, `mr-IN`, `romanized`), symbols/units, and negative-evidence `exclusions` before applying `domain_hint`. `explicit_domain` overrides `domain_hint`.

### Optional Hybrid / Dense Mode (`intfloat/multilingual-e5-small`)

- **Model**: `intfloat/multilingual-e5-small` (MIT License, 384-dimensional embeddings).
- **Formatting convention**: Prefix queries with `"query: "` and indexed passages with `"passage: "`.
- **Pooling & similarity**: Masked mean pooling over token embeddings, L2 normalization, and NumPy dot product over precomputed public passage vectors.
- **Fusion**: Reciprocal-rank fusion (or documented equivalent) combining lexical and dense candidates; skip dense inference on exact deterministic matches.
- **Graceful degradation**: If `AAROH_RAG_MODE=hybrid` is set when local E5 weights, prebuilt vectors, or optional packages are absent, M3 degrades automatically to lexical retrieval and reports `method="lexical"`.

---

## 8. Environment Variables Read by M3

| Variable | Owner | Values | M3 Behavior |
|---|---|---|---|
| `AAROH_RAG_MODE` | Read by M3 (documented/gated by M1) | `off` \| `lexical` \| `hybrid` (default `off`) | Selects lexical-only or optional hybrid retrieval; falls back to `lexical` if hybrid assets are missing. |
| `AAROH_E5_DIR` | Read by M3 | Filesystem path to local pinned snapshot/index | Points to pre-downloaded offline `multilingual-e5-small` weights/ONNX & derived vectors stored outside Git. |

*(M1 independently owns `AAROH_CONTEXT_V1=0|1` to enable context memory and retrieval.)*

---

## 9. No Automatic Download and Offline Startup

- `stem_rag` never downloads Hugging Face models, tokenizers, or ONNX files at import time or request time.
- Dense model loading must enforce offline flags (`local_files_only=True`, `trust_remote_code=False`) against a pinned local snapshot under `AAROH_E5_DIR`.
- Precomputed passage embeddings and derived vector caches are keyed by `(model_revision, preprocessing_hash, corpus_version)` and stored **outside Git** (never commit `.npy`, `.npz`, `.onnx`, `.pt`, or `.safetensors` files).

---

## 10. How M1 Can Warm a Local Model Without Delaying App Startup

1. Keep FastAPI / WebSocket server startup non-blocking: do **not** call `stem_rag.warmup()` synchronously at module import or before `uvicorn` binds the listening port.
2. When `AAROH_CONTEXT_V1=1` and `AAROH_RAG_MODE=hybrid`, M1 schedules a single background call to `stem_rag.warmup()` inside a bounded worker thread/executor after server startup.
3. While `warmup()` is in progress (or if `AAROH_E5_DIR` is unavailable), retrieval requests continue serving fast deterministic `lexical` results with `method="lexical"`.
4. `warmup()` returns `{"method": ..., "corpus_version": ...}` synchronously to the worker thread, initializes only public passage vectors once in memory, and never caches private user queries globally.
5. On turn cancellation or speech barge-in, M1 discards late worker outputs whose turn/revision no longer matches the active session state.

---

## 11. Validation and Test Commands

Run from the repository root (`feature/stem-rag`):

```powershell
# Offline corpus & schema validation (text summary or JSON)
python -m stem_rag.validate
python -m stem_rag.validate --json

# Card, schema, and validation unit tests
python -m unittest tests.stem_rag.test_cards -v

# Package-wide stem_rag test discovery (includes retrieval tests once integrated)
python -m unittest discover -s tests/stem_rag -v

# Whitespace and diff hygiene
git diff --check
```

With the reference Python 3.11 virtual environment, substitute its `python.exe` path for `python`.

---

## 12. IndicConformer Feasibility Notes (Supplementary ASR Research)

- **Candidate model**: `ai4bharat/indic-conformer-600m-multilingual` (MIT License; covers 22 scheduled Indian languages including Hindi `hi` and Marathi `mr`).
- **Access and gating caveats**: The Hugging Face repository requires an authenticated Hugging Face account and explicit agreement to the repository's terms/information-sharing conditions before weights can be downloaded. Offline classroom use requires pre-staging vetted weights locally with no runtime download.
- **Runtime and hardware caveats**: Running a 600M-parameter conformer locally requires substantial RAM/VRAM and ONNX/PyTorch runtime dependencies not present in root `requirements.txt`, and would compete with Silero VAD, TTS synthesis, and optional E5 embeddings on the target 6 GB VRAM laptop. Latency, chunking delay, and mixed English-Hindi/Marathi technical term recall remain **unmeasured** in this repository.
- **Project STT policy**: **Sarvam (`saaras:v4` realtime) remains the primary STT provider.** Do not replace Sarvam or add ASR runtime dependencies to `requirements.txt` or `stt.py`. Any IndicConformer testing stays strictly offline and outside the live voice pipeline unless explicitly benchmarked and approved.

---

## 13. Current Corpus Status, Unreviewed Gaps, and Limitations

- **Reviewed eligible corpus (`stem-v1-c9c2675b1d12`)**: 37 reviewed cards across all 8 canonical domains (`circuits=6`, `graph=4`, `calculus=4`, `signals=5`, `complexity=4`, `algebra=4`, `probability=5`, `ml=5`), with 148 English, 149 Hindi, 150 Marathi, and 162 Romanized aliases.
- **Remaining unreviewed drafts (excluded from retrieval, `eligible=false`)**:
  - `circuits.mutual_inductance.v1` (`review_status: "unreviewed"`, missing verified citation and Hindi/Marathi pedagogical review).
  - `signals.laplace_transform.v1` (`review_status: "draft"`, missing verified citation and Hindi/Marathi pedagogical review).
- **Intentionally omitted meanings**:
  - Physical weight (Newtons, `W = mg`) is omitted because classical mechanics is outside the eight canonical domains.
- **Dense retrieval measurement status**: Dense/hybrid retrieval accuracy, memory footprint, and warm/cold p50/p95 latencies are **unmeasured** when `multilingual-e5-small` weights are absent; do not report unmeasured dense numbers.
- **Package integration ownership**: Corpus, schema, validator, card tests, and this document are maintained separately from Codex's retrieval engine modules (`__init__.py`, `lexical.py`, `rank.py`, `dense.py`, `build_index.py`, `test_retrieval.py`).
