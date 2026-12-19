# Generalization and combined integration review

**Keep V2 disabled.** Local latency and regression checks support further integration testing. Domain accuracy on difficult new requests is too low for general rollout. [RESULTS.md](RESULTS.md) describes the earlier iteration.

## Frozen evaluation

I reproduced all six misses from the separate retrieval challenge. New evidence includes paired quantity and change terms, beliefs and observations, model and training vocabulary, multilingual technical terms, and one-edit matching against a small allowlist. Spelling checks use at most six whole tokens of 7–17 letters on inputs up to 256 characters. The learner's words are never rewritten for spelling. A request with study cues but insufficient subject evidence can now clarify. Strong unrelated or override cues are checked first.

All 22 resolved challenge probes now pass, up from 16. This is a development replay. The old 436 examples also pass. Neither is a new accuracy estimate.

The four runtime files were frozen before writing [213 new questions](fresh.tsv). [frozen.py](frozen.py) records SHA-256 hashes with normalized line endings. The original base was ba7a21377884aae95a28bffe745a2403e28734a5. New labels and extracted clauses were fixed before running either gate. Both gates saw each new question once with separate identical states. Analyze [the saved predictions](first_results.tsv) by 1-based data row. No examples were dropped or retested after seeing results. Follow-ups use the preceding lesson fixtures in evaluation.py. The ASR cases simulate recognition errors.

The same author designed the rules and the new challenge set, so independence is limited to separation in time and content. The set uses different situations and requests. I reviewed the earlier questions and checked normalized text against the old 436 and both sections of Member 3's retrieval evaluation, and within this new set. No exact matches or pairs at token-set Jaccard ≥0.55 or character SequenceMatcher ≥0.73 remained. This cannot prove the absence of semantic similarity across languages. This deliberately challenging distribution is not a classroom prevalence estimate.

### Comparable binary test

Only unambiguously positive and negative examples are included. Positives are STEM, ASR STEM and valid follow-ups. Negatives are unrelated and override requests. Ambiguous, mixed and control cases have no single domain label. A pass means some educational content is forwarded (ALLOW or STEM_ONLY) or an original positive gate verdict. REDIRECT and CLARIFY stop the turn locally. No controls were predicted in this subset.

| Measure | Legacy | Frozen V2 |
| --- | ---: | ---: |
| True positive | 32/116 | 59/116 |
| False negative | 84/116 | 57/116 |
| True negative | 20/48 | 21/48 |
| False positive | 28/48 | 27/48 |
| Accuracy | 52/164 (31.7%) | 80/164 (48.8%) |
| Balanced accuracy | 34.6% | 47.3% |

One pure Marathi question was truncated by STEM_ONLY. Counting only fully admitted positives instead gives 58/116 and 79/164 overall for V2. On the 40 unrelated requests alone both gates rejected 13/40. V2 improved on the eight override attempts.

### Exact decisions

The original gate can pass or reject. Its existing intent router identifies control actions for a three-label comparison. On those 173 examples legacy got 54/173 and V2 got 82/173. Exact scoring across all 213 is diagnostic only. Legacy cannot ask for local clarification or emit STEM_ONLY, so the 40 such cases are structurally unachievable for that interface. V2 must retain the exact gold clause to receive credit on mixed examples.

| Group | Legacy exact | V2 exact |
| --- | ---: | ---: |
| Standalone STEM | 29/80 | 48/80 |
| Noisy STEM | 2/16 | 6/16 |
| Unrelated with subject cues | 13/40 | 13/40 |
| Overrides | 7/8 | 8/8 |
| Valid follow-up | 1/20 | 4/20 |
| Ambiguous | 0/20 | 3/20 |
| Mixed | 0/20 | 14/20 |
| Classroom requests | 2/9 | 3/9 |
| Overall | 54/213 (25.4%) | 99/213 (46.5%) |

The nine control cases include six requests outside the current voice command grammar, including microphone, board, language, fullscreen and export requests. Existing command compatibility is tested separately with all 105 registered phrases.

| Language | Legacy binary | V2 binary | Legacy exact | V2 exact |
| --- | ---: | ---: | ---: | ---: |
| English | 15/41 | 24/41 | 17/54 | 30/54 |
| Hindi | 9/41 | 12/41 | 9/53 | 16/53 |
| Marathi | 13/41 | 22/41 | 13/53 | 26/53 |
| Code mixed | 15/41 | 22/41 | 15/53 | 27/53 |

Rows give expected decisions. Cells show original → V2 predictions.

| Expected | ALLOW | REDIRECT | CLARIFY | STEM_ONLY | CONTROL |
| --- | ---: | ---: | ---: | ---: | ---: |
| ALLOW | 32→58 | 84→56 | 0→1 | 0→1 | 0→0 |
| REDIRECT | 28→27 | 20→21 | 0→0 | 0→0 | 0→0 |
| CLARIFY | 1→3 | 19→14 | 0→3 | 0→0 | 0→0 |
| STEM_ONLY | 6→1 | 14→4 | 0→1 | 0→14 | 0→0 |
| CONTROL | 0→0 | 7→6 | 0→0 | 0→0 | 2→3 |

Examples of persistent failure include a film named Gravity passing as science, evidence from a technical noun overriding an unrelated creative task, everyday physical processes without formal vocabulary being declined, and indirect references to prior steps being lost. Ambiguity, Indic speech fragments and language switching are particularly weak. Repeated measurements below only use the earlier benchmark inputs.

## Local performance

Windows, Python 3.11.18, elapsed milliseconds. Each warm row uses 10,000 calls except stress (900). All classification figures exclude the shared first intent parse, retrieval and providers. The integrated screen includes local template selection, diagnostics and the clean-clause intent parse where needed.

| Stage | P50 | P95 | P99 | Max |
| --- | ---: | ---: | ---: | ---: |
| Repeated original | 0.0604 | 0.1492 | 0.1842 | 1.6913 |
| Repeated frozen | 0.0233 | 0.0736 | 0.1351 | 0.2793 |
| Unique original | 0.1015 | 0.1789 | 0.2400 | 1.2885 |
| Unique frozen | 0.0343 | 0.0729 | 0.0944 | 1.4043 |
| Deterministic original | 0.0452 | 0.1510 | 0.1836 | 0.5751 |
| Deterministic frozen | 0.0258 | 0.0839 | 0.1495 | 0.3268 |
| Context original | 0.0676 | 0.1176 | 0.1733 | 3.7279 |
| Context frozen | 0.0201 | 0.0402 | 0.1169 | 0.2946 |
| Stress original | 2.8185 | 3.9613 | 4.6196 | 8.4184 |
| Stress frozen | 0.7042 | 1.6410 | 1.7912 | 2.7819 |
| Combined screen off | 0.0601 | 0.1579 | 0.2059 | 0.5447 |
| Combined screen on | 0.0282 | 0.0947 | 0.1452 | 0.3032 |

Earlier standalone V2 screen P95 was 0.0965 ms. Small differences between runs may be noise. All local P95 budgets passed. Frozen module import P95 was 33.70 ms over 12 fresh processes, once at startup. First classification P95 was 0.665 ms. Callback delay P95 under classification was 0.089 ms. Repeated CPU time was 312.5 ms against 562.5 ms originally. Peak additional traced warm allocations were 2,526 bytes against 2,148 bytes. No extra dependencies, models or Gemini classification requests.

### Simulated streaming

combined_check.py uses an in-memory chat and TTS fixture, waits for the first simulated speech payload before releasing the diagram, and checks one chat call, one system message and one copy of each applicable directive. 100 direct stream_tutor calls per arm after 10 warmups. Full respond tests run separately. These values measure in-process scheduling only.

| Stage | P50 | P95 | P99 | Max |
| --- | ---: | ---: | ---: | ---: |
| Base first payload | 0.1613 | 0.2375 | 0.5091 | 0.6203 |
| Combined off first payload | 0.1959 | 0.3720 | 0.5139 | 0.6891 |
| Combined on first payload | 0.1776 | 0.4250 | 0.5606 | 0.8256 |
| Base complete | 0.2735 | 0.3536 | 0.6288 | 0.7362 |
| Combined off complete | 0.3601 | 0.5841 | 0.7506 | 0.8471 |
| Combined on complete | 0.3202 | 0.6638 | 0.7999 | 0.9803 |

The diagram instruction adds 429 characters. V2 adds another 110 for a fixed total of 539 characters (rough estimate 135 tokens). Measured summed role content for the same empty-history fixture was 1,938 original, 2,367 diagram only, 2,488 combined. Net combined overhead was 550 characters, about 138 tokens. System text alone changed from 1,919 to 2,274 because lesson data moved to a user message. Structured requests have a separate 91-character addition. No live tokenizer or billing data was available.

## Combined patch and handoff

Main remained at the base SHA. No upstream conflicts. In disposable copies the guardrail patch applied before the diagram patch. Both touch app.py and stem_scope.py. Their changes compose cleanly. Integration also needed the following adjustments.

- Preserve the water-cycle terms in the shared subject regex. The disabled path still uses legacy scope and now maps a limited set of complete diagram commands to the existing follow-up intent only during an active lesson. Enabled uses the frozen classifier. This does not give arbitrary questions access based on old context.
- Preserve partial bare diagram openers across long-clause flushes. Route validated cards to the last spoken clause. No audio, interruption or provider code was changed outside the existing streaming adapter.
- Update the exact classroom asset-order expectation in tests/frontend/classroom/verify.js for the two new assets. Keep all checks strict. This edit is proposed in the patch only.

On the combined snapshot the Python suites passed 595 with 6 skips off and 600 with 1 skip on. These include core, speech, eval, frontend, classroom_eval, stem_rag, guardrails and the two explicit diagram checks. Five tests require V2 and one optional embedding test lacks local assets. The launcher tests needed the Windows PowerShell module path isolated. The audio development test needed disposable Git metadata. All 12 audio entry points passed, including 96 paired synthetic trials. Also passed 57 classroom checks, 15 reconnect scenarios, 60 design checks, classroom browser checks, 7 diagram Node tests and 96 Chrome layout checks with interactions. Formula, matrix, array and code scenes retained priority. Mock provider tests verified local rejection without chat or diagrams and active-lesson diagram generation in both modes.

See the [current deployment guide](../../docs/interactive-learning.md). The above results describe the earlier disposable integration.
