# 30 步协议的实验结果

本版本在本地 RTX 3080 上完成。123 段视频共 4,946 个导出步，得到 246 条自动基线预测。按原坐标核验的 37 个纠正事件覆盖 34 段视频，共有 292 条 H/R 主分支。另起进程重复的 24 条分支在 ID、分数、框、二值 mask、状态日志与恢复评分上逐项一致。[总核验](tracking/final-verification.json) · [原始 GT 核验](tracking/original-gt-verification.json)

| 40 段划分 | 系统 | HOTA（%） | IDF1（%） |
| --- | --- | ---: | ---: |
| 验证 | YOLO + ByteTrack | 43.55 | 52.32 |
| 验证 | 周期 YOLO + SAM | 55.53 | 63.76 |
| 保留 | YOLO + ByteTrack | 63.23 | 74.40 |
| 保留 | 周期 YOLO + SAM | 62.84 | 71.09 |

## 基线和恢复

- [五批基线汇总](tracking/baseline-scores.csv)、[逐类](tracking/baseline-by-class.csv)、[逐视频逐类](tracking/baseline-by-video-class.csv)和[批次视频清单](tracking/baseline-batches.json)。质量指标按百分数表示，TP、FP、FN 和 IDSW 为计数。
- [事件坐标、纠正框、原 ID 和前史](tracking/eligibility.json)、[全部 N/H/R 的 8、20、30 步评分](tracking/hr-pairs.csv)、[逐步曲线](tracking/hr-curves.csv)和[按视频等权的分层汇总](tracking/hr-video-weighted.csv)。N 为未纠正基线，H 和 R 分别在获得同一纠正框后保留、重置目标历史。纠正步排除在窗口外，可见时原 ID 的 mask IoU ≥ 0.5 计为正确，连续三步正确确认恢复。表中 `new_` 表示本版本读数。
- [逐事件核验](tracking/event-verification.json)和[重复性核验](tracking/repeats.csv)。同一视频的多个事件、两个框来源和同一条预测的多个观察窗口共享数据。保留集已看过，本次沿用其原事件坐标做配对复分析。

## AP、速度与纠正开销

保留集 40 段、1,425 个导出步上，独立 YOLO 的框／mask AP50:95 为 69.89%／59.84%。三遍正式运行的中位速度为 ByteTrack 71.92、SAM 5.62 个导出步/秒。六个保留事件的 48 个纠正条件各有一次预热和三次正式计时。[完整读数、单位和计时边界](supplement/SUPPLEMENT_RESULTS_ZH.md) · [网站用数据](supplement/website-data.json) · [补测核验](supplement/verification.json)

## 来源与复核

跟踪结果来自 `experiments/runs/hr-aligned-20261129-3080`，补测来自 `experiments/runs/supplement-aligned-20261129-3080`。跟踪汇总保留当前协议列，逐步曲线取自已核验的六组输出。补测文件保留核验时的原字节。[结果文件 SHA-256 清单](SHA256.json)

实验实现位于 [tracking_lab](../../tracking_lab) 和 [supplement](../../supplement)，[本批次执行脚本](../../runs/hr-aligned-20261129-3080/launch.py)以 experiments 为工作目录。补测运行于项目固定的 CUDA 环境，COCO 评分使用 pycocotools 2.0.11。复跑需要本地冻结输入、权重、检测缓存和清单引用的已有批次。
