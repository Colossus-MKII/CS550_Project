# Website source validation

This is the first version-controlled snapshot of the previously local website.
It contains the project/learning page generators, bilingual templates, shared
navigation and reading-position logic, local preview server, teaching examples,
small icon assets and tests. It does not reconstruct earlier Git history.

## Source-only checkout

`python -m learning.preview` builds a fresh local preview from the tracked source
and existing tracked proposal documents. It does not import the neural experiment
runtime, load model weights, run inference or copy saved experiment datasets.
Existing output directories are refused. Missing measurement/media assets remain
explicitly unavailable; the preview does not fabricate research results.

The website-only requirements omit PyTorch and model packages. The full optional
lesson environment remains documented separately in `README.md`.

## Verification scope

- Python tests cover bilingual content structure, local links, safe embedded JSON,
  result-import provenance, source references, asset allowlists, source-only
  generation, protection of existing runs and the local HTTP preview server.
- One additional cohort check uses local saved results excluded from Git. It runs
  when `CS550_SITE_OUTPUT` points to an available site, otherwise it is explicitly
  skipped. Fresh checkouts still run the source-only cohort/template checks.
- JavaScript syntax is checked for the shared interactions and browser harnesses.
- The source-publication check also exports only Git-tracked content to a fresh
  local directory and reruns the portable tests and source-only build there.

## Source-publication checks (2026-10-21)

- Existing local environment: **86 website tests passed**, including the optional
  saved-cohort integration check.
- Fresh export of Git-tracked source: **85 passed, 1 skipped**. The skipped check
  needs the locally retained cohort assets; all portable checks passed.
- The source-only CLI built **54 HTML pages** without model-runtime imports or
  saved experiment resources. Its test checks every local file/anchor reference
  and every page's ID uniqueness; absent logs are shown as unavailable.
- JavaScript syntax, Git whitespace checks, staged-path/size review and credential
  pattern checks passed. Existing unrelated experiment edits were preserved.

## Earlier browser verification

The 2026-10-20 reading-position audit covered the then-current 12 bilingual page
families (24 pages, 99 main sections): 111 desktop positions, 24 mobile positions,
12 mobile menus and five expanded-content/selected-state scenarios. All 280
language switches passed, with maximum measured block-position error below
0.5 pixels. Both language directions, paragraph/row progress, closed disclosures,
sidebar expansion/visibility and selected frames/program steps were checked.

Those measurements predate the separate cohort-page addition. Current cohort
template/assets checks are recorded by the Python suite; the earlier browser grid
is not presented as browser verification of later features. Raw browser artifacts
and workstation/network operation logs remain local.

## Excluded resources

Generated HTML/result trees, raw data, predictions, model weights, videos,
third-party checkouts, virtual environments, caches and private connection files
remain ignored. Only the website sources and small static icons are shared.

## Validation and held-out website import — 22 November 2026

- Added both bilingual split pages with 40 baseline videos per split, six H/R
  events per split, 48 main branches and eight repeat branches per split.
- Linked development, validation and held-out evidence in the homepage, route,
  results directory and older analyses. Findings link to their matching event.
- Kept split scores separate; documented the held-out SAM recovery coverage gap,
  original-ID recovery versus stable maintenance, prompt-source interactions,
  exclusions, repeat scope and the approved 2981 resource-guard exception.
- Verification: 98 website tests passed; after final wording/link adjustments,
  all nine affected-page tests passed again. HTTP HEAD passed for all 344 new
  page/resource files (104 MP4s); both splits returned correct 206 byte ranges.
- Browser checked Chinese/English navigation, event disclosures, validation-to-
  held-out links and an H/R video playing with readyState 4 and no media error.
- All 12 recorded scientific provenance hashes still matched source archives.
  Display curves were redrawn only from saved values with split-specific labels;
  scientific predictions, scores and original figures were not rewritten.
- No model experiment, Git commit/push, or course submission was performed.


## 28 November 2026 reading and evidence update

- `python -m pytest learning/tests -q` with the staged saved-site output passed all 98 website tests. This includes the source-only preview's blocked-model-import and local-link checks, and signed H−N / R−H display checks against saved paired counts. After the final wording changes, the eight affected study/long-window checks passed again.
- Staged generation produced 32 bilingual page-family HTML files and 40 current source-reference HTML views. All 10,384 local file/media/anchor references resolved. Existing current-page anchor IDs were retained; original Proposal downloads matched byte for byte.
- The 23 November synthesis's 106 source SHA256 values all matched before import and after installation. Validation/held-out metric tables matched the original baseline CSV at full precision. The four curated numeric/provenance files were copied byte for byte; scientific runs and frozen protocols were read only.
- Chrome acceptance followed all 12 stages in English at the default desktop viewport and in Chinese at 390×844. Current-page and current-section markers matched, outline groups opened, and document width stayed within the viewport. Temporary viewport overrides were reset.
- Native language-button clicks preserved the desktop and narrow-screen flow chapter. EF01 retained its expanded event and YOLO condition after switching languages. The saved 852×1056 EF01 video decoded and played through 6.6 seconds. EC02 displayed R−H=−23 for A/YOLO and +1 for A/reference. The current `resolve_events()` source link reached line 33.
- The teaching log viewer displayed the dog detection at frame 105 and new ByteTrack ID6 at 106. Its blue learning theme was checked. Lifecycle deletion around frame 101 is labeled as inference from the retention rule, separate from recorded events.
- Browser screenshots and route observations are local in `outputs/learning/20261011-095748-9d89fd/browser-qa-review-20261128/`. AP, formal warmed synchronized end-to-end FPS, complete peak VRAM and intervention costs remain pending. The separate 39-video report's bootstrap/significance claims remain unverified against original files/scripts.

## 28 November 2026 frame playback stability

- Audited all 20 bilingual pages containing frame controls: dataset, handbook and eight project video page families. Project diagnosis and teaching source-frame viewers now publish decoded images and matching records together on the next paint, ignore superseded requests, preserve layout during loading and recover after failed loads. Removed loading opacity fades. Teaching image dimensions reserve their initial footprint.
- Teaching video stepping uses frame-center timestamps and the latest pending target for rapid clicks. Project video readiness follows the final seek; delayed metadata does not scroll the page. Frame counters reserve space across digit boundaries. Shared styles were updated in all 32 current HTML pages; existing links, IDs, media and scientific results were retained.
- Browser acceptance covered all 16 project video pages in both languages plus Chinese/English 390×844 checks. First forward, consecutive forward, previous and repeat forward kept player geometry and scrollY unchanged with readyState 4 and no script errors. The 9→10 boundary also retained geometry. Both teaching languages' five video players and their source-image/log viewer passed; the source viewer's first/last bounds and frame 106 dog-ID record were checked. Temporary viewport overrides were reset.
- All 113 website tests passed: the default suite passed 112 with one optional saved-evidence check skipped; that check then passed against the current saved site. After the final counter-width styles, all nine source-preview/player rendering checks passed again. Controlled decode/paint tests cover cold loads, stale ready callbacks, rapid seeks, failures and recovery without models or browser launches.
- Read-only ffprobe checks passed for all 171 unique videos (348 bilingual instances): project clips are CFR 5 fps and teaching clips retain 29.97002997002997 fps. All 106 scientific source fingerprints still match. Screenshots and browser measurements are in `outputs/learning/20261011-095748-9d89fd/browser-qa-all-frames-20261128/`. No model experiment, commit/push or course submission was performed.

## 29 November 2026 baseline source call map

- Replaced the baseline results page's flat source list with a bilingual, collapsible call tree: run.main → execute, environment/input checks, per-video YOLO/A0, B0, then GT/diagnostics/scoring. Reports, verification, H/R and preparation remain separate entry points. All 24 archived source files remain accessible by responsibility.
- Generated 48 derived source reading views with function-definition line anchors. Their text comes from SHA-256-checked frozen sources; original snapshots and measured results were not changed. A static AST check confirmed all 27 displayed nested call edges against those sources.
- All 18 affected source-view, importer, source-preview and frame-render tests passed. All 9,590 local references in the two result pages and 48 source views resolved; every page returned HTTP 200. Browser checks covered stage folding, exact source-line links, source-language line retention, English/Chinese state transfer, current-section highlighting and a 390×844 layout without horizontal page overflow. Viewport overrides were reset. Screenshot: `browser-qa-call-map-20261129/call-map-zh.jpg` under the saved site output.

## 29 November 2026 unified baseline explorer

- Rebuilt the two Stage 1 result pages around one clip selector and one shared player/frame controller. The selected clip's video or decoded still frame, localization curve/cursor, saved review links, frame errors and target table are together; five-clip aggregate scores follow the explorer. Existing `viewer`, `curves`, per-video and source-map anchors remain valid.
- Review links, previous/next, frame range and curve clicks pause and seek the selected 5 fps video to the requested frame center. Video playback and native video seeking update the shared frame, cursor and diagnostics. Manual commits wait for decoded images and media alignment, reject old clip/frame requests and keep layout stable. A render guard prevents secondary media-ready events from publishing ahead of a pending frame transaction.
- All 123 website tests passed against the saved site. Added checks for the single shared controller, 414 saved A0/B0 curve values, media synchronization, active-playback pause, delayed clip requests, image failures and cache recovery. All 304 current page references resolved; HTTP response bytes match generated pages. All 24 frozen baseline source hashes and 106 scientific provenance hashes remain unchanged.
- Chrome acceptance covered all five clips in Chinese/English, review frames 7/8/11, playback-following, native video controls, curve selection, both viewing modes and frame bounds. Language switching preserved clip/frame/mode. At 390×844 the layout has no horizontal page overflow; fast stepping and the 9→10 boundary retained scrollY and stage height. Temporary viewport overrides were reset. Evidence and screenshot: `browser-qa-unified-baseline-20261129/` under the saved site output. No experiment, commit/push or course submission was performed.

## 29 November 2026 current aligned release and approved supplementary measurements

- Current empirical pages, teaching examples, code views and downloads use `hr-aligned-20261129-3080`: 123 clips, 246 baseline trajectories, 4,946 exported steps, 37 original coordinates across 34 videos, 73 box conditions, 292 main intervention branches and 24 repeat branches. Development 5/32/6, validation 40 and evaluation 40 remain separately identified. Evaluation is explicitly seen-coordinate reanalysis.
- Imported the subsequently approved `supplement-aligned-20261129-3080` from its `website-data.json`. All 11 listed artifact SHA-256 values and six frozen supplementary source hashes match passed verification. Independent YOLO box/mask AP50:95 is 69.89/59.84%; formal median A0/B0 speed is 71.92/5.62 exported PNG steps/s. The costs page distinguishes online system timing and allocated/reserved peaks from cached-job records and local correction timing, including co-scheduled SAM prompts/preflight. It includes 48 condition medians, 24 paired differences, PR curves, raw downloads and the separate correction/t0/t0+1 boundaries. Former current “unmeasured” status text is replaced.
- All 135 presentation/server tests passed in 37.70 seconds. Saved 8/20/30 checkpoints agree with their same-trajectory curves. Requested checks: validation B0 HOTA 55.53, evaluation B0 HOTA 62.84, validation 2783/GT1 SAM N/H/R=30/30/30 for both box sources. No model experiments are launched by these checks.
- All 6,086 main-release input fingerprints and 6,204 copied-file fingerprints match; all 196 current videos are H.264, 5 fps, with their expected baseline/event frame counts. Supplementary copies and source fingerprints also match. All 7,119 serveable current resources returned HTTP 200; a current video range request returned 206 with the correct byte count.
- `current-results/public-files.json` controls current-site serving. Actual GET/HEAD checks reject old root summary/logs/videos, old experiment JSON/media, legacy downloads and offline history with 403, while their local bytes remain. Existing host/port/run and startup launcher were retained when restarting the preview service.
- Chrome acceptance covered current Chinese/English baseline/H/R selection, frame centers, continuous frame clicks without scroll movement, clip/frame/mode retention across language changes, reference-only eligibility and AP/system/correction tables. Decoded frame images and viewer stages now participate in reading-position anchoring. A native language switch retained the teaching image top exactly at −39.25 px and frame 30. Both current event and supplementary pages fit a 390×844 viewport without horizontal overflow; overrides were reset. Browser console checks returned no errors. Evidence is under `tmp/browser-qa-current-release-20261129/`; audit reports are `tmp/current-release-audit-20261129.json` and `tmp/current-release-http-20261129.json`.

## 29 November 2026 full parameter, value and conclusion audit

- `learning.site_audit` completed 51,030 checks with no errors. The public report is `current-results/site-audit.json`, linked from the current program and run parameter tables. It covers all 41 baseline jobs, 123 videos, 37 H/R coordinates, 73 box conditions, 1,314 checkpoint windows, 13,140 H/R curve rows and 9,892 baseline diagnostic rows. All 20,399 RGB/GT input hashes, 5,069 original/current cached-YOLO files, 1,845 baseline frozen-code files, 6,086 imported source fingerprints and 6,204 main copies match. H/R frozen sources and all repeats use the same configuration/weights/source family.
- The 11 supplementary artifacts, six frozen supplementary sources and 25 copies match. Independent aggregation of all 240 formal video passes, per-condition raw-operation medians, median-of-12 group readouts and paired R−H differences agrees with the published data. All 7,120 current HTTP resources pass; current served HTML equals the audited bytes. Historical result routes remain excluded.
- Corrected stale mathematics-page “AP/cost pending” text and the dataset page's claim that later prompts are forced identical. The current common-box intervention is at t0 only. Subsequent native prompts diverge in 12/49 development, 4/12 validation and 1/12 evaluation SAM pairs; R−H includes closed-loop effects. H−N also includes clock renewal. N-through-t0 eligibility labels and H/R prefix-through-t0−1 labels are explicitly separate. E09/E13's actual 27/29 visible-step denominators are retained.
- Eight baseline videos contain undefined localization IoU on GT-empty frames: 260 A0/B0 points overall. Such values now produce “—”, hidden point markers and segmented curves rather than false zeros or interpolation. H/R curves likewise break over invisible-GT steps. Current reference-box metadata no longer labels its constant 1 as model confidence.
- All 139 website tests pass (39.21 seconds). Chrome acceptance confirmed Chinese/English frame 2791/0 shows undefined IoU and hidden markers, E09 at +14 shows undefined IoU with 27-step denominators and a gap in its curve, reference boxes display no detection confidence, actual saved parameter tables are visible, and no console errors were recorded. Original scientific predictions, measurements and frozen records were not modified.


## Unified experiment navigation and viewers — 30 November 2026

Merged the additional saved development batch into the main result explorers: 63 development clips and 41 development events; all 53 intervention events are selectable together. One Experiment results group replaces the dated result groups. Homepage scope, reading routes, example findings, source tables and bilingual event definitions now cover all completed evidence. Scores keep their saved aggregation boundaries; source archives and scientific manifests remain unchanged.

Validation: 142 website tests passed, including cross-source media paths and event-download paths. Actual browser checks switched original/additional clips and events, advanced frames, and preserved the selected event/frame through a language switch. The complete saved-evidence audit now independently checks the combined viewer payloads and every imported curve and event-index cell.

Final saved-evidence audit passed: 53,496 checks, 40 bilingual root pages, 8,257 accessible current resources, and 12 blocked historical routes; the combined display contains 143 completed baseline clips and 53 intervention events. Report: `current-results/site-audit.json`.


## Three-member evidence and synthesis — 30 November 2026

Integrated the latest Jingdi (79727bf) and Christina (ee8393c) branch artifacts without merging or executing model code. Renamed the original website mainline to Yupu, retained its 63 development clips/41 events and 143/53 overall coverage, repaired former homepage anchors, and added complete 143-row baseline and 630-row H/R reporting indexes. New bilingual member pages preserve protocol differences, overlapping cohorts and source precision; cross-member synthesis is exportable as TXT.

Christina statistical verification: latest committed reconstruction executed on saved arrays; all six full-sample values match exactly, 5,000 bootstrap samples with seed550 match the latest README, exact per-video sign test is31wins/7losses/1tie with p=0.00011616700794547796. No old DOCX numerical claims are used as current evidence. No new scientific inference, new conditions, Git commit or push.

144 website tests passed. Browser QA checked member navigation, the M4 source figure, all three baseline comparison rows, Yupu scope, synthesis export links and real-mouse Chinese/English reading-position preservation with synchronized outlines.

Final three-member audit passed: 53,641 checks, 48 bilingual pages, 8,301 current HTTP resources, 28 immutable branch source files, 33 member artifacts and all630 combined Yupu readout rows. Original raw inputs and source results remain unchanged. The public resource catalog is now replaced atomically after generation to avoid transient partial-catalog403 responses during refresh. Latest branch heads were rechecked and still match79727bf/ee8393c.

Restored direct feature access after the member integration: separate sidebar links for program calls and experiment parameters, first-screen shortcuts on the home/Yupu/program pages, and call-map-first program content. Both languages retain source-line destinations. All 146 website tests passed. Actual browser checks verified section links, matching global/local outline highlights, a source function line, retained member pages and language switching at the parameter section (heading offset changed by less than one pixel). This navigation repair does not alter saved experiment results or parameters; the full evidence audit above is the preceding data-verification record.

Clarified baseline sample names on the Yupu overview, development and run-record pages in both languages. Counts now have their own column, with sampling roles and the full 5+32+6+20=63 development membership explained. Collapsible rosters link all 63 clips to their selected viewer; the additional 20 clips retain their 40 saved A0/B0 score rows without inventing a pooled aggregate. Twenty current-release checks passed, including exact displayed aggregate values, membership, clip counts and all page anchors. Browser QA verified bilingual layout/section preservation, native expansion of the additional score table and a reserve-sample link selecting video2726. No scientific result or experimental setting changed.

Made the linked six-panel comparison visible in the first sidebar group, homepage shortcuts and score-table entry links. Added clip-bound interpretation cards from saved per-video focus-category scores across the starting, development, validation, evaluation and teaching viewers. All 150 website tests passed, checking every displayed clip score against its own saved source and retaining all asset/anchor checks. Browser QA switched person/dog clips and verified dog review frame45 pauses the video at the same exported frame as the curve cursor and diagnostic table; English retains clip2744/frame45. Conclusions describe the selected category and whole-system comparison, without attributing differences to a retain/reset mechanism.
