"""Website-only adapter for the verified 2026-11-29 aligned release.

Read saved measurements and copy an explicit asset allowlist. Never import the
experiment package, score predictions, run models, or mutate a scientific run.
"""
import argparse
import csv
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
import shutil

ROOT = Path(__file__).resolve().parents[1]
RELEASE = "hr-aligned-20261129-3080"
SUPPLEMENT = "supplement-aligned-20261129-3080"
MARKER = "current-results/manifest.json"
PREFIX = f"pilot-results/{RELEASE}/"
STAGES = ("development", "validation", "evaluation")


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def digest(path):
    h = sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def public(value):
    """Retain relative scientific provenance without exposing machine paths."""
    if isinstance(value, dict):
        return {k: public(v) for k, v in value.items() if not k.startswith("old_") and k not in {"old_labels", "old_scene", "old_visible_followup", "historical_B0_different_frames"}}
    if isinstance(value, list):
        return [public(v) for v in value]
    if isinstance(value, str) and re.search(r"[A-Za-z]:[\\/]|file://|/Users/|/home/", value):
        normalized = value.replace("\\", "/")
        for anchor in ("experiments/", "outputs/"):
            if anchor in normalized:
                return normalized[normalized.index(anchor):]
        return Path(normalized).name
    return value


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if re.search(r"[A-Za-z]:[\\/]|file://|/Users/|/home/", text):
        raise ValueError(f"Host path in public metadata: {path.name}")
    path.write_text(text, encoding="utf-8")


def rows(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def current_csv(source, destination):
    """Expose current values only; retain their saved precision and identifiers."""
    data = rows(source)
    keys = [k for k in data[0] if not k.startswith(("old_", "delta_", "change_"))]
    with destination.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=keys)
        writer.writeheader()
        writer.writerows({k: r[k] for k in keys} for r in data)


def load_condition(run, event, condition, copy):
    """Read one saved condition into the bilingual H/R viewer."""
    stem = f"{event['name']}-{condition}"
    baseline = read(run / "visuals" / (stem + "-baseline.json"))
    checkpoints = read(run / "visuals" / (stem + "-checkpoints.json"))
    condition_data = {"checkpoints": checkpoints["checkpoints"], "curves": {}, "baseline": baseline,
                      "first_actual_target_prompt_offset": checkpoints.get("first_actual_target_prompt_offset"),
                      "first_different_target_prompt_offset": checkpoints.get("first_different_target_prompt_offset")}
    for name in (stem + "-baseline.json", stem + "-checkpoints.json", stem + "-curves.png", stem + "-four-groups.mp4"):
        condition_data["video" if name.endswith(".mp4") else "curve" if name.endswith(".png") else name.split(stem)[-1]] = copy(run / "visuals" / name, f"hr/{run.name}/visuals/{name}")
    for method in ("A", "B"):
        condition_data["curves"][method + "-N"] = baseline[method]["curve"]
    for r in rows(run / "frame-curves.csv"):
        if r["condition"] == condition:
            condition_data["curves"].setdefault(r["group"], []).append({"frame": int(r["frame"]), "offset": int(r["offset"]), "visible": r["visible"] == "True", "mask_iou": float(r["mask_iou"]) if r["mask_iou"] else None, "correct": r["correct"] == "True", "output_present": r["output_present"] == "True"})
    for group in ("A-N", "A-H", "A-R", "B-N", "B-H", "B-R"):
        if len(condition_data["curves"][group]) != 30:
            raise ValueError("Expected one saved 30-step trajectory per group")
    return condition_data


def import_release(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    if source.name != RELEASE:
        raise ValueError("This adapter accepts the explicitly requested release only")
    final = read(source / "comparison/final-verification.json")
    gt = read(source / "original-gt-verification.json")
    if final["status"] != "passed" or gt["status"] != "passed":
        raise ValueError("Current release and original-GT checks must pass")
    plan = read(source / "baseline-plan.json")
    canonical = read(source/'baseline/dev5/summary.json')
    target = output / PREFIX
    target.mkdir(parents=True, exist_ok=True)
    files, sources, videos, batches, events, repeats = {}, {}, [], [], [], []

    def copy(src, relative):
        src, dest = Path(src), target / relative
        expected = digest(src)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.is_file() or digest(dest) != expected:
            shutil.copy2(src, dest)
        if digest(dest) != expected:
            raise ValueError(f"Website copy differs: {relative}")
        files[relative] = expected
        sources[src.relative_to(source).as_posix()] = expected
        return PREFIX + relative

    def metadata(src, relative):
        src, dest = Path(src), target / relative
        sources[src.relative_to(source).as_posix()] = digest(src)
        write_json(dest, public(read(src)))
        files[relative] = digest(dest)
        return PREFIX + relative

    seen = set()
    for job in plan:
        baseline = Path(job["new"])
        if not baseline.is_relative_to(source):
            raise ValueError("Baseline plan escapes the approved source")
        summary, verification = read(baseline / "summary.json"), read(baseline / "verification.json")
        if summary["status"] != "completed" or verification["status"] != "passed":
            raise ValueError(f"Unverified baseline: {job['label']}")
        if any(summary[k]!=canonical[k] for k in ('configuration','weights','source_files')):
            raise ValueError('Mixed baseline configuration/weights/source: '+job['label'])
        viewer, metrics = read(baseline / "viewer-data.json"), read(baseline / "metrics.json")
        if {int(v["id"]) for v in viewer["videos"]} != set(job["ids"]):
            raise ValueError("Baseline plan/viewer mismatch")
        batch = {"label": job["label"], "stage": job["stage"], "ids": job["ids"], "metrics": metrics}
        for name in ("summary.json", "metrics.json", "viewer-data.json", "verification.json", "config.json", "input-manifest.json"):
            metadata(baseline / name, "batches/" + job["label"] + "/" + name)
        if job["label"] == "dev5":
            source_summary = public(summary)
            for name, expected in summary["source_files"].items():
                if not re.fullmatch(r"[a-z_][a-z0-9_]*\.py", name) or digest(baseline / "code" / (name + ".txt")) != expected:
                    raise ValueError("Frozen baseline source fingerprint mismatch")
                copy(baseline / "code" / (name + ".txt"), "code/" + name + ".txt")
        for v in viewer["videos"]:
            vid = str(v["id"])
            if vid in seen or v["frames"] != summary["videos"][vid]["frames"]:
                raise ValueError("Duplicate video or mismatching frame count")
            seen.add(vid)
            for m in ("A0", "B0"):
                if len(v[m]) != v["frames"]:
                    raise ValueError("Frame diagnostics incomplete")
            if len(v["events"]) != v["frames"]:
                raise ValueError("SAM event log incomplete")
            for f in range(v["frames"]):
                copy(baseline / vid / "visuals" / f"{f:05d}.jpg", f"{vid}/visuals/{f:05d}.jpg")
            for name in ("comparison.mp4", "iou-curve.png"):
                copy(baseline / vid / name, f"{vid}/{name}")
            videos.append({**v, "stage": job["stage"], "batch": job["label"]})
        batches.append(batch)

    for stage in STAGES:
        review = read(source / "eligibility" / stage / "review.json")
        metadata(source / "eligibility" / stage / "review.json", f"records/{stage}-eligibility.json")
        for index, entry in enumerate(review["events"], 1):
            run = source / "hr" / f"{stage}-{index:02d}"
            summary, verification = read(run / "summary.json"), read(run / "verification.json")
            event = entry["event"]
            if summary["status"] != "completed" or verification["status"] != "passed" or summary["events"][0]["name"] != event["name"]:
                raise ValueError("Event order/branch acceptance mismatch")
            if summary['baseline_configuration']!=canonical['configuration'] or summary['weights']!=canonical['weights'] or summary['source_sha256']!=canonical['source_files']:
                raise ValueError('Mixed H/R configuration/weights/source: '+run.name)
            h=summary['configuration']
            if any(h[k]!=v for k,v in {'window':30,'report_windows':[8,20,30],'mask_iou_threshold':.5,'streak_required':3,'correction_box_min_score':.25,'correction_box_min_iou':.3,'sam_skip_next_refresh':False}.items()):
                raise ValueError('Unexpected current H/R settings: '+run.name)
            record = {"stage": stage, "job": run.name, "event": public(event), "conditions": {}}
            for name in ("summary.json", "verification.json", "events.json", "config.json", "baseline-verification.json"):
                metadata(run / name, f"hr/{run.name}/{name}")
            for name in ("scores.csv", "frame-curves.csv", "paired-differences.csv"):
                copy(run / name, f"hr/{run.name}/{name}")
                copy(run / name, f"hr/{run.name}/{name}.txt")
            for condition, allowed in event["condition_eligibility"].items():
                if not allowed:
                    continue
                record["conditions"][condition] = load_condition(run, event, condition, copy)
            events.append(record)
        repeat = source / "repeat" / f"{stage}-01" / "repeat-verification.json"
        data = read(repeat)
        if data["status"] != "passed":
            raise ValueError("Repeat acceptance failed")
        metadata(repeat, f"records/{stage}-repeat-verification.json")
        repeats.append(public(data))

    for name in ("baseline-scores.csv", "hr-pairs.csv", "hr-video-weighted.csv", "events.csv", "repeats.csv", "baseline-by-class.csv", "baseline-by-video-class.csv"):
        dest = target / "records" / name
        current_csv(source / "comparison" / name, dest)
        shutil.copy2(dest, dest.with_name(name + '.txt'))
        sources[f"comparison/{name}"] = digest(source / "comparison" / name)
        files["records/" + name] = digest(dest)
        files["records/" + name + '.txt'] = digest(dest.with_name(name + '.txt'))
    metadata(source / "comparison/final-verification.json", "records/final-verification.json")
    metadata(source / "original-gt-verification.json", "records/original-gt-verification.json")
    aggregates = [{k.removeprefix("new_"): v for k, v in r.items() if k.startswith("new_") or k in {"scope", "videos", "model"}} for r in rows(source / "comparison/baseline-scores.csv")]
    manifest = {"schema": 1, "run": RELEASE, "date": "2026-11-29", "prefix": PREFIX, "summary": source_summary,
                "batches": batches, "viewer": {"videos": videos}, "events": events, "baseline_aggregates": aggregates,
                "verification": public(final), "original_gt_verification": public(gt), "repeats": repeats,
                "files": files, "scientific_sources": sources, "unmeasured": ["YOLO box/mask AP50:95", "end-to-end FPS", "full peak GPU memory", "single-correction/reinitialization cost"]}
    if len(videos) != 123 or sum(v["frames"] for v in videos) != 4946 or len(events) != 37 or sum(len(e["conditions"]) for e in events) != 73:
        raise ValueError("Release coverage differs from accepted totals")
    validation = next(b for b in batches if b["label"] == "validation")
    evaluation = next(b for b in batches if b["label"] == "evaluation")
    if round(validation["metrics"]["B0"]["macro"]["HOTA"] * 100, 2) != 55.53 or round(evaluation["metrics"]["B0"]["macro"]["HOTA"] * 100, 2) != 62.84:
        raise ValueError("Requested baseline spot checks failed")
    cat = next(e for e in events if e["stage"] == "validation" and e["event"]["video_id"] == 2783 and e["event"]["gt_id"] == 1)
    if any(cat["conditions"][c]["checkpoints"]["B-" + g]["30"]["correct_visible_steps"] != 30 for c in cat["conditions"] for g in ("N", "H", "R")):
        raise ValueError("Requested validation cat N/H/R check failed")
    write_json(output / MARKER, manifest)
    return manifest


def import_supplement(source, output):
    """Import the separately approved, completed measurements as saved evidence."""
    source,output=Path(source).resolve(),Path(output).resolve()
    if source.name!=SUPPLEMENT:
        raise ValueError('Unexpected supplement release')
    verification=read(source/'verification.json')
    if verification['status']!='passed':
        raise ValueError('Supplement acceptance must pass')
    for name,expected in verification['artifact_sha256'].items():
        if digest(source/name)!=expected:
            raise ValueError('Supplement artifact mismatch: '+name)
    for name,expected in verification['source_sha256'].items():
        if digest(source/'code'/(name+'.txt'))!=expected:
            raise ValueError('Supplement source mismatch: '+name)
    data=read(source/'website-data.json')
    if data['ap']['images']!=1425 or len(data['formal_passes'])!=6 or len(data['correction_conditions'])!=48:
        raise ValueError('Supplement scope differs')
    prefix=f'current-results/{SUPPLEMENT}/'
    files={}
    for name in [*verification['artifact_sha256'],'verification.json','SUPPLEMENT_RESULTS_ZH.md',*('code/'+n+'.txt' for n in verification['source_sha256'])]:
        dest=output/prefix/name
        dest.parent.mkdir(parents=True,exist_ok=True)
        raw=(source/name).read_bytes()
        if name.endswith('.json'):
            write_json(dest,public(read(source/name)))
        else:
            dest.write_bytes(raw)
        if name.endswith(('.csv','.md')):
            alias=dest.with_name(dest.name+'.txt')
            shutil.copy2(dest,alias)
            files[prefix+name+'.txt']=digest(alias)
        files[prefix+name]=digest(dest)
    manifest=read(output/MARKER)
    manifest['supplement']={'run':SUPPLEMENT,'prefix':prefix,'data':data,'verification':verification,'files':files,'scientific_sources':{**verification['artifact_sha256'],'verification.json':digest(source/'verification.json'),'SUPPLEMENT_RESULTS_ZH.md':digest(source/'SUPPLEMENT_RESULTS_ZH.md')}}
    manifest['unmeasured']=[]
    write_json(output/MARKER,manifest)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "experiments/runs" / RELEASE)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--render-only", action="store_true")
    args = parser.parse_args()
    if not args.render_only:
        import_release(args.source, args.output)
    supplement=args.source.parent/SUPPLEMENT
    if supplement.is_dir():
        import_supplement(supplement,args.output)
    from .replication_site import import_replication, REPLICATION
    replication = args.source.parent / REPLICATION
    if not args.render_only and replication.is_dir():
        import_replication(replication, args.output)
    from .current_site import write_site
    write_site(args.output)
    print(f"Rendered current local release: {args.output}")


if __name__ == "__main__":
    main()
