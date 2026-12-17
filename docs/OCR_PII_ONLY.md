# B3 — selective PII masking in video text

## Goal

Add an optional video-analysis stage that detects text regions with OCR and masks only
regions classified as personal or sensitive data. Ordinary document text must remain
readable: headings, authority names, labels, instructions, captions and unrelated numbers
are not masked merely because OCR found text.

## Proposed processing flow

1. Decode sampled frames from the existing read-only video stream.
2. Run RapidOCR with PP-OCR ONNX weights on CPU. Resolve every weight through the
   repository model manifest and `ModelStore.path()`; do not let the OCR library download
   weights itself at runtime.
3. Normalize OCR output into text + frame-relative bounding boxes. Reject malformed,
   non-finite, inverted or out-of-frame boxes.
4. Pass recognized text through a dedicated PII selector. Reuse the existing Polish
   identifier and name-recognition rules where their contracts fit; add conservative
   contextual rules for addresses, email, phone, PESEL, ID-card and passport values.
5. Expand and clip only selected PII boxes, then apply the existing strong blur to those
   rectangles. Do not blur the entire frame on OCR errors: this is a PII-only feature,
   and OCR failure must leave unrelated text untouched. Record an internal warning/count,
   never recognized text, in logs or job statistics.
6. Merge overlapping boxes and track detections across adjacent sampled frames to avoid
   flicker. Keep the original frame untouched outside the selected regions.

## Model and dependency constraints

- OCR inference is local and CPU-only; no frame or recognized text is sent to a service.
- RapidOCR Python package is proposed under Apache-2.0. Pin/lock the dependency after
  checking its transitive dependencies and supported Python 3.12 wheels.
- PP-OCR model weights must be separately listed in `models/manifest.yaml` with exact
  upstream URL, byte size, SHA-256, code/weights license and source. Do not commit weights.
- Select a Latin recognition model whose character dictionary covers Polish diacritics
  (ą ć ę ł ń ó ś ź ż), and verify it with fixture images before enabling it by default.
- The OCR stage should load lazily, like the face stage, so app startup does not require
  OCR weights. Missing/corrupt weights should produce a clear model-missing error only
  when this feature is enabled.

## Required tests before enabling

- Unit tests for PII selection: PESEL, phone, email, Polish name + surname, address and
  document identifiers are selected in suitable context.
- Negative tests: ordinary numbers, dates, page numbers, document headings, office names,
  labels and instructions are not selected.
- Geometry tests: invalid boxes are rejected; clipping and padding stay within frame bounds.
- Pixel tests: only selected boxes change; all pixels outside them remain byte-identical.
- Pipeline tests: OCR errors never trigger whole-frame masking; OCR is lazy; no text content
  appears in logs, stats, warnings or persisted job metadata.
- Polish fixture images with realistic document layouts, including low contrast and rotation.
- Run the full repository check and verify model download hashes on a clean environment.

## Current status

This document records the agreed design only. It does not claim that OCR, model weights,
the dependency, UI settings or video masking have been implemented. The feature must not
be presented as available until the implementation and tests above are complete.
