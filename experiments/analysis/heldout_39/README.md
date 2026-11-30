# Reconstructed 39-video held-out statistics

These scripts were reconstructed from the saved 39-video A0/B0 evaluation
metrics because the original bootstrap and sign-test scripts were not found.
They do not rerun inference or edit any saved evaluation output.

## Inputs and dependencies

The scripts read:

- `experiments/runs/heldout-eval-kill-20261116-c/metrics.json`, which contains
  the per-video, per-class raw TrackEval HOTA statistics.
- `experiments/runs/heldout-inputs/eval-selection-39.json`, used to verify the
  exact 39 video IDs.

For aggregation they use the pinned TrackEval checkout at revision
`12c8791b303e0a0b50f753af204249e622d0281a`, through
`tracking_lab.evaluate.metric_objects`. Python 3.12 or newer, NumPy 2.2.6, and
SciPy 1.18.1 are listed by the experiment environment. Model weights, video
frames, masks, and GPU inference are not needed to run these statistical
analyses once the metrics JSON is available.

From the repository root, create the Python environment, install the numerical
dependencies, and restore the exact TrackEval revision:

```powershell
py -3.12 -m venv experiments\.venv
experiments\.venv\Scripts\python.exe -m pip install numpy==2.2.6 scipy==1.18.1
New-Item -ItemType Directory -Force experiments\external | Out-Null
git clone https://github.com/JonathonLuiten/TrackEval.git experiments\external\TrackEval
git -C experiments\external\TrackEval checkout --detach 12c8791b303e0a0b50f753af204249e622d0281a
```

The helper rejects a different or locally modified TrackEval checkout and
checks that the saved metrics record the same revision and aggregation method.

## Commands

Run from the repository root. The defaults point to the original local run
artifacts; `--metrics` and `--selection` can be used to pass other copies.

```powershell
experiments\.venv\Scripts\python.exe experiments\analysis\heldout_39\bootstrap.py
experiments\.venv\Scripts\python.exe experiments\analysis\heldout_39\sign_test.py
```

Both commands print JSON to standard output and leave their input files
unchanged.

## Method

The bootstrap samples 39 videos with replacement for each of 5,000 replicates,
using the same sampled IDs for A0 and B0. The random generator is NumPy
`default_rng` (PCG64), seed 550. For each replicate and system it recombines
the saved per-video raw HOTA arrays with TrackEval's `combine_sequences`
within each class, then applies `combine_classes_class_averaged` with equal
weight over that system's non-empty classes. HOTA, DetA, and AssA are each
averaged over TrackEval's 19 alpha thresholds. The reported interval is the
95% percentile interval with NumPy's linear quantile interpolation. The script
first verifies that recombining all 39 videos exactly reproduces the saved
macro metrics.

The sign test is on paired per-video class-macro HOTA, with a shared class set
for each pair: classes with GT or predicted detections in either system for
that video. It uses exact, unrounded scores; only exact equality is a tie. Ties
are excluded from a two-sided exact binomial sign test.

## Recomputed results

All six full-sample HOTA, DetA, and AssA values exactly matched the saved
macro metrics before bootstrapping. With the method above, the results were:

| Metric | Bootstrap mean (B0 − A0) | 95% percentile interval |
|---|---:|---:|
| HOTA | +0.015181 | [−0.084274, +0.091070] |
| DetA | −0.053552 | [−0.147886, +0.036000] |
| AssA | +0.122865 | [−0.003464, +0.214475] |

The means and HOTA/DetA intervals agree with the reported values when rounded
to three decimals. The AssA interval rounds to [−0.003, +0.214], one
thousandth different at each endpoint from the reported [−0.004, +0.215].
The original random-number and quantile implementation was not available, so
these scripts use the explicit generator and percentile convention above
rather than tuning them to the report.

The sign test gives **31 B0 wins, 7 losses, and 1 tie**, with two-sided exact
`p = 0.0001161670` (38 non-tied pairs). This does not reproduce the reported
30/7/2. Under the documented paired class set, video 2791 is an exact tie;
video 2973 is a B0 win (HOTA difference +0.002540), not a tie. The missing
original sign-test script leaves its per-video class-set and tie-handling
choices unverified; no tolerance or rounding was introduced to force the
reported count.

## Original artifacts to review before committing

These are the small original result/configuration files needed for a
reproducible statistical cross-check. They currently live under ignored
`experiments/runs/` and are not pushed; review them before explicitly adding
them to Git.

| Artifact | Size | Purpose |
|---|---:|---|
| `experiments/runs/heldout-eval-kill-20261116-c/metrics.json` | 2,825,924 bytes | Required per-video raw metrics |
| `experiments/runs/heldout-eval-kill-20261116-c/config.json` | 438 bytes | Original run configuration |
| `experiments/runs/heldout-eval-kill-20261116-c/verification.json` | 277 bytes | Verification status for the 39-video result |
| `experiments/runs/heldout-inputs/eval-selection-39.json` | 604 bytes | Exact selected video IDs |
| `experiments/runs/heldout-inputs/exclusion-2981.json` | 472 bytes | Documents the pre-existing exclusion rule |
| `experiments/runs/heldout-eval-kill-20261116-c/scores-readable.txt` | 1,386 bytes | Optional human-readable aggregate scores |

`summary.json` is useful provenance but contains an absolute, machine-specific
`samples_root`. Do not commit that original file unchanged without reviewing
and sanitizing the path. The 767,408-byte `input-manifest.json` is not needed
by these scripts; it records per-video/frame dataset details and can be
omitted from a statistics-only commit unless separately needed for audit.

Do not add the model checkpoints, dataset packages, raw frames/masks,
predictions, or state traces for this analysis. The workspace also contains
untracked evaluation ZIPs of approximately 177 MB, 369 MB, and 319 MB; they
are unrelated to running these statistics. No files have been staged.
