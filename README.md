# Multi Object Segmentation and Tracking

CS550 final project by **Jingdi Wu, Yupu Guo, and Christina Ross**, Rutgers University, Fall 2026.

The October 15 revision retains two pretrained baselines: YOLO11s-seg + class-gated ByteTrack (A0) and detector-assisted SAM 2.1 Hiera Tiny (B0). It adds a shared research question: when a new observation arrives, does retaining history help recovery, or does reinitializing the target work better? ByteTrack's motion state and SAM's visual history are studied through paired retain/reset experiments with fixed model weights. The study connects system comparison, error diagnosis, recovery curves, and at most one evidence-supported automatic policy.

For local YOLO/ByteTrack and SAM 2.1 demos on an Apple Silicon Mac, follow the [Mac setup and short-run commands](learning/README.md#run-the-model-demos-on-an-apple-silicon-mac). The portable downloader fetches and hash-verifies only the two required checkpoints and one demo clip by default. Mac lessons remain separate from the scientific CUDA/BF16 evaluation protocol.

## Proposal

- [English model study guide](docs/model-guide/README.md): model roles, pipeline examples, evaluation metrics, and proposal-review questions.
- [Concise English proposal PDF](docs/proposal/proposal_short.pdf)
- [Concise Chinese review PDF](docs/proposal/proposal_short_zh.pdf)
- [Concise English source](docs/proposal/proposal_short.md) / [Chinese source](docs/proposal/proposal_short_zh.md)
- [Full English review PDF](docs/proposal/proposal.pdf)
- [Full Chinese review PDF](docs/proposal/proposal_zh.pdf)
- [Chinese Markdown](docs/proposal/proposal_zh.md)
- [LaTeX source](docs/proposal/proposal.tex)
- [Markdown content](docs/proposal/proposal.md)
- [BibTeX references](docs/proposal/references.bib)

The proposal and its LaTeX support files remain together in [docs/proposal](docs/proposal). It now uses the supplied NeurIPS 2026 template with its standard single-column layout. The supplied archive is fully unpacked in [templates/neurips](templates/neurips). The earlier ACL files remain available in [templates/acl](templates/acl) and as inactive support files in the proposal folder.

Both editions include an abstract, related work, experimental design, evaluation, and all three authors' names. Student ID lines are omitted at the team's request. The complete team-reviewed design is retained in the full edition: five English body pages plus one reference page, and four Chinese body pages plus one reference page. At the team's request, the concise edition allows up to three body pages, with references on a separate page. Content flows naturally without manual chapter breaks or stretched paragraph spacing, preserving headings, readable paragraphs and a four-group comparison table. The current English edition has three body pages; the Chinese edition has two. The original course-format source is recorded in [template provenance](docs/proposal/TEMPLATE-PROVENANCE.md); the current review format does not reinterpret that source. Coursework submission is performed by the human, never by an agent.

## Independent experiment workspace

Actual scientific experiment code lives in [experiments](experiments/README.md), with an installable `tracking_lab` package, independent inputs/configuration, tests, and Windows/Linux entrypoints. This workspace is not Windows-only; its current formal runtime requires CUDA and BF16 and is preserved separately from the Mac demos. It does not import `learning/` or use the teaching site's data paths. It runs automatic A0/B0 systems, scores class-aware masks with pinned official TrackEval, and generates saved-result figures/reports. See the [Chinese code guide](experiments/CODE_GUIDE.md). The first pilot covers five annotated videos, 207 exported steps. The teaching website only consumes saved results; it is not the experiment runtime. Data, checkpoints, third-party code and runs remain ignored. No school-server upload or coursework delivery is implied by this workspace.

## Website source and local preview

The bilingual project/learning website is versioned in [learning](learning/README.md): page generators, templates, styles, interactions, preview server and tests. The repository contains the website source; saved experiment outputs, teaching videos, datasets and weights remain separate local resources. This is the first tracked website-source snapshot after earlier local development.

For a source-only preview, install the CPU website dependencies and build a new output directory:

```bash
python -m pip install -r learning/requirements-web.txt
python -m learning.preview --output outputs/learning/source-preview
python -m learning.serve --run source-preview --port 8765
```

Open `http://127.0.0.1:8765/cs550-tracking-lab/`. This preview requires no model installation or inference. Without separately retained result assets, evidence/media pages explain their unavailable state. Existing measured runs are never overwritten. See the [website validation summary](learning/VALIDATION_SUMMARY.md) and [complete website guide](learning/README.md) for tests and saved-result workflows.

## Build

The Python builder uses the standard library and generates `docs/proposal/proposal.tex` from the Markdown content:

```bash
python tools/build_proposal.py
```

Upload `proposal.tex`, `references.bib`, and `neurips_2026.sty` from `docs/proposal` to Overleaf and select `proposal.tex` as the main document. To compile locally with Tectonic:

```bash
proposal_build_dir=$(mktemp -d)
cp docs/proposal/proposal.tex docs/proposal/references.bib docs/proposal/neurips_2026.sty "$proposal_build_dir/"
tectonic --untrusted --keep-logs --outdir "$proposal_build_dir" "$proposal_build_dir/proposal.tex"
cp "$proposal_build_dir/proposal.pdf" docs/proposal/proposal.pdf
rm -r "$proposal_build_dir"
```

Inspect the resulting PDF after edits to confirm the layout and page count.

For the concise edition, generate the separate source with references on their own page:

```bash
python tools/build_proposal.py --source docs/proposal/proposal_short.md --latex-output docs/proposal/proposal_short.tex --natural-spacing
python tools/build_proposal_zh.py --source docs/proposal/proposal_short_zh.md --output docs/proposal/proposal_short_zh.pdf
```

Compile `proposal_short.tex` with the same unchanged style and `references.bib`, using the isolated-build procedure above. The concise and full PDFs are separate files; do not overwrite the complete review edition when shortening the course proposal.

The Chinese version follows the English version section by section and is intended for team review, not as a separate conference-template submission. Rebuild it with `python tools/build_proposal_zh.py` (requires ReportLab and Microsoft YaHei fonts; use `--font-regular` and `--font-bold` for other compatible CJK TrueType fonts).

## Revised experiment scope

The target subset remains 200 labeled YouTube-VIS 2021 videos, with seed 550 and whole-video 60/20/20 splits: 120 for development, 40 for validation, and 40 held out for evaluation. The categories remain person, dog, cat, horse, and car. Split videos before sampling frames. Counts and coverage are planned until verified.

| Controlled branch | Treatment at the correction event |
| --- | --- |
| A-H | Keep ByteTrack's motion state and apply a normal Kalman update |
| A-R | Initialize motion state from the same box, with zero velocity and the default initial covariance |
| B-H | Keep SAM's target history and add the same box prompt |
| B-R | Clear the target's old inference state and initialize it from that box |

H/R branches within a pipeline share the pre-correction run, target ID, correction information, and normal subsequent input schedule. A reset does not assign a new external ID or reset other targets. The two systems' internal state types are different; compare each H/R pair first, then analyze the conditions and duration of the differences.

Actual YOLO boxes and annotation-derived current-frame reference boxes are separate diagnostic conditions. The controlled experiment explicitly supplies the target correspondence; full automatic A0/B0 results do not use that correspondence or annotation prompts. Already-deleted tracks are reported separately from common events where both systems retain usable state. Recovery experiments measure correct target following, recovery time and recurrence, with association diagnostics for ByteTrack and mask diagnostics for SAM.

Fix event selection, thresholds, observation windows, and any follow-up policy on development/validation data before held-out evaluation. Model weights stay fixed throughout the core study. A simple automatic policy is optional only if the controlled findings support it; the paired analysis remains a complete research result if no policy improves the systems.

Automatic A0/B0 inference, GT evaluation and paired state interventions have been verified locally on the RTX 3080 (10 GB). The latest development cohort contains 16 reviewed events, two corrective-box conditions and four H/R groups (128 main branches), with 8/20/30-step readouts from the same predictions. All 64 ByteTrack branches were independently replayed on CPU; two preselected events were rerun exactly on GPU. See the [cohort code guide](experiments/RECOVERY_COHORT_GUIDE.txt). These are development observations, not a held-out benchmark result. Linux entrypoints are prepared but not yet verified on school hardware. School runs must observe current Rutgers access and scheduling rules; GPU availability is not assumed.

## Pilot resources

The website and lesson source (`learning/`) are tracked. Generated results (`outputs/`), video files, datasets, model weights and private connection notes remain local and are excluded from Git. Shared model explanations are also available in the [English study guide](docs/model-guide/README.md). Local demonstrations are smoke tests, not the proposal's complete automatic pipeline or benchmark results.

Download the two required pretrained checkpoints and the dog smoke-test clip on any platform:

```bash
python tools/download_project_resources.py
```

Add `--all-videos` for all five demo clips, or `--check` to validate existing files without downloading. The older Windows downloader remains available for the optional model checkpoints and all pilot videos:

```powershell
powershell -ExecutionPolicy Bypass -File tools/download_project_resources.ps1
```

The downloaded files are ignored by Git. Their source URLs, sizes, and SHA-256 hashes are recorded in `resources/downloaded-resources.json`. See [data/README.md](data/README.md) for the YouTube-VIS 2021 download via [SlotCurri](https://github.com/wjun0830/SlotCurri) (Google Drive) and video-level subset procedure, and [models/README.md](models/README.md) for model roles and upstream sources.
