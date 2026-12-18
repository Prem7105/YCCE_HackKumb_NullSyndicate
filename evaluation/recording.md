# Recording and private dataset preparation

Use the unchanged 20 scripts in suite.tsv. Ideally four consenting speakers,
10 Hindi and 10 Marathi utterances total. Preserve the annotated English STEM
terms. Do not rehearse or tune the product on these official clips. Record
separate development prompts on other voices. Have speakers give explicit
permission for recording and provider processing; keep identities pseudonymous.
No identifiable private speech in classroom noise. Do not commit raw audio,
private transcripts, speaker identities or consent records.

## Required private inputs

    evaluation/private/recordings/
      clean/01.wav ... clean/20.wav
      noise.wav
      metadata.json

WAV: 16 kHz, mono, signed PCM16; avoid clipping and long lead/trailing silence.
Record a separate longer ambient-noise clip; keep the original if conversion
is needed. Use a local audio editor or ffmpeg only if installed, for example
`ffmpeg -i input.m4a -ac 1 -ar 16000 -c:a pcm_s16le clean/01.wav`.
Do not normalize each noisy clip independently or re-record between off/on modes.

Copy evaluation/manifest.example.json to the private metadata.json. Fill each
speaker_id with a pseudonym, actual consent_scope, and noise.consent_scope
with real permissions/rights. Script validation cannot certify consent; the
operator is responsible. Leave measurements and hashes null.

## Prepare once per fresh dataset root

From the checkout root:

    python -m evaluation.dataset --root evaluation/private/recordings --metadata evaluation/private/recordings/metadata.json --output evaluation/private/recordings/manifest.json

Use the project virtual environment interpreter on Windows if needed.
The command checks complete coverage, valid WAV format, consent metadata,
clipping, duration, seed-42 deterministic mix output, SHA-256 and alternating
off/on order. Existing output directories/manifests are rejected to preserve
earlier runs. The SNR is verified on the pre-rounding mixed components; the
script verifies the actual generated PCM bytes and clipping. It does not
validate actual classroom content, language accuracy, provider consent or live
latency. Use the identical mixed WAVs for both recognition conditions.
