"""Build the Chinese review from verified saved tables. All metrics use the frozen coordinate set."""
import csv
import json
from pathlib import Path
from itertools import groupby
from collections import Counter

dest = Path(__file__).resolve().parent/"comparison"
def rows(name):
    with (dest/(name+".csv")).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))
def read(path):
    return json.loads(path.read_text(encoding="utf-8"))
def table(head, data):
    def line(values):
        return "| "+" | ".join(map(str,values))+" |"
    return "\n".join([line(head),line(["---"]*len(head)),*[line(r) for r in data]])
def arrow(a,b,fmt=""):
    return f"{a:{fmt}} → {b:{fmt}}"
def transition(r,k):
    return arrow(float(r["old_"+k]),float(r["new_"+k]),".2f")

scope_names={"dev5":"开发五段","candidate":"开发候选","reserve":"开发备用","validation":"验证","evaluation":"保留"}
cohorts={"rider_cat":"骑手及猫","independent":"独立开发","natural":"自然失败主清单","reserve":"自然失败备用","reference":"单参考框","validation":"验证","evaluation":"保留"}
stages={"development":"开发","validation":"验证","evaluation":"保留"}
models={"A":"ByteTrack","B":"SAM","A0":"ByteTrack","B0":"SAM"}
box_names={"yolo":"YOLO","reference":"参考框"}
audit=read(dest/"final-verification.json")
gt=read(dest.parent/"original-gt-verification.json")
assert audit["status"]==gt["status"]=="passed"
ss=audit["stages"]
tot=audit["totals"]
baselines=rows("baseline-scores")
events=rows("events")
hr=[r for r in rows("hr-pairs") if r["window"]=="30"]
repeats=rows("repeats")
changes=[r for r in hr if int(r["delta_R_minus_H_correct_visible_steps"])!=0]
fullchange=sum(any(r[f"old_{x}_correct_visible_steps"]!=r[f"new_{x}_correct_visible_steps"] for x in "NHR") for r in hr)
iouchange=sum(abs(float(r["delta_R_minus_H_mean_visible_mask_iou"]))>1e-9 for r in hr)
tgt_prompts=[r for stage in stages for r in rows(stage+"-sam-prompt-pairs")]
prefix=[r for stage in stages for r in rows(stage+"-prefix-comparison")]
diagnostics=[r for stage in stages for r in rows(stage+"-branch-diagnostics")]
timeouts=rows("sam-prompt-retirement")
evaluation_prompt_pairs=[r for r in timeouts if r["stage"]=="evaluation" and r["branch"]=="B-H"]
assert all(r["old_prompt_box_schedule_available"]=="True" for r in evaluation_prompt_pairs)
eval_old_forks=sum(bool(r["old_first_different_H_R_prompt_offset"]) for r in evaluation_prompt_pairs)
eval_new_forks=sum(bool(r["new_first_different_H_R_prompt_offset"]) for r in evaluation_prompt_pairs)
changed_baselines=rows("baseline-prediction-changes")
failures=Counter((r["stage"],r["model"]) for r in prefix if r["new_t0_label"]=="persistent_failure")
base_stats={m:[r for r in changed_baselines if r["model"]==m and int(r["changed_steps"])] for m in ("A0","B0")}
base_table=table(["既有批次","模型","HOTA 旧 → 新","IDF1 旧 → 新","ΔFP","ΔFN","ΔIDSW"],[
    [scope_names[r["scope"]]+" "+r["videos"],models[r["model"]],transition(r,"HOTA"),transition(r,"IDF1"),
     *[f'{int(r["delta_"+k]):+d}'.replace("+0","0") for k in ("FP","FN","IDSW")]] for r in baselines])
stage_table=[]
for cohort,group in groupby(events,lambda r:r["cohort"]):
    members=list(group)
    stage_table.append([cohorts[cohort],len(members),sum(x["eligible"]=="True" for x in members),len({x["video"] for x in members}),
                        sum(x["yolo_eligible"]=="True" for x in members),sum(x["reference_eligible"]=="True" for x in members),sum(int(x["verified_branches"]) for x in members)])
weighted=rows("hr-video-weighted")
group_table=[]
for st in stages:
    for box in box_names:
        for m in "AB":
            rr={r["window"]:r for r in weighted if r["stage"]==st and r["model"]==m and r["box"]==box and r["stratum_by_new_native_label"]=="all_eligible"}
            group_table.append([stages[st],models[m],box_names[box],rr["30"]["distinct_videos"],
                *[transition(rr[str(w)],"R_minus_H_correct_visible_steps") for w in (8,20,30)]])
effectrows=[]
for r in changes:
    effectrows.append([stages[r["stage"]],r["event"],models[r["model"]],box_names[r["box"]],
        *[" / ".join(r[f"{v}_{x}_correct_visible_steps"] for x in "NHR") for v in ("old","new")],
        arrow(int(r["old_R_minus_H_correct_visible_steps"]),int(r["new_R_minus_H_correct_visible_steps"]))])
def pair(stage,vid,g,m,box):
    return next(r for r in hr if (r["stage"],r["video"],r["gt_id"],r["model"],r["box"])==(stage,str(vid),str(g),m,box))
examples=[
    ("development",2689,2,"B","yolo","猫，旧版在 +16 超时，新版在 +25 收到后续目标提示"),
    ("development",2718,1,"B","yolo","骑手，在两分支目标提示相同的情况下重置有收益"),
    ("validation",2783,1,"B","yolo","新基线无需纠正也能跟对 30 步，H−N 从 +26 变为 0"),
    ("validation",2939,2,"B","yolo","SAM 的持续失败事件，重置能增加正确步数"),
    ("validation",2959,3,"B","yolo","同一事件 YOLO 框下，重置丢失正确跟随"),
    ("validation",2959,3,"B","reference","改看该事件原有的参考框条件，两分支都维持"),
    ("evaluation",2896,1,"A","yolo","保留集唯一的 ByteTrack 持续失败事件"),
    ("evaluation",2695,1,"A","yolo","稳定目标，原 ID 后续关联对纠正来源与历史处理敏感"),
    ("evaluation",2695,1,"A","reference","同一稳定目标的参考框条件")]
ex_table=[]
for st,v,g,m,b,note in examples:
    r=pair(st,v,g,m,b)
    ex_table.append([f"{stages[st]} {v}/GT{g}",models[m],box_names[b],*[" / ".join(r[f"{ver}_{h}_correct_visible_steps"] for h in "NHR") for ver in ("old","new")],note])
repeat_table=table(["阶段","重复事件","分支","逐步比较","实例 mask","结果"],
    [[stages[r["stage"]],r["event"],r["branches"],r["saved_branch_frames"],r["masks_compared"],"完全一致"] for r in repeats])
ctx_table=table(["阶段","A 持续失败事件","B 持续失败事件","H/R 目标提示有分叉的 SAM 配对","比较的 SAM 配对"],[
    [stages[s],failures[(s,"A0")],failures[(s,"B0")],
     sum(r["stage"]==s and bool(r["first_different_target_prompt_offset"]) for r in tgt_prompts),sum(r["stage"]==s for r in tgt_prompts)]
    for s in stages])
failure_table=[]
for stage in stages:
    for model in "AB":
        cells=[]
        for box in ("yolo","reference"):
            r=next((r for r in weighted if (r["stage"],r["model"],r["box"],r["window"],r["stratum_by_new_native_label"])==(stage,model,box,"30","persistent_failure")),None)
            if r:
                means=" / ".join(f'{float(r[f"new_{h}_correct_visible_steps"]):.2f}' for h in "NHR")
                cells.append(f'{means}（{r["distinct_videos"]} 段）')
            else:
                cells.append("无合格视频")
        failure_table.append([stages[stage],models[model],*cells])
prefix_changes=sum(r["old_reconstructed_label"]!=r["new_t0_label"] for r in prefix)
nbranch=sum(v["main_branches"] for v in ss.values())
count_low=sum(int(r.get("target_matched_native_low_confidence") or 0) for r in diagnostics)
def link_stage(s,kind):
    return f"[{stages[s]}]({s}-{kind}.csv)"
def stage_links(kind):
    return "、".join(link_stage(s,kind) for s in stages)
text=f"""# 30 步生命周期对齐后，基线与 H/R 的新旧差异

2026-11-29，本地 NVIDIA GeForce RTX 3080。123 段视频的 246 条基线已用原 GT 重新评分。{len(events)} 个原事件坐标全部通过资格复核，覆盖 {tot['distinct_event_videos']} 段不同视频。{nbranch} 条主分支及另起进程的 24 条重复分支通过核验。旧批次与新批次的对应路径见[基线映射](baseline-coverage.csv)，验收计数见[总核验记录](final-verification.json)。

**主要结论。** 生命周期对齐改变了 SAM 完整系统在两个 40 段划分上的表现，验证集 HOTA 上升 4.21 个百分点，已看过的保留集下降 2.54 个百分点。H/R 的主要个案结论多数保留。在 {len(hr)} 个同事件、同模型、同来源的配对里，{len(hr)-len(changes)} 个配对的 30 步 R−H 正确步数与旧版相同。未纠正基线也会随失联期限改变，例如验证猫 2783 的 SAM，旧版 H 比 N 多跟对 26 步，新版两者都跟对 30 步。

## 完整系统基线

A0 为 YOLO11s-seg + ByteTrack，B0 为周期 YOLO 框提示 + SAM2.1 Hiera Tiny。HOTA 和 IDF1 以百分数显示，计数差取新减旧。各批次在类内合并视频后再做类别宏平均。

{base_table}

验证集 SAM 的 AssA 从 68.40 到 78.68，DetA 从 39.75 到 39.95。猫类 HOTA 增加 21.04 个百分点，对五类宏平均的上升贡献最大。保留集五类 HOTA 均下降，AssA 从 83.30 到 83.33，DetA 从 52.79 到 49.00。两个划分都出现更多假阳性和更少漏检。保留集新版 ByteTrack 的 HOTA 和 IDF1 均高于 SAM，旧版这两项都是 SAM 略高。验证集的排序保持。

逐 ID 比较了类别、分数、框和解码后的二值 mask。ByteTrack 仅在开发备用视频 2816 和 2923 的合计 {sum(int(r['changed_steps']) for r in base_stats['A0'])} 步出现预测变化。SAM 在 {len(base_stats['B0'])} 段视频的合计 {sum(int(r['changed_steps']) for r in base_stats['B0']):,} 步出现变化。完整数据见[批次八项指标](baseline-scores.csv)、[逐类评分](baseline-by-class.csv)、[逐视频逐类评分](baseline-by-video-class.csv)和[逐视频预测差异](baseline-prediction-changes.csv)。

## 原事件资格与配对结果

按既有视频、GT ID 和 t0 检查前史、当步目标状态、原纠正来源，以及规定的后续可见性。36 个事件有两种来源，开发视频 2920 的单参考框事件仅有参考来源。已执行来源的 t0 纠正框、分数及检测索引与旧记录逐项一致。开发阶段有三段视频各贡献了不同目标的两个事件，整个开发阶段共 22 段事件视频。

{table(["既有队列","原坐标","合格","不同视频","YOLO 条件","参考框条件","主分支"],stage_table)}

用旧基线按同一规则重建各模型截至 t0 的标签，与新基线比较，{len(prefix)} 条模型记录中有 {prefix_changes} 条标签发生变化。早期开发文件缺少原三步标签的记录在表中留空，另列从旧预测重建的标签及当步 IoU。见[资格与两种前史长度](events.csv)、逐阶段前史对照（{stage_links("prefix-comparison")}）。

**指标读法。** N 是未纠正基线，H 是同一原 ID 收到一次纠正并保留历史，R 是收到相同纠正并重置该目标历史。8/20/30 步排除 t0。目标可见时，原 ID 的 mask IoU ≥ 0.5 计一步正确，缺失计零，连续三步正确确认恢复。不可见步打断连续成功，另记误输出。R−H 为正表示重置多跟对了目标。H−N 包含纠正框和时钟续期的合计影响。

### 哪些配对变了

以下列出 30 步 R−H 正确步数改变的全部配对。在 {fullchange} 个配对中，N、H、R 至少一项的绝对正确步数有变化。另有 {iouchange} 个配对的新旧 R−H 平均可见 mask IoU 差值变化超过 1×10⁻⁹。步数持平时，仍可从 IoU、首次确认和复发看到质量差异。[全部事件图](hr-old-new-30.png) · [逐事件、模型、来源、窗口及完整评分](hr-pairs.csv)

{table(["阶段","事件","模型","框来源","旧 N / H / R","新 N / H / R","R−H 旧 → 新"],effectrows)}

### 对原研究结论有影响的个案

{table(["事件","模型","框来源","旧 N / H / R","新 N / H / R","30 步读数的含义"],ex_table)}

开发 2822/GT4 的 SAM 在 YOLO 框下，H 与 R 首次收到不同后续目标提示是在 +16。前 15 步 R 已少对 5 步，从 +16 至 +30 又少对 8 步。骑手 2718 两种框来源在各自 H/R 配对内的实际后续目标提示都相同，R 均多对 22 步。验证 2959/GT3 的 SAM 在 YOLO 条件下，新版 R 的原 ID 能留到窗口末尾，但正确步数仍为零。延长存活既可能让正确目标等到刷新，也可能延续错误分割。[SAM 目标获配与退场新旧记录](sam-prompt-retirement.csv)

### 按视频先汇总的 R−H

同一视频、模型、来源、窗口内先平均事件，再让各视频等权。下表是每段视频平均多跟对几步。开发队列包含部分可见窗口，正确比例使用实际可见步作分母。逐标签、N/H/R 原值、平均可见 IoU 与正确比例见[分层汇总](hr-video-weighted.csv)。

{table(["阶段","模型","框来源","视频数","8 步 旧 → 新","20 步 旧 → 新","30 步 旧 → 新"],group_table)}

只取各模型在新基线截至 t0 已持续失败的目标，30 步内固定原 ID 的平均正确步数如下。在验证集，3 段 ByteTrack 持续失败视频的 H 和 R 在各自框来源内正确步数都相同。保留集单个 ByteTrack 失败样本上，保留历史跟对 19 步，重置只跟对 1 步。两个来源共享同一目标。

{table(["阶段","模型","YOLO 框，新 N / H / R","参考框，新 N / H / R"],failure_table)}

## 模型机制与证据边界

从视频首步开始，最后一次实际获配观测或纠正后的第 30 步仍可参与关联，第 31 步开始时超时。ByteTrack 每步自主竞争高低分候选，在这批主分支中实际记录到指定原 ID 在低分阶段成功获配 {count_low} 次，包含同视频不同分支中的重复观测。SAM 继续每五步发现或刷新，其间传播 mask。纠正用 YOLO 框独立采用同类、score ≥ 0.25、与当步 GT 外接框 IoU ≥ 0.30。前史止于 t0−1，资格前缀另标至未纠正基线的 t0。每个事件同时记录锚定距 t0、最近实际观测距 t0，以及到下一计划刷新和实际目标提示的步数。[确认协议](../../../../docs/HR_CONTROL_DESIGN_ZH.md)

{ctx_table}

上表“持续失败”按未纠正基线截至 t0 的原 ID 轨迹判定。同一事件可在两个模型中分别标注。SAM 在每个分支按自身预测路由原生后续提示，GT 仅在 t0 辅助纠正及离线资格、诊断、评分中使用。30 步 R−H 是包含后续关联和刷新在内的闭环效果。目标提示相同的个案能检验相同提示下出现的结果差异。事后按提示是否分叉分组，无法识别对全体事件强制相同提示时的直接效应。逐配对提示与首次分叉前后步数见 {stage_links("sam-prompt-pairs")}。

旧保留集的 {len(evaluation_prompt_pairs)} 个 SAM 配对中，有 {eval_old_forks} 个在窗口内收到不同后续目标提示，新版有 {eval_new_forks} 个。视频 2695/GT1 的 YOLO 条件从 +15 起出现提示分叉，尽管 H/R 都跟对 30 步，平均 IoU 分别为 0.765 和 0.657。参考框条件的后续目标提示仍全程相同。早期骑手和猫的旧日志只记录获配动作，表内将其逐框比较标为缺失。

窗口内，SAM 指定目标超时退场的分支数从 {sum(bool(r['old_timeout_offset']) for r in timeouts)} 降到 {sum(bool(r['new_timeout_offset']) for r in timeouts)}。新版在 t0 续期一次，30 步观察窗刚好截止于最早允许超时的前一步。逐分支诊断分别列出正确检测缺失、最佳正确检测对原 ID 的代价超限或未进入匹配、其他 ID 输出正确 mask、活跃目标的错误 mask、无输出及退场。这些诊断计数可以重叠。“其他 ID 正确”描述观察结果，竞争归因还需核对当步的分配矩阵。见 {stage_links("branch-diagnostics")}。

验证与保留数据均已看过，本次用原事件做配对复分析。保留集 {failures[('evaluation','A0')]} 个 ByteTrack 持续失败事件，{failures[('evaluation','B0')]} 个 SAM 持续失败事件。保留集的 SAM 记录可回答稳定目标维持，缺少估计其持续失败恢复效应的样本。多窗口、两个框来源和重复运行共享视频和前史，不增加独立样本数。

## GT、重放与重复性

直接读取原始归档的 segmentation 数组并与导出 GT 逐像素核对。123 段共 4,946 个 RGB 步、389 个目标通道、15,453 个通道×步；12,717 个实例步可见。原始归档 SHA-256 为 `{gt['archive_sha256']}`。类别、ID、面积和原冻结输入清单均已核对。本次额外重算检测器 {tot['detector_cache_steps_recomputed']} 步。[原始 GT 核验](../original-gt-verification.json)

所有基线重评分均通过逐视频、类别及阈值复算。所有主 H/R 核验了前缀、同框纠正一次、指定原 ID、重置审计及独立重评分。各阶段按原顺序取首个合格双来源事件，另起进程，核对 ID、类别、分数、框、二值 mask、前史指纹、状态与实际提示日志、恢复曲线。以下是同一台 3080 的实际重复记录。

{repeat_table}

各作业内部记录的耗时合计为基线推理及评分 {tot['baseline_inference_scoring_seconds']/60:.1f} 分钟、主 H/R {tot['hr_job_seconds']/60:.1f} 分钟、重复分支 {tot['repeat_job_seconds']/60:.1f} 分钟。单作业记录到的 PyTorch 分配显存最高为 {tot['peak_torch_allocated_mib_among_jobs']:.0f} MiB。这些计时不包括独立的渲染与核验进程。[逐次重复核验](repeats.csv)

## 本地复核入口

- [验证 40 段新基线及视频](../baseline/validation/index.html)、[保留 40 段新基线及视频](../baseline/evaluation/index.html)、[全部新旧基线路径](baseline-coverage.csv)。
- [开发 2822/GT4 的四组对照视频](../hr/development-22/visuals/N04-natural-2822-GT4-t19-yolo-four-groups.mp4)、[验证 2783 的四组对照视频](../hr/validation-01/visuals/VH01-validation-2783-GT1-t21-yolo-four-groups.mp4)、[每个事件的新预测、曲线与视频](../hr)。
- [旧证据汇总](../../../reviews/final-evidence-20261123/FINAL_EVIDENCE_ZH.txt)、[本次总核验](final-verification.json)、[开发资格](../eligibility/development/review.json)、[验证资格](../eligibility/validation/review.json)、[保留资格](../eligibility/evaluation/review.json)。
"""
(dest/"NEW_VS_OLD_ZH.md").write_text(text,encoding="utf-8")

