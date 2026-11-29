"""Chinese review entry point for the verified current-protocol supplements."""
import statistics
from .shared import OUT, read

def table(header,vals):
    def row(values):
        return "| "+" | ".join(map(str,values))+" |"
    return "\n".join([row(header), row(["---"]*len(header)),*[row(r) for r in vals]])

def main():
    assert read(OUT/"verification.json")["status"]=="passed"
    data=read(OUT/"website-data.json")
    ap=data["ap"]["metrics"]
    m=data["performance"]
    fps=table(["系统","第 1 遍 FPS","第 2 遍 FPS","第 3 遍 FPS","中位 FPS","每遍检测次数","峰值 allocated / reserved（MiB）"],
              [[{"A0":"ByteTrack","B0":"SAM"}[key],
                *[f'{p["fps"]:.2f}' for p in data["formal_passes"] if p["system"]==key],
                f'{m[key]["median_fps"]:.2f}',m[key]["calls_per_pass"],
                f'{m[key]["max_peak_allocated_mib"]:.1f} / {m[key]["max_peak_reserved_mib"]:.1f}'] for key in ("A0","B0")])
    corr=table(["分支","纠正操作 ms","整个纠正步 ms","首个后续步 ms"],[[g,*[f'{obs[k]:.3f}' for k in ("correction_ms","t0_step_ms","next_step_ms")]] for g,obs in data["correction_milliseconds"].items()])
    paired=table(["模型","配对数","纠正操作 R−H（ms）","首个后续步 R−H（ms）"],[
        [g,12,*[f'{statistics.median(p["R_minus_H_"+k] for p in data["paired_costs"] if p["model"]==key):+.3f}' for k in ("correction_ms","next_step_ms")]]
        for key,g in (("A","ByteTrack"),("B","SAM"))])
    categories={"person":"人","dog":"狗","cat":"猫","horse":"马","car":"汽车"}
    cls=table(["类别","框 AP50:95（%）","mask AP50:95（%）"],[[name,*[f'{ap[k]["per_class_AP"][c]*100:.2f}' for k in ("bbox","segm")]] for c,name in categories.items()])
    scores=table(["独立指标","AP50:95（%）","AP50（%）","AP75（%）"],[[name,*[f'{ap[k][field]*100:.2f}' for field in ("AP","AP50","AP75")]] for k,name in (("bbox","框"),("segm","mask"))])
    write=f"""# 30 步版实验补测结果

2026-11-29，三项补测按顺序在本地 NVIDIA GeForce RTX 3080 上完成。完整系统与纠正计时均使用已验收的 30 步生命周期和各模型的原生观测机制。数据沿用既有保留集。[网站用新版数据](website-data.json) · [总核验与文件指纹](verification.json)

## 独立 YOLO 检测与实例分割

YOLO11s-seg 在 40 段视频的 1,425 个导出步上独立推理。五类共 {data["ap"]["ground_truth_instances"]:,} 个可见实例步，含 {data["ap"]["negative_images"]} 张无目标图像。AP 专用推理采用 FP32、单帧、imgsz 640、conf 0.001、NMS IoU 0.7 与每图最多 300 个输出。跟踪用观测继续采用 conf 0.1。用官方 COCOeval 对框及原分辨率二值 mask 评分，主指标用十个 IoU 阈值、101 个召回采样点、全部面积和 maxDets 100。

{scores}

{cls}

GT 的逐实例面积、类别和可见性已与冻结清单核对。从保存的低阈值预测与 RLE GT 重算，两个任务的 COCO 汇总、precision、recall 和 score 数组均逐项一致。[完整 AP 数据](ap/results.json) · [精确率–召回率曲线](ap/pr-curves.png) · [曲线数值](ap/pr-curves.csv)

## 两套系统的端到端成本

先用实时观测对两套系统各重放 40 段。所有被取用的检测、类别、分数、框、二值 mask、指定 ID 和生命周期日志均与新版基线一致。随后 A、B 各做三遍完整计时，每遍初始化各视频状态。A 每步运行 YOLO，B 只在原生五步周期到点时运行 YOLO。B 仍使用 BF16 SAM、CPU 卸载同步保护和 2981 视频原有的 64 目标容量。

{fps}

FPS 单位为导出步/秒。每遍取 1,425 除以该遍逐视频同步耗时之和，再取三遍中位数。计时包含 PNG 解码、原生预处理、在线检测、关联或 SAM 传播、mask 和 ID 输出，模型载入、核验及写盘在计时之外。峰值列取三次正式运行各自峰值中的最大值。allocated/reserved 是 PyTorch 分配器统计，另存各遍模型驻留用量和设备驱动快照。本机同时承担 Windows 桌面显示。[逐遍速度与显存](system-cost/results.json) · [逐视频耗时和调用次数](system-cost/per-video.csv) · [等价核验](system-cost/equivalence.json)

## 纠正与重置开销

在保留集六个原事件上复用原 ID、原 t0、两种纠正框及四个分支。48 个条件各有一次预热和三次正式测量，共 144 次正式操作。每次都从相同前史重新克隆。前史指纹、两步预测、原 ID、分支状态和实际提示已核对。下表先取每个条件三次耗时的中位数，再对每组的 12 个条件中位数取中位数。

{corr}

A 的纠正从将纠正框转换为测量值开始，覆盖 KF 更新或初始化、生命周期记录和原 ID 重新挂接。B 从执行纠正或清理历史前开始，覆盖提示提交及记忆预处理，若该步正常安排了其他目标提示，其共同工作计入。SAM 用 GPU 同步边界，ByteTrack 用 CPU 墙钟。整步耗时还包含正常跟踪工作。首个后续步独立计时。局部计时使用缓存检测，克隆、GT、构造纠正框、证据哈希与核验在正式时间之外。

下表先在同一事件、同一来源内取 R 条件中位数减 H 条件中位数，再汇总这 12 个配对。正值表示该段操作重置耗时更长。

{paired}

这些数值描述六个已见事件在该设备上的开销。每个条件只有三次正式读数，小差值应结合原始记录解读。[192 次操作记录（含预热）](correction-cost/raw.csv) · [48 个条件中位数](correction-cost/condition-medians.csv) · [24 个配对差](correction-cost/paired-costs.csv)
"""
    (OUT/"SUPPLEMENT_RESULTS_ZH.md").write_text(write,encoding="utf-8")
if __name__=="__main__":
    main()

