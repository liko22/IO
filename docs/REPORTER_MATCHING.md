# Reporter exclusion (E7.5, E5.5–6, E8)

Only ADMIN and EDITOR can change the registry. A reference must be JPEG or PNG, up to 20 MiB,
with exactly one detected face at least 112 px high and Laplacian variance at least 50.
Only the name, creator, timestamps, model ID, quality and AES-GCM encrypted ArcFace vector
are stored in SQLCipher. Decryption binds the vector to the reporter ID and model.
Deleting the reporter cascades to its vectors.

No selection means every track is masked. A selected reporter must have at least one photo.
Score each observation using the best cosine against each selected reporter's photos.
Quality is detection confidence multiplied by face height / 112 and variance / 100, both
factors capped at one. Use the best usable observation from each of up to eight successive
groups with quality at least 0.25. Require three usable observations, median similarity of
at least 0.45 and a margin of 0.10 over the runner-up. The per-observation guard also
checks intervening detections at T_match − 0.1 (0.35 by default), rather than the stricter track-acceptance threshold. Unconfirmed intervals are blurred immediately. Similarity dips shorter than 500 ms are bridged instead of causing a temporary blur gap. A mismatch lasting 500 ms ends the exemption at its first observation and for the rest of the track. Only IDs and scores go into
job statistics. Speech masking applies to all voices.

## Calibration on the repository NASA portraits (17 December 2026)

All 28 unordered pairs, raw cosine before clipping, rounded to three decimals.

| Pair type | n | Minimum | Median | Maximum | Accepted at 0.45 |
|---|---:|---:|---:|---:|---:|
| Same person | 3 | 0.674 | 0.701 | 0.706 | 3/3 |
| Different people | 25 | −0.143 | 0.048 | 0.149 | 0/25 |

Genuine pairs were Aldrin, Ride and Armstrong respectively. These are clean portraits.
The small set cannot establish a general error rate for field footage. Run
`uv run pytest tests/integration/test_reporters.py tests/integration/test_reporter_stage.py`
from engine. The video test uses Ride photo 1 as the reference, photo 2 in a two-person
clip, and compares both halves of every frame before encoding, with and without selection.
