# H/R 增量复核 · 纠正框与时间记录

本次相对于上一版 30 步实现，仅修改纠正候选的取值来源、事件记录、报告和对应测试。[本次逐行差异](CORRECTION_TIMING_REVIEW.diff)覆盖四个代码文件及一个测试文件。

| 复核项 | 实现与输出 |
|---|---|
| 纠正框 | 对齐版事件配置明确写入 correction_box_min_score=0.25、correction_box_min_iou=0.30。事件核验与纠正执行共用同一选择函数。按同类、两个阈值均含等号筛选，依次按 box IoU、score 择优，完全相同沿用缓存顺序。准入规则仅用于 t0 的实验用 YOLO 纠正框。 |
| 纠正前历史 | review.json 和 events.json 中的 pre_correction_history 按 A0/B0 及各自固定原 ID 记录锚定步、最后一次实际获配观测步和二者距 t0 的步数。ByteTrack 读取轨迹时钟，SAM 读取发现/刷新动作。空值表示缺少对应记录。labels_through_pre_correction 截至 t0−1，原 new_labels 属于未纠正基线截至 t0 的标签。 |
| 纠正后刷新 | sam_refresh_interval_steps 记录 SAM 的原周期；next_scheduled_refresh_offset 为 t0 到下一计划刷新步的距离，取值 1 至 5。每个事件与框来源的 checkpoints.json 另列 first_actual_target_prompt_offset，分别给出 B-H、B-R 首次实际收到后续目标框的距离。窗口内未收到记 null。各文件实际按“事件名-来源-checkpoints.json”命名。 |
| 实验范围 | 沿用七组既有事件、原 t0、原框来源、前史资格和 30 步窗口。ByteTrack 低分关联和 SAM 原生刷新逻辑沿用上一版。新增时间字段仅用于描述。 |

### 已核验

- 禁用 CUDA 后运行 experiments/tests，141 项全部通过。测试覆盖等号边界、同分同 IoU 的选择顺序、SAM 自身门槛提高时的纠正框选择、分叉前观测截止点、同一/不同实际刷新步及窗口内无提示。
- 只读核对七批共 37 个旧事件条目。用保存的 t0 参考框和 YOLO 候选重新调用选择函数。36 个双来源事件的坐标、分数及检测索引完全复现；1 个单参考框事件仍无合格 YOLO 候选。37 个参考条件对应的预留检测索引也与存档一致（包括空值）。
- 当前证据来自普通测试及已保存记录。新 30 步基线下的事件资格、预测和恢复结果须待代码复核通过后在本地 RTX 3080 上核验。

[事件配置与资格记录](../../tracking_lab/aligned_events.py) · [纠正框选择与前史](../../tracking_lab/recovery_events.py) · [预检查](../../tracking_lab/selection_preflight.py) · [H/R 提示与窗口报告](../../tracking_lab/recovery_report.py) · [普通测试](../../tests/test_aligned_lifecycle.py)
