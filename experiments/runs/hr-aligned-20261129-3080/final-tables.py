"""Stage summaries: first average events within video, then weight videos equally."""
import csv
from collections import defaultdict
from pathlib import Path
from statistics import mean
dest=Path(__file__).resolve().parent/"comparison"
def rows(name):
    with (dest/name).open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))
def write(name, table):
    with (dest/name).open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(table[0]));w.writeheader();w.writerows(table)
pairs=rows("hr-pairs.csv"); groups=defaultdict(list)
for r in pairs:
    for population in ("all_eligible",r["new_t0_label"]):
        groups[(r["stage"],r["model"],r["box"],r["window"],population)].append(r)
table=[]
for (stage,model,box,window,pop),rr in groups.items():
    by_video=defaultdict(list)
    assert len(rr)==len({(r["video"],r["gt_id"],r["t0"]) for r in rr})
    for r in rr:by_video[r["video"]].append(r)
    line=dict(stage=stage,model=model,box=box,window=window,stratum_by_new_native_label=pop,
              distinct_videos=len(by_video),event_count=len(rr))
    for metric in ("correct_visible_steps","correct_visible_fraction","mean_visible_mask_iou"):
        for version in ("old","new"):
            for branch in "NHR":
                column=f"{version}_{branch}_{metric}"
                line[column]=mean(mean(float(r[column]) for r in sub) for sub in by_video.values())
            values=[mean(float(r[f"{version}_R_minus_H_{metric}"]) for r in sub) for sub in by_video.values()]
            line[f"{version}_R_minus_H_{metric}"]=mean(values)
        line["change_R_minus_H_"+metric]=line["new_R_minus_H_"+metric]-line["old_R_minus_H_"+metric]
    table.append(line)
write("hr-video-weighted.csv",table)
