# ED-02 | Sub-second vernacular voice STEM engine
**Null Syndicate** · Members [fill] · Public URL [fill] · Tag [fill] · Resolved SHA [fill in submitted copy] · Run from PowerShell with .\run.ps1

## Data and splits
[Manifest, file sizes, checksums, consent, speakers, duration, dev/evaluation split and blind-input declaration.] Whole-clip classroom noise at 10 dB SNR, mixer seed 42. [Disclose provider nondeterminism.]

## Results
|Metric|Baseline / gate|Observed|Delta / pass|
|---|---|---|---|
|TTFA p50 / p95 over 20|<900 / <1500 ms|pending|—|
|Worst interruption / count|<300 ms every time|pending|—|
|Stale rendered frames|0|pending|—|
|Raw term recall without → with hints|25 targets|pending|—|
|Ambient false starts / minute, missed cuts|low|pending|—|

## Ablation and failures
[Paired recall change, VAD comparison, worst error, timeouts and limitations.]

## Hardware and runtime
[Device, audio route, browser, model versions, network, cold start, timing method and command duration.]

## Reproduction
With dependencies installed, run python bench.py score results.json to recompute the table metrics from recorded trials. [Add exact frozen evidence location and live replay instructions before submission.]

## Pre-integration QA (not live results)
The independent evaluation utilities were checked against synthetic fixtures:
strict threshold boundaries, incomplete trials, multiple interruption attempts,
noise mixing and calibrated visual trace analysis. No real voice recordings,
provider timing, token savings or physical display/audio measurements have been
collected in this pre-integration run. Keep the Results table pending until the
integrated candidate is tested. The starter audio queue regression is a
synthetic worklet test, not independent audible cutoff evidence.
