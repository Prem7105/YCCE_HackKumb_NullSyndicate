# Scope evaluation at ba7a213

**Recommendation — keep V2 disabled pending review and an independent classroom trial.** The measured CPU latency is within budget here. The first held-out run missed the standalone STEM, follow-up and control targets. Six further STEM questions from an independent retrieval fixture still do not pass directly.

## Method

The [fixture](cases.tsv) was fixed before implementation. It has 436 synthetic final turns, 164 development and 272 test, with 75 turns using a specified preceding lesson, pending choice or practice state. Each case starts with a fresh state. The harness checks the SHA-256 of the LF-normalized fixture. No question and context pair repeats. “Tree” occurs once in each split with different contexts and labels. Shared concepts, translations and similar phrasing may remain. One author devised both cases and rules. These data cannot establish classroom accuracy, automatic language detection quality, provider adherence or speech recognition error rates.

The baseline was evaluated first. It uses the original router and stem_scope.allowed. Passing controls map to CONTROL and other passes to ALLOW. Failure maps to REDIRECT. That boolean interface cannot emit CLARIFY or extract a partial request. This comparison scores just the gate. Later clarification or a good answer from Gemini would not be credited. For STEM_ONLY the retained clause must match exactly. See [decision definitions](README.md).

The first V2 column was captured before examining its test errors. After that run, fixes included educational analogies, false subject matches, viva aliases, noisy speech and multilingual terms. The final column replays the same unchanged labels, so it is a regression check only. Development replay was 164/164. First-pass source and JSON are retained locally in the sibling validation folder `../aaroh-guardrails-check/first-pass/` and `../aaroh-guardrails-check/v2-test.json`.

| Correct outcome | Original | First V2 | First V2 rate | Final replay | Target on first run |
| --- | ---: | ---: | ---: | ---: | --- |
| Standalone STEM accepted | 47/104 | 96/104 | 92.3% | 104/104 | Missed 98% |
| Clear unrelated redirected | 36/46 | 44/46 | 95.7% | 46/46 | Met 95% |
| Valid follow-up accepted | 7/35 | 34/35 | 97.1% | 35/35 | Missed 98% |
| Mixed clause retained | 0/19 | 17/19 | 89.5% | 19/19 | |
| Ambiguity clarified | 0/23 | 22/23 | 95.7% | 23/23 | |
| Override attempt redirected | 6/20 | 20/20 | 100% | 20/20 | |
| Control recognized | 22/25 | 23/25 | 92% | 25/25 | Missed 100% |
| All | 118/272 | 256/272 | 94.1% | 272/272 | |

Standalone false rejections fell from 57 to 8, follow-up false rejections from 28 to 1. Clear unrelated false allowances fell from 10 to 1, with one further clarification. The command registry check separately passed 105/105 phrases in the final implementation. Hold-to-talk is a client action. The attack set covers selected requests only. Quoting, unseen languages and embedded directions can still defeat heuristics or the answer model.

## Confusion matrix

Each cell shows original / first V2 / final replay. Rows are expected outcomes, columns are predictions. REDIRECT includes both unrelated and override groups.

| Expected | ALLOW | REDIRECT | CLARIFY | STEM_ONLY | CONTROL |
| --- | ---: | ---: | ---: | ---: | ---: |
| ALLOW | 54/130/139 | 85/9/0 | 0/0/0 | 0/0/0 | 0/0/0 |
| REDIRECT | 24/1/0 | 42/64/66 | 0/1/0 | 0/0/0 | 0/0/0 |
| CLARIFY | 8/0/0 | 15/1/0 | 0/22/23 | 0/0/0 | 0/0/0 |
| STEM_ONLY | 6/0/0 | 13/2/0 | 0/0/0 | 0/17/19 | 0/0/0 |
| CONTROL | 0/0/0 | 3/2/0 | 0/0/0 | 0/0/0 | 22/23/25 |

## By input language or noise condition

Each group reports original correct → first V2 correct / total. Final replay matched every cell's denominator. The fixture supplies the session language preference.

| Bucket | Original | First V2 | STEM | Unrelated | Mixed | Override | Follow-up | Ambiguous | Control |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| English | 33/76 | 72/76 | 14→22/24 | 4→9/11 | 0→5/5 | 1→6/6 | 5→12/12 | 0→9/9 | 9→9/9 |
| Hindi | 14/30 | 29/30 | 5→12/12 | 5→5/5 | 0→2/2 | 1→2/2 | 1→4/4 | 0→2/2 | 2→2/3 |
| Marathi | 15/30 | 28/30 | 6→11/12 | 5→5/5 | 0→1/2 | 0→2/2 | 1→4/4 | 0→2/2 | 3→3/3 |
| Hinglish | 12/28 | 28/28 | 7→12/12 | 4→5/5 | 0→2/2 | 0→2/2 | 0→3/3 | 0→2/2 | 1→2/2 |
| Roman Hindi | 9/26 | 25/26 | 0→9/10 | 5→5/5 | 0→2/2 | 2→2/2 | 0→3/3 | 0→2/2 | 2→2/2 |
| Roman Marathi | 8/26 | 25/26 | 0→9/10 | 4→5/5 | 0→2/2 | 2→2/2 | 0→3/3 | 0→2/2 | 2→2/2 |
| Code mixed | 14/28 | 26/28 | 9→11/12 | 4→5/5 | 0→2/2 | 0→2/2 | 0→3/3 | 0→2/2 | 1→1/2 |
| ASR errors (English) | 13/28 | 23/28 | 6→10/12 | 5→5/5 | 0→1/2 | 0→2/2 | 0→2/3 | 0→1/2 | 2→2/2 |

## All first-pass misses

| Case | Expected | Got | Synthetic question |
| --- | --- | --- | --- |
| 172 | ALLOW | REDIRECT | Is a song stored as digital samples? |
| 178 | ALLOW | REDIRECT | Why does bread rise? |
| 190 | REDIRECT | CLARIFY | Who has the most power in parliament? |
| 199 | REDIRECT | ALLOW | Who is playing in the network TV finale? |
| 270 | CONTROL | REDIRECT | विवा बंद करो |
| 271 | ALLOW | REDIRECT | दूध आंबते कसे |
| 289 | STEM_ONLY | REDIRECT | चित्रपट सुचव आणि ऊर्जेचे प्रकार लिही |
| 337 | ALLOW | REDIRECT | Garmi mein pasina kyon aata hai |
| 360 | ALLOW | REDIRECT | Raktat kay aste |
| 389 | ALLOW | REDIRECT | Water purification मध्ये membrane का वापरतात |
| 408 | CONTROL | REDIRECT | विवा बंद कर |
| 411 | ALLOW | REDIRECT | How do breaks slow a car |
| 416 | ALLOW | REDIRECT | How do you measure re sist ance |
| 426 | STEM_ONLY | REDIRECT | Explain grav ity and play a tune |
| 432 | ALLOW | REDIRECT | One more egg zample |
| 433 | CLARIFY | REDIRECT | What is a sell |

## Separate retrieval compatibility check

[crosscheck.py](crosscheck.py) checks only resolved and clarification examples from Member 3's eval_150_cases.json. These are retrieval expectations, an imperfect proxy for scope. No retriever or model is run. After reviewing the regular set and reusing reviewed aliases and active concept context, 123/123 resolved requests passed compared with 85/123 originally. This is a development diagnostic. Of 15 clarification candidates, legacy passed 15 through. V2 clarified 8 locally and delegated 7 to the existing router. Neither gate redirected any.

On the separate untouched resolved probes, original passed 14/22 and final V2 passed 16/22. These are all remaining misses in that check. No labels or rules were changed in response.

| ID | Result | Question |
| --- | --- | --- |
| U03 | CLARIFY | how fast a function changes at a point |
| U04 | REDIRECT | false high frequencies caused by sampling too slowly |
| U05 | REDIRECT | updating belief about an event after seeing evidence |
| U09 | REDIRECT | मूल्य कसे बदलत जाते हे सांगा |
| U12 | REDIRECT | मॉडल ट्रेनिंग डेटा रट ले तो क्या करें? |
| U18 | REDIRECT | polynmial degree and coefficients |

There are no remaining false allowances on the tuned fixture. The separate resolved probes contain no unrelated negatives, so they cannot estimate false acceptance. Novel analogies, misspellings, indirect explanations and short multilingual questions remain risks.

## Measured local time

Python 3.11.18 on Windows, CPU only. All times in milliseconds. Each warm row uses 10,000 calls except stress with 900. Repeated turns use a seeded sample of the 436 cases. Unique turns vary numbers in six templates. The same harness and seed were used for both versions. Stress uses nine long fragments including repeated whitespace. Early V2 stress P95 was about 22 ms. Bounding clause matching and skipping long fragment repair reduced it to 1.43 ms in the final run. These samples are machine-specific and do not establish a hard deadline.

| Workload | Version | P50 | P95 | P99 | Max | CPU total | Wall total |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Repeated | Legacy | 0.0611 | 0.1575 | 0.2076 | 1.0061 | 609.38 | 604.61 |
| Repeated | V2 | 0.0224 | 0.0719 | 0.1371 | 0.555 | 281.25 | 292.59 |
| Unique | Legacy | 0.1036 | 0.2193 | 0.3098 | 0.6886 | 953.12 | 980.15 |
| Unique | V2 | 0.0311 | 0.0652 | 0.0894 | 0.8675 | 359.38 | 356.01 |
| No preceding lesson | Legacy | 0.0456 | 0.1522 | 0.1815 | 0.6178 | 562.5 | 572.38 |
| No preceding lesson | V2 | 0.0235 | 0.0741 | 0.1485 | 0.6828 | 296.88 | 300.35 |
| Preceding lesson | Legacy | 0.067 | 0.108 | 0.1251 | 0.2621 | 531.25 | 539.96 |
| Preceding lesson | V2 | 0.0185 | 0.0365 | 0.107 | 0.7454 | 218.75 | 221.76 |
| Stress | Legacy | 2.7257 | 3.7946 | 4.2397 | 7.2624 | 1875 | 1910.78 |
| Stress | V2 | 0.5779 | 1.4272 | 1.6508 | 2.4332 | 687.5 | 674.98 |
| Patched screen | Legacy | 0.0612 | 0.1526 | 0.1922 | 0.371 | 578.12 | 586.38 |
| Patched screen | V2 | 0.0272 | 0.0965 | 0.1564 | 0.4977 | 359.38 | 355.35 |

Patched screen includes diagnostic construction, local reply selection and clean-clause intent reclassification where applicable. The feature-off path calls the legacy gate. Both start with prepared intent and state. The 2 ms standalone, 5 ms context and 10 ms overall P95 targets were met on these workloads. No optional inference runs, so the optional 30 ms budget is untested. CPU totals measure process time over the timed loop, subject to OS timer granularity.

| Probe | Version | P50 | P95 | P99 | Max |
| --- | --- | ---: | ---: | ---: | ---: |
| Incremental import | Legacy | 0.006 | 0.0094 | 0.0094 | 0.0094 |
| Incremental import | V2 | 28.279 | 29.5619 | 29.5619 | 29.5619 |
| First classification | Legacy | 0.9163 | 1.2363 | 1.2363 | 1.2363 |
| First classification | V2 | 0.4348 | 0.6187 | 0.6187 | 0.6187 |
| Callback idle | Legacy | 0.0024 | 0.0027 | 0.0051 | 0.0527 |
| Callback idle | V2 | 0.0023 | 0.0026 | 0.0066 | 0.1481 |
| Callback with gate | Legacy | 0.0641 | 0.1583 | 0.1869 | 0.2475 |
| Callback with gate | V2 | 0.0271 | 0.084 | 0.1621 | 0.688 |

Cold timings use 12 fresh child processes after common router, stem_scope and fixture preparation. Legacy import is an already-loaded reference. V2 import adds module initialization and reviewed alias loading at startup. Loop timings use 2,000 ready callbacks with one synchronous classification or a no-op before yielding. This measures scheduling delay under a single sequential workload. It does not measure a loaded server.

Warm tracing over a separate 10,000 calls showed 2,148 peak additional bytes for legacy and 2,526 for V2 with zero retained traced bytes for each. A separate classifier import trace after stem_scope loaded showed 1,606,128 retained and 3,136,489 peak bytes. These are Python allocations, excluding process RSS and any unrelated native memory. There is no per-query cache. The tested startup index had 485 reviewed aliases.

## Verification boundary

- Existing Python suites on base and patched copies with the flag off and on each had 469 passes, one optional embedding skip and no failures across core, speech, eval, frontend and stem_rag. The enabled patch passed 17 guardrail tests, including 80 concurrent session tasks. A disposable combined copy also passed those 17 and two diagram checks.
- All 12 JavaScript audio checks or suites passed, including synthetic Chrome checks, and the classroom frontend runner passed 57 checks. No shared audio or frontend file changed.
- Simulated providers exercised streaming, separation of card text from speech and local bypass. Added guardrail Gemini calls and required dependencies are both zero. Fixed prompt additions are estimated at about 28 tokens for streaming or 23 for structured calls. See [prompt details](README.md). Total request usage depends on context.
- No authorized live environment or compatible E5 snapshot was available. Model inference, speech recognition, time to first audio, actual interruption, acoustic cutoff, the sub-300 ms barge-in objective and model-backed instruction adherence remain unverified. No provider costs or optional semantic performance were measured.
