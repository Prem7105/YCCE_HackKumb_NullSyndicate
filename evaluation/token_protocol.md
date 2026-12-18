# Token efficiency ablation

Independent evidence task. No provider usage was collected by the offline
scorer or its synthetic unit tests. This workload is separate from the
official 20-question noisy speech suite.

## Procedure
Freeze token_workload.example.json before scoring (30 turns in three sessions:
10 local, 10 conceptual, 5 viva, 5 notes/revision). It is a proposed dev workload;
review/adapt the viva grading criteria and pause/continue interactions with
the team before freezing. Keep identical prompts, turn order, relevant setup,
hardware, provider/model and motion/voice settings for both arms.
Baseline: same model sends relevant full conversational context on every turn.
Optimized: route with compact state and supported local controls/calculation.
Restart each session in both arms; alternate baseline-first and optimized-first
across sessions to reduce warm-up bias. Record run/order metadata separately.
A provider/model fallback changes the experiment and must be assessed separately.

Create private templates (PowerShell use UTF-8 or use WSL):

    python -m evaluation.token_eval template --workload evaluation/token_workload.example.json --arm baseline > evaluation/private/baseline.json
    python -m evaluation.token_eval template --workload evaluation/token_workload.example.json --arm optimized > evaluation/private/optimized.json

Fill the top-level provider, model, hardware_id, settings_hash, rubric_id
and source ("live" or "synthetic") consistently. settings_hash should describe
the fixed common configuration, excluding the experimental routing/context
change. Preserve raw usage logs privately. For each turn record status, route,
elapsed_ms, quality grade and all LLM attempts including retries, cancellations
and speculative calls. Set attempts=[] only when known that no request was
made; attempts=null when the call log is incomplete. Pending turns remain null.
Example attempt structure (illustrative nulls, not measurements):

    {"attempt_id":"A01-1","provider":"<actual>","model":"<actual>",
     "status":"ok","retry":false,"usage":{"total_tokens":null,
     "input_tokens":null,"output_tokens":null,"cached_tokens":null,
     "reasoning_tokens":null,"repeated_context_tokens":null}}

All counts are provider-reported except repeated_context_tokens, which must
be measured with the same tokenizer against the repeated context; otherwise
leave it unknown. Use provider total directly (including whatever categories
it defines). Never add reasoning or cached tokens to that total. If no provider
total is available, keep it unknown rather than assume input/output counts are
disjoint. Aggregate every attempt including failed and cancelled work. Failed
turns are not counted as successful local bypasses. A complete call log with
zero requests is still included in the raw no-request bypass metric.

Grade each turn independently using the frozen rubric: correct, partial,
incorrect or unreviewed. Treat timeout/error as failures, not correct.
Viva grading depends on the actual question and context; do not force a canned
answer. Check that notes include only delivered/correct information.
Report all per-turn quality and completion regressions.

Optional actual_billing and estimated_list_cost are separate
{currency, amount} records for comparable workload costs. Zero billed cost
under free quota does not imply zero list-price cost. Keep unsupported cost
fields null. Do not combine speech units or incompatible currencies.

    python -m evaluation.token_eval compare --workload evaluation/token_workload.example.json --baseline evaluation/private/baseline.json --optimized evaluation/private/optimized.json

The tool requires matching workload hash, provider/model, hardware, settings,
rubric and measurement source, and all 30 IDs. It reports token reduction,
repeated context reduction, raw and completed bypass rates, missing usage,
cancellations/retries, quality and completion regressions, and separate actual
bill/list-price reductions. Missing totals, unmatched setups or zero baseline
do not produce a savings percentage. Partial quality review cannot establish
non-regression. Team aspirations are >=50% total savings, >=60% repeated context
reduction, >=25% bypass, without material quality loss. They are not measured
results or official ED-02 thresholds.

## Import Core's finalized provider-attempt ledger

Speech adapter contract verified against feature/indic commit
`7e5607abf197404de86589c324d0031b2c065ce4`, providers/INTEGRATION.md.
Core owns the actual ledger export; the evaluator does not call providers.
Export the finalized Core attempts as one JSON array per arm (including
failures, timeouts, retries and cancelled requests). Do not append the
get_attempt() record again if the on_attempt sink already received it.
Every record must include session_id and integer turn_id, as well as the
existing attempt fields. Keep native Groq/Ollama attempts in the ledger
if used; missing native capture means the log is incomplete.

Create a private mapping from the frozen workload ID to the **actual**
runtime session and turn, not the workload's A/B/C labels or guessed order:

    [{"workload_id":"A01","session_id":"actual-runtime-id","turn_id":1,"complete":true},
     {"workload_id":"A02","session_id":"actual-runtime-id","turn_id":2,"complete":false}]

These are illustrative, not observed IDs. Update the arm template with
actual metadata, status, route, elapsed time and quality review, leaving
all attempts null. Keep complete=false unless the entire request log for
that turn is finalized and independently reconciled; complete=true with
no records means verified zero requests. Unmapped workload turns remain
unknown. Unmapped ledger records, duplicated attempt IDs, and nonunique
mapping entries are rejected rather than silently discarded.

    python -m evaluation.attempt_import --workload evaluation/token_workload.example.json --run evaluation/private/baseline.json --mapping evaluation/private/baseline-map.json --ledger evaluation/private/baseline-ledger.json --output evaluation/private/baseline-joined.json --report evaluation/private/baseline-import-report.json

Repeat for optimized. Use new output paths. Exit 0 means linkage and
declared log completeness for a single configured provider/model; it does
not certify measured usage or reviewed quality. Exit 2 preserves the
joined run and diagnostic but indicates partial logs or model/provider
changes. Partial attempts remain in the diagnostic, with null attempts
in the scoring run. Mixed-model fallback records remain linked and are
reported separately by provider/model with observed sums and missing-value
counts; never trim them to obtain a token saving percentage. Re-run the
matched experiment with one provider/model to establish the same-model
comparison. Use the existing compare command with the two -joined files
only when both linkage reports are ready. Unknown provider totals remain
null; a ready linkage is not proof of complete usage. No schema change.

### Direct Core snapshot validation (integrated candidate)

Supply an array with the latest snapshot state for each of the three runtime
sessions, retaining only session, revision, evaluation_mode, token_ledger and
token_attempts. Export after each session's final turn settles. Core ledger is
bounded, so do not wait across unrelated sessions or overwrite earlier captures.
Use the explicit workload mapping and arm template with actual status and
route from Core; keep independent quality review and elapsed metadata.
Replace --ledger with --core-snapshots in the command above:

    python -m evaluation.attempt_import --workload evaluation/token_workload.example.json --run evaluation/private/baseline.json --mapping evaluation/private/baseline-map.json --core-snapshots evaluation/private/baseline-snapshots.json --output evaluation/private/baseline-joined.json --report evaluation/private/baseline-import-report.json

The importer checks evaluation_mode, per-turn and flat attempts including
all usage/status fields, and rejects a successful zero-request turn without
local_bypass=true. Complete claims require a finalized per-turn ledger.
Repeat for optimized. Missing fields or mismatches are blockers, not zero
usage. To exercise actual Core Session code with synthetic counts only, run
`python -m evaluation.check_core_export` in the integrated checkout.
