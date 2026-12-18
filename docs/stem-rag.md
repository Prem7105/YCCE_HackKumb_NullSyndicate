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

# Package-wide stem_rag test discovery (includes card, retrieval, and embedding tests)
python -m unittest discover -s tests/stem_rag -v

# Existing 74-case synthetic benchmark (requires AAROH_RAG_MODE=lexical)
$env:AAROH_RAG_MODE = "lexical"
python -m tests.stem_rag.test_retrieval --benchmark
Remove-Item Env:AAROH_RAG_MODE

# Reproducible 150-case evaluation + comparative benchmark + Phase 4 & 5 checks
python -m tests.stem_rag.eval_150 --mode all --repeats 20

# Optional: validate an external kit fixture without committing it
python -m tests.stem_rag.eval_150 --mode lexical --fixture path/to/retrieval.json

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

---

## 14. Reproducible 150-Case Evaluation & Provenance (Phase 1)

- **Runner**: `tests/stem_rag/eval_150.py` (`python -m tests.stem_rag.eval_150 --mode all --repeats 20`).
- **Dataset**: `tests/stem_rag/eval_150_cases.json` (`corpus_version: stem-v1-c9c2675b1d12`):
  - `cases` (`Q001`–`Q150`): frozen 150-case synthetic developer-authored suite covering all 8 canonical domains plus cross-domain ambiguity, homonyms, invalid controls, unreviewed drafts, `mode=off`, and invalid-mode handling.
  - `unseen_probes` (`U01`–`U24`): separate stress probe set containing unseen paraphrases, misspellings, code-mixed questions, and out-of-domain distractors (reported separately so `Q001`–`Q150` stays frozen).
  - `disambiguation_cases` (`D01`–`D26`): Phase 4 contextual disambiguation probes across all seven contrast pairs.
- **Provenance boundary**: Synthetic developer-authored only. Never commit `suite.tsv`, independent judge datasets, private recordings, held-out transcripts, evaluator annotations, or answer keys into Git.
- **Comparison with published 74-case benchmark**: `tests/stem_rag/test_retrieval.py --benchmark` runs `CONTRASTS` (15×4 = 60) + `AMBIGUOUS` (6) + `MISSES` (8) = 74 cases; with `AAROH_RAG_MODE=lexical`, it reports `74/74` (`wrong_resolved=0`, `sourced=60/60`, `cold_warmup_ms=25.593`, `warm_p50_ms=0.3796`, `warm_p95_ms=0.4904`).

---

## 15. `intfloat/multilingual-e5-small` Verification (Phase 2)

| Property | Verified Value |
|---|---|
| Repository | `intfloat/multilingual-e5-small` |
| License | MIT |
| Pinned revision (`dense.REVISION`) | `614241f622f53c4eeff9890bdc4f31cfecc418b3` |
| `onnx/model.onnx` | ~470 MB (`470,268,510` bytes FP32), LFS SHA-256 `ca456c06b3a9505ddfd9131408916dd79290368331e7d76bb621f1cba6bc8665` |
| `onnx/tokenizer.json` | ~17.1 MB (`17,082,730` bytes), LFS SHA-256 `0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39` |
| Embedding width / max length | `384` dims (`float32`), `max_seq_length = 512` |
| Pooling & normalization | Attention-masked mean pooling (`pooling_mode_mean_tokens`) + L2 normalization |
| Prefixes | `"query: "` for queries, `"passage: "` for corpus passages (including non-English) |
| Inference backend | Optional ONNX Runtime (`CPUExecutionProvider`, `intra_op_num_threads=1`) + `tokenizers` + `numpy` (`stem_rag/requirements-optional.txt`) |
| Git & startup policy | Models/indexes stay outside Git (`build_index.py` refuses any directory inside a `.git` tree); no automatic download on import or startup |

*Verification caveat*: Checksums, license, pooling mode, prefixes, and sizes were cross-checked against public Hugging Face / upstream metadata; direct model download and real ONNX inference were not executed in this session because optional packages (`onnxruntime`, `tokenizers`) and local weights were absent and hotspot DNS intermittently failed for `huggingface.co` and `pypi.org`.

To run real E5 checks on a host with staged local weights outside Git:

```powershell
# Install optional deps into a separate environment (not root requirements.txt)
pip install -r stem_rag/requirements-optional.txt
$env:AAROH_E5_DIR = "C:\path\outside\git\multilingual-e5-small"
python -m stem_rag.build_index
python -m unittest tests.stem_rag.test_embeddings -v
python -m tests.stem_rag.eval_150 --mode all --repeats 20
```

---

## 16. Comparative Benchmark Results (Phase 3)

Measured on Windows (Intel Core i9-9980HK, 8C/16T, 64 GB RAM, no CUDA/NVIDIA GPU), Python 3.11.9 venv (`numpy` present; `onnxruntime`, `tokenizers`, `psutil` absent), corpus `stem-v1-c9c2675b1d12`. Latency loops run outside `tracemalloc`.

| Mode | Dataset | Exact Match | Top-1 | Recall@2 | Wrong Res. | FCR | Clarify | Unknown Rej. | Source OK | Cold (import / warmup / 1st) | Warm p50 / p95 / p99 / max (ms) | CPU avg / Tracemalloc peak |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|
| Lexical | `eval_150` (150) | 150/150 (100.00%) | 123/123 | 123/123 | 0 | 0/27 | 15/15 | 10/10 | 123/123 | 44.439 / 27.172 / 1.222 ms | 0.4436 / 0.6426 / 0.8138 / 1.0343 | 0.4487 ms / 739.56 KB |
| Lexical | `unseen_probes` (24) | 8/24 (33.33%) | 6/22 | 6/22 | 0 | 0/2 | 0/0 | 2/2 | 6/6 | (warm cache) | 0.4600 / 0.5902 / 0.7123 / 0.7172 | 0.3906 ms / 21.83 KB |
| Dense (real E5) | `eval_150` / `unseen` | UNAVAILABLE | — | — | — | — | — | — | — | — | — | Missing `onnxruntime`, `tokenizers`, weights |
| Hybrid (real E5) | `eval_150` / `unseen` | UNAVAILABLE | — | — | — | — | — | — | — | — | — | Missing `onnxruntime`, `tokenizers`, weights |
| Hybrid (missing assets) | `eval_150` (150) | 150/150 (100.00%) | 123/123 | 123/123 | 0 | 0/27 | 15/15 | 10/10 | 123/123 | 45.714 / 27.103 / 1.231 ms | 0.4387 / 0.6162 / 0.8246 / 1.2234 | 0.4381 ms / 100.73 KB |

- **Per-language (`eval_150`, lexical & hybrid-missing)**: `en-IN=38/38`, `hi-IN=29/29`, `mr-IN=30/30`, `rom=26/26`, `mix=27/27`.
- **Per-domain (`eval_150`, lexical & hybrid-missing)**: `circuits=20/20`, `graph=18/18`, `calculus=15/15`, `signals=17/17`, `complexity=15/15`, `algebra=15/15`, `probability=16/16`, `ml=16/16`, `cross_domain=18/18`.
- **Unseen probe breakdown (`lexical`)**: `code_mixed=4/4`, `unknown=2/2`, `paraphrase=2/12` (10 missed/clarify: `U01`–`U05`, `U07`–`U10`, `U12`), `misspelling=0/6` (`U13`–`U18`). Zero wrong confident resolutions (`miss_precision=2/17`).
- **RSS & GPU memory**: Process RSS unavailable (`psutil` not installed in venv); GPU memory `N/A (no CUDA/nvidia-smi; dense.py uses ONNX Runtime CPUExecutionProvider)`.

---

## 17. Contextual Disambiguation & Reliability (Phases 4 & 5)

### Phase 4 — All Seven Disambiguation Pairs (`disambiguation_lexical`: 26/26)

| Pair | Status in `stem-v1` | Result | Notes |
|---|---|---|---|
| Electrical node vs graph node | In corpus (`circuits.junction.v1`, `graph.vertex.v1`) | 4/4 | Ambiguous clarifies; comparison clarifies; `explicit_domain` overrides conflicting hint/recent; prior context orders choices only. |
| Electrical power vs mathematical power | In corpus (`circuits.electric_power.v1`, `algebra.exponent.v1`, `signals.signal_power.v1`) | 4/4 | Fixed `"mathematical power"` / `"math power"` as phrase clues and `versus` tie promotion in `lexical.py`. |
| Electronic bias vs ML bias | In corpus (`circuits.dc_bias.v1`, `ml.model_bias.v1`, `probability.estimator_bias.v1`) | 6/6 | Added `"electronic"` to `circuits` context terms and `versus` tie promotion so `"electronic bias vs machine learning bias"` clarifies cleanly. |
| Calculus gradient vs ML gradient | In corpus (`calculus.vector_gradient.v1`, `ml.loss_gradient.v1`) | 4/4 | `"mathematical gradient"` stays `clarify` (no leak into `algebra`). |
| Electrical current vs ordinary language | `circuits.electric_current.v1` + homonym guards | 4/4 | Expanded `_UNSUPPORTED["current"]` to reject everyday phrases (`current president`, `current weather`, `current year`, `current status`, `current version`, `current price`, `current month`, `current situation`, `current trend`, `current temperature`). |
| Signal frequency vs statistical frequency | **Out of taxonomy** (no dedicated card for either sense) | 2/2 `miss` | Abstains cleanly with zero false confident resolutions. |
| Mathematical function vs programming function | **Out of taxonomy** (no dedicated card for either sense) | 2/2 `miss` | Abstains cleanly with zero false confident resolutions. |

### Phase 5 — Reliability Checks (`eval_150 --mode reliability`: 8/8 PASS)

- `default_off_and_invalid_mode`: **PASS**
- `corrupt_assets_fallback`: **PASS** (corrupt `model.onnx` / `tokenizer.json` / `.npz` degrades to identical lexical output)
- `invalid_index_version`: **PASS** (stale key, reversed IDs, wrong shape/dtype, non-unit norm, and pickled object arrays rejected)
- `concurrent_offline_isolation`: **PASS** (8 threads × 160 calls, sockets blocked, return-value mutation isolated)
- `timeout_and_cancellation`: **PASS** (`asyncio.wait_for` timeout and `CancelledError` leave subsequent calls clean)
- `cross_session_isolation`: **PASS** (interleaved sessions with distinct `explicit_domain`/`recent_concepts`/`language`)
- `unreviewed_excluded`: **PASS** (`circuits.mutual_inductance.v1` and `signals.laplace_transform.v1` never returned)
- `source_url_sanitization`: **PASS** (`http://`, non-allowlisted hosts, non-443 ports stripped to `null`)

---

## 18. Recommended Demo Configuration & Remaining Limitations

- **Default production configuration**: Keep `AAROH_RAG_MODE=off` by default (preserves Contract v1 fail-closed startup).
- **Recommended demo configuration**: Use **`AAROH_RAG_MODE=lexical`** (zero extra dependencies, `< 0.7 ms` warm p95, `150/150` frozen synthetic accuracy, `26/26` Phase 4 disambiguation, `0` false confident resolutions, offline-safe).
- **Do NOT enable `AAROH_RAG_MODE=hybrid` for production/demo yet**: Real `intfloat/multilingual-e5-small` accuracy, RRF thresholds (`0.80` cosine / `0.03` margin), cold ONNX load time, RAM footprint, and warm CPU p50/p95/p99 latency remain unmeasured until weights and optional dependencies are staged on a machine with reliable access.
- **Remaining limitations**:
  - Lexical retrieval misses unseen paraphrases (`2/12`) and misspellings (`0/6`) on `unseen_probes`, abstaining safely rather than guessing.
  - No dedicated reviewed cards exist for signal/statistical frequency or math/programming function (`miss`).
  - `eval_150` is synthetic developer-authored; independent judge evaluation remains separate and outside Git.
  - Real `intfloat/multilingual-e5-small` inference, cosine calibration, and RSS memory (`psutil`) remain unmeasured in this environment.

---

## 19. Retrieval Quality Branch (`fix/retrieval-quality`)

Branched from frozen `feature/stem-rag` (`5e1a979532a7f11e22fbc38d2c8f7aba30978fe4`). `feature/stem-rag` remains untouched.

### Phase 1 — Baseline Error Analysis (16 / 24 Failed Unseen Probes)

- **Spelling variations (`U13`–`U18`, 6/6 failed)**: 1-character deletions/transpositions and British `-is-` spelling (`dijksta`, `nyqist samplng`, `fourire`, `amortisd`, `bayesin`, `polynmial`).
- **Missing BM25 / definition-overlap fallback (`U01`, `U04`, `U05`, `U07`, `U08`, `U12`)**: strong multi-term field overlap in reviewed card definitions/examples, but `strength=0` with no alias hit.
- **Same-domain ranking tie (`U02`)**: `voltage equals current times resistance` tied `circuits.ohms_law.v1` with `circuits.electric_current.v1` (embedded noun `"current"`).
- **Hard semantic paraphrases (`U03`, `U09`, `U10`)**: phrasing diverges from card vocabulary (`how fast a function changes`, Marathi `मूल्य कसे बदलत जाते हे सांगा`, Hindi `धीमी सैंपलिंग से गलत आवृत्ति क्यों बनती है?`).

### Phase 2 — Generalized Lightweight Improvements (Zero Hardcoding)

- **Spelling normalization & stemming** (`stem_rag/lexical.py`): British/American `-ise`/`-ize`/`-ised`/`-ized`/`-isd`/`-izd`/`-isation`/`-ization` folding on longer Latin tokens (`len >= 6`); deterministic suffix stripping for BM25 indexing; Devanagari locative ending stripping + character 3-gram boost.
- **Bounded OSA distance-1 typo recovery** (`stem_rag/lexical.py`): Optimal String Alignment (Damerau-Levenshtein) distance-1 matching strictly on distinctive Latin alias/concept tokens (`len >= 6`, excluding shared/ambiguous/unsupported/unit words), requiring corroborating evidence (`context`, `overlap >= 1`, `bm25_hits >= 1`, or `>= 2` fuzzy hits) so isolated unknown contexts like `"financial derivativ"` continue to abstain.
- **Field-weighted BM25 fallback & same-domain tie-breaking** (`stem_rag/lexical.py`, `stem_rag/rank.py`): Cached BM25 (`k1=1.2, b=0.75`) over `sense_label` (2×), `aliases` (2×), `definition` (1×), and `example` (1×). Fallback requires `bm25 >= 8.5`, `bm25_hits >= 3`, and margin `>= 2.5` over runner-up (or zero runner-up). Within a single domain on non-comparison queries, strong BM25/overlap advantage breaks noun-match ties without affecting `versus` comparisons or cross-domain `clarify`.

### Phase 3 — Real E5 Availability & Phase 4 — Corpus Review

- **Real E5 (`intfloat/multilingual-e5-small`)**: **Unavailable** in this environment (`onnxruntime`, `tokenizers`, and local ONNX weights are absent; `requirements.txt` unchanged; no downloads at startup).
- **Corpus coverage**: All 37 reviewed cards remain unchanged (`stem-v1-c9c2675b1d12`). `circuits.mutual_inductance.v1` (`unreviewed`) and `signals.laplace_transform.v1` (`draft`) remain ineligible because both still lack verified citations, exclusions, and Hindi/Marathi pedagogical review.

### Phase 5 — Before vs. After Validation

| Suite | Baseline (`5e1a979`) | Improved (`fix/retrieval-quality`) | Warm p95 (ms) |
|---|---:|---:|---:|
| `eval_150` (authored) | 150/150 (100.0%), FCR 0/27 | **150/150 (100.0%)**, FCR 0/27 | 0.6513 → **0.8747** |
| `hybrid_missing_eval_150` | 150/150 (100.0%), FCR 0/27 | **150/150 (100.0%)**, FCR 0/27 | 0.6003 → **0.8692** |
| `disambiguation_lexical` | 26/26 (100.0%), FCR 0/18 | **26/26 (100.0%)**, FCR 0/18 | 0.4628 → **0.7829** |
| `test_retrieval --benchmark` (74) | 74/74, wrong 0 | **74/74**, wrong 0 | 0.5916 → **0.6887** |
| `unseen_probes` (24, post-fix regression) | 8/24 (33.33%), wrong 0 | **20/24 (83.33%)**, wrong 1 (`U03`), FCR 0/2 | 0.6241 → **1.2178** |
| `reliability` | 8/8 PASS | **8/8 PASS** | — |
| `tests/stem_rag` | 54 ran (53 ok, 1 skip) | **55 ran (54 ok, 1 skip)** | — |

- **Remaining unseen failures (4/24)**: `U03` (false positive `circuits.junction.v1` because `"point"` is an existing junction alias), `U09` (`miss`), `U10` (`miss`), `U17` (`bayesin` vs `bayesian` — distance-1 stem gap when `bayesian` is not in the card's `en-IN` alias token set).
- **Note on `DenseTests.setUp`**: Updated the synthetic-encoder trigger query to `"exploring a graph outward in concentric rings"` because lexical BM25 now resolves `"FIFO queue explores a graph level by level"` directly.
- **Recommended configuration**: Keep `AAROH_RAG_MODE=off` by default; use `AAROH_RAG_MODE=lexical` for demos. Do not enable `hybrid` until real local E5 inference is benchmarked.
- **Integration handoff for Prem**: Contract v1 (`from stem_rag import retrieve, warmup`) is unchanged; `feature/stem-rag` stays frozen at `5e1a979` while `fix/retrieval-quality` undergoes Member 5 evaluation on a fresh unseen dataset.

### Ranking Follow-Up (On Top of Checkpoint `929a13f`)

Checkpoint `929a13f` is preserved untouched. Follow-up commits address the `U03` cross-domain collision and `U17` high-specificity BM25 gap:

- **Root cause of `U03`**: `"How fast a function changes at a point"` falsely matched `circuits.junction.v1` because first-letter fuzzy substitution matched `"function"` → `"junction"` and generic `"point"` corroborated `overlap=1`.
- **General fix**:
  - Added `_GENERIC_TERMS` (`point`, `value`, `change`, `rate`, `field`, `current`, `power`, `function`, etc.) excluded from `Entry.keywords` corroboration and `q_fuzzy_candidates`.
  - Required `domain in domains` for equal-length first-character substitutions (`qt[0] != ct[0]`) to block unrelated real-word collisions across domains.
  - Added Tier-2 high-specificity 2-term BM25 fallback (`bm25 >= 9.0`, `bm25_hits >= 2`, margin `>= 4.5`) so rare 2-term queries (`"bayesin posterior theorem"` → `probability.bayes_theorem.v1`) resolve cleanly while weak/tied queries abstain.
- **Results**: `eval_150=150/150` (p95 `0.8502 ms`), `hybrid_missing=150/150` (p95 `0.8841 ms`), `disambiguation=26/26` (p95 `0.7935 ms`), `bench_74=74/74` (p95 `0.6630 ms`), **`unseen_probes=21/24` (87.50%, `wrong_res=0`, `FCR=0/2`, p95 `1.0978 ms`)**, `reliability=8/8 PASS`, `tests/stem_rag=56 ran (55 ok, 1 skipped)`, `tests/speech=70/70 OK`.
- **Remaining misses (3/24, zero wrong answers)**: `U03` (semantic paraphrase → clean `miss`, deferred to dense E5), `U09` (Marathi paraphrase reserved for dense E5 fallback test), `U10` (closely tied Hindi paraphrase between `nyquist_sampling` and `aliasing` → clean `miss`).

---

## 20. Cross-Domain Safety Branch (`fix/domain-safety`)

Branched from frozen checkpoint `fix/retrieval-quality` (`b7dd437685a997d25e459ba5664f4741690b400d`). `feature/stem-rag` remains frozen at `5e1a979532a7f11e22fbc38d2c8f7aba30978fe4`.

### Phase 1 — Root Causes & Generalized Fixes

- **Non-electrical resistance / current / limit leaks**: Bare single-word aliases (`resistance`, `प्रतिरोध`, `रोध`, `pratirodh`, `rodh`, `current`, `धारा`, `प्रवाह`, `करंट`, `limit`, `सीमा`) matched multi-word non-electrical queries (`"Air resistance in physics"`, `"How does air resistance affect a falling ball?"`, `"corrosion resistance of stainless steel"`, `"vascular resistance in cardiology"`, `"current prime minister"`, `"blood sugar level and limit"`).
  - Added `_POLYSEMOUS_SINGLES` (keyed by `card["concept"]`) requiring independent domain/unit evidence (excluding self-clues such as `"current"` inside `circuits`) or `explicit_domain` when matched inside a multi-word query. Bare 1-word alias lookups remain supported.
  - Expanded multilingual `_UNSUPPORTED` guards across `node`, `weight`, `power`, `bias`, `current`, `ohms_law`, and `limit` (English, Hindi, Marathi, Romanized).
- **Generic-term BM25 & fuzzy self-corroboration leaks**:
  - Excluded `_GENERIC_TERMS` / `_GENERIC_STEMS` from `_content_stems()` so generic nouns + domain names (e.g. `"What is a continuous function in calculus?"`) cannot trigger Tier-2 BM25 against `calculus.vector_gradient.v1`.
  - Prevented plain plural/inflection suffix differences (`charges` → `charge`) from firing as fuzzy typos and blocked single-token fuzzy self-corroboration (`other_bm25` / `other_kw`), fixing `"Explain electrical force between two charges"` and `"What is Coulomb force between charges?"`.

### Phase 2 — Context Precedence (Member 1 Coordination Note)

Contract v1 is preserved unchanged:

1. **Explicit user domain (`explicit_domain`)**: Hard override; supersedes `domain_hint` and `recent_concepts`. (`"What is power?"` with `explicit_domain="circuits"` → `resolved: circuits.electric_power.v1`).
2. **Confirmed active lesson**: If Member 1 confirms the user is actively inside a lesson/thread (not merely a soft guess), M1 may pass that canonical domain as `explicit_domain` *only* when the query contains no conflicting subject evidence.
3. **Soft domain hint (`domain_hint`)**: Orders `clarify` choices with the hinted domain first without suppressing ambiguity (`"What is power?"` with `domain_hint="circuits"` → `clarify`, `circuits` choice first — required by `test_localized_choices_and_soft_hint` and `Q136`). A soft hint never forces an unsupported query (e.g. `"Air resistance in physics"`) into `circuits`.
4. **Conflicting new subject evidence**: New domain cues in the query (`"What is a node in a graph?"` with `domain_hint="circuits"`, `recent_concepts=["junction"]`) override the soft hint and prior concept (`resolved: graph.vertex.v1`).
5. **Genuine unresolved ambiguity**: Returns `clarify` with 2–3 localized choices; unsupported out-of-taxonomy queries return `miss`.

### Phase 4 — Before / After Verification

| Suite | Baseline (`b7dd437`) | `fix/domain-safety` | Warm p95 (ms) |
|---|---:|---:|---:|
| `"Air resistance in physics"` | `circuits.ohms_law.v1` (wrong) | **`miss`** | — |
| `"How does air resistance affect a falling ball?"` | `circuits.ohms_law.v1` (wrong) | **`miss`** | — |
| `"What is power?"` (`domain_hint="circuits"`) | `clarify` (`circuits` first) | **`clarify` (`circuits` first, Contract v1)** | — |
| `"What is power?"` (`explicit_domain="circuits"`) | `circuits.electric_power.v1` | **`circuits.electric_power.v1`** | — |
| 91-probe cross-domain safety audit (10 pairs, en/hi/mr/rom) | 50/89 shared probes (`39` wrong/clarify leaks) | **91/91 (100.0%)** | — |
| `eval_150` (authored) | 150/150, FCR `0/27` | **150/150, FCR `0/27`** | `1.3348` |
| `hybrid_missing_eval_150` | 150/150, FCR `0/27` | **150/150, FCR `0/27`** | `1.3566` |
| `disambiguation_lexical` | 26/26, FCR `0/18` | **26/26, FCR `0/18`** | `1.0538` |
| `bench_74` | 74/74, wrong `0` | **74/74, wrong `0`** | `1.0572` |
| `unseen_probes` (24) | 21/24, wrong `0`, FCR `0/2` | **21/24, wrong `0`, FCR `0/2`** | `1.8464` |
| `reliability` | 8/8 PASS | **8/8 PASS** | — |
| `tests/stem_rag` | 56 ran (55 ok, 1 skip) | **57 ran (56 ok, 1 skip)** | — |
| `tests/speech` | 70/70 OK | **70/70 OK** | — |

- **Remaining limitations**: `U03`, `U09`, `U10` remain clean lexical `miss`es; real `intfloat/multilingual-e5-small` inference remains unmeasured (`onnxruntime`, `tokenizers`, weights absent); `AAROH_RAG_MODE=lexical` remains the recommended demo mode with `off` as default and `hybrid` disabled until measured.
