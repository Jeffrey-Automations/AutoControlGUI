# Self-Healing Fixed-Frame Locator Benchmark

An offline, deterministic regression benchmark for comparing image-template and VLM locator versions against fixed screenshots—without sending input, capturing the live screen, or calling external networks.

## Quick start

Run from the repository root using the project's Python environment:

```python
from je_auto_control import evaluate_healing_manifest, write_healing_report

report = evaluate_healing_manifest("benchmarks/self_healing/dataset.json")
write_healing_report(report, "locator-comparison.json")
write_healing_report(report, "locator-comparison.html")
```

You can run the same evaluation from any other AutoControl surface:

- **JSON / Executor:** `["AC_self_heal_evaluate", {"path": "benchmarks/self_healing/dataset.json"}]`
- **MCP:** `ac_self_heal_evaluate`
- **CLI:** execute a JSON action file containing `AC_self_heal_evaluate`
- **GUI:** **Self-Healing → Version comparison** (commands live in the **Actions** menu; runs in a cancellable background worker)

Exported JSON and standalone HTML reports include case labels, coordinates, frame hashes, and run/step provenance—never raw PNG payloads.

---

## Synthetic dataset & acceptance baseline

The bundled dataset (`dataset.json`) contains **5 synthetic PNG frames** covering:

1. An original template match
2. A changed template match
3. A negative-origin screen with `2×` scale and a cropped region
4. An expected miss
5. An unlabelled frame

`acceptance.json` pins the expected populations: **old template 2/4 correct**, **new template 3/4 correct**, **1 unknown each**, and **0 false positives**. Rebuild the fixtures deterministically with:

```bash
python benchmarks/self_healing/build_fixtures.py
```

> **Scope note:** This tiny synthetic dataset is a regression test for the evaluation pipeline, not a benchmark of real-world application accuracy or latency improvements.

---

## Manifest schema & safety limits

Manifest **schema 1** requires `samples` and `versions`:

- **Sample fields:** `id`, relative `frame` PNG path, optional `expected_box` (half-open `[left, top, right, bottom]` in logical screen units), optional `expected_miss`, `origin`, `scale` (pixels per logical unit), `region`, `run_id`, and `step_id`.
  - `expected_box` and `expected_miss` are mutually exclusive; omitting both marks the sample as *unknown*.
  - Cropping and coordinate transforms are applied identically across all strategies, with pointer coordinates floored.
- **Version fields:** relative `template` PNG path and optional `threshold` (default `0.9`).

### Validation & resource limits

| Limit | Maximum |
|---|---|
| Manifest file size | 1 MiB |
| Single PNG size / pixels | 16 MiB / 16 million pixels |
| Total encoded assets | 64 MiB |
| Samples / versions / pairs | 500 samples / 32 versions / 10,000 pairs |

Absolute paths, `..` traversal, symlink escapes, unknown fields, duplicate JSON keys, invalid numbers, and constant-colour templates are rejected explicitly.

---

## Custom Python comparisons

Use `EvaluationSample`, `TemplateFrameLocator`, `VLMFrameLocator`, and `evaluate_locators(samples, versions)` for programmatic evaluations:

- `VLMFrameLocator` requires an explicitly supplied `VLMBackend` (it never calls `get_backend()`).
- Optional template fallbacks receive the exact same immutable sample.
- Backend exceptions and cancellation propagate immediately rather than turning into misses or partial reports.

---

## Metrics reference

Every ratio reports its numerator, denominator, and `null` when the eligible population is empty:

| Metric | Numerator | Denominator |
|---|---|---|
| **Accuracy** | Point inside `expected_box`, or correct expected miss | Labelled samples |
| **False positive** | Wrong detected point or unexpected detection | Labelled samples that returned coordinates |
| **Recovery** | Correct detected point **and** explicit `verified=True` | Fallback attempts with both a known label and explicit verification |
| **Image hit / fallback / miss** | Observed outcome for that strategy | All attempts |

### Interpreting results

- **Unknowns stay explicit:** Unlabelled samples never count as correct. `unknown` counts unlabelled samples; `verification_unknown` counts fallback attempts missing either a ground-truth label or an explicit verification result.
- **Verification is caller-supplied:** Offline adapters never click or fabricate verification.
- **Cost & timing:** Optional costs are reported in USD alongside known-cost population counts (`null` when unavailable). `p50`/`p95` linearly interpolate wall time across samples (including PNG decoding and lazy imports) without warm-up or machine normalization.
- **Secret masking:** Reports automatically mask already-resolved run-local secrets without mutating caller inputs.
