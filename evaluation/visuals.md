# Visual acceptance matrix

All real-browser/audio cases are pending until the integrated build is available.
The independent tests in tests/eval/test_visuals.py exercise synthetic trace
analysis only; they do not verify live rendering or hardware output.

| ID | Input or sequence | Expected |
|---|---|---|
| V01 | [2,5,8,12,16,23,38], target 23, low=0 high=6 | mid index 3, value 12, code/formula/speech agree |
| V02 | [1,3,5], target 4 | empty range, absent target, no invalid pointer |
| V03 | [1,2,2,2,5], target 2 | matching valid index, sorted bounds |
| V04 | [4], target 4 | low=mid=high=0, labels legible |
| V05 | malformed bounds, unsorted array, unknown scene | reject safely; microphone stays active |
| V06 | interrupt first audible clause | freeze current snapshot, future highlights stop |
| V07 | old scene arriving after interruption | discard; no stale paint |
| V08 | continue after pause | fresh turn IDs; correct saved cursor |
| V09 | change target | recompute from initial bounds |
| V10 | change verified resistance/current | matching numerical formula and spoken quantity |
| V11 | topic without renderer | speech/plain card fallback |
| V12 | rapid double interruption | zero stale audio/paint; old events rejected |
| V13 | late matching scene during audible clause | render only while exact clause active; report skew |
| V14 | playback cut before completion | do not commit unplayed text to notes |
| V15 | identical dev prompts, visuals enabled vs disabled | compare TTFA; no artificial waits |

## Trace analysis
Export calibrated first audible time and first visible animation-frame time
for each session/turn/clause. The independent trace reader uses normalized
evidence events (not a new wire contract): kind, session, turn, clause,
clock_id, time_ms. Convert the worklet frame/offset to the browser monotonic
clock with member 02 calibration before providing playback.start. Export
visual.expected when a scene is intended, visual.paint for a real paint proxy,
playback.cut/complete and vad.speech_start (new turn). Preserve observed event
order; no synthetic stage measurements. Report signed skew, p50/p95 absolute
skew, missing expected scenes, stale paints, duplicate paints and unknown
clock comparisons. A next animation frame is a paint proxy, not a physical
display measurement. Internal p95 target <=100 ms; not an official gate.
Compare same dev questions with visualization disabled/enabled and separately
report audio TTFA, failures, sample counts and timing source.
