# N05 修复排课冲突

- 节点 ID　`course_scheduling.CourseSchedulingRepairNode`
- 分类　`optimization.algorithm`
- [端口声明](../../../../nodes/course_scheduling/course_scheduling_repair_node.json) · [节点实现](../../../../nodes/course_scheduling/course_scheduling_repair.py)

相关知识　[资源占用与冲突计数](../../../topics/course_scheduling/03_资源占用与冲突计数.md) · [冲突修复与不可行性诊断](../../../topics/course_scheduling/05_冲突修复与不可行性诊断.md)

## 功能说明

[RepairEngine.repair](../../../../src/course_scheduling/repair_engine.py) 将单元编码展开为课次安排，先处理有关联的冲突，再尝试逐个移动剩余冲突课次。最终保留可复查的日期、起点和冲突证据。

## 输入

| 端口 | 声明类型 | 要求 |
| --- | --- | --- |
| `scheduling` | `any` | N04 本次创建的 `TimetableV3` |
| `optimal_sol` | `tensor` | 同一次求解的长度 U 的编码，无种群维度 |

`run` 使用关键字参数。不需要 `optimal_val`。仅凭向量长度相同无法判断课程顺序一致，切勿跨任务复用编码。

## 修复过程

1. **建立基线。** 解码并展开，计算五类原始冲突计数。按单课次违规（全局、固定课）、成对冲突（教师、班级）、同类教室超额记录明细。
2. **定位相关课程。** 以 `session_of_block` 识别课程单元，以 `session_repeat_index` 区分周内第几次上课。构建冲突图，取连通分量形成冲突簇。
3. **局部重排。** 初始簇数限定首阶段轮数。按权重选择冲突簇、课程、周内某次授课或单个课次四种释放范围，释放资源后重新安排。用五类冲突之和比较候选，较差候选有 20% 概率被接受，同时单独保存历史最佳安排。
4. **逐课次搜索。** 从最佳安排重新检测冲突，生成移动顺序。暂时移除目标课次，遍历各教学日及合法起点，排除全局禁排、固定课、同课同日、教师、班级、教室不满足的候选。可行候选还要考虑偏离原日和原节次的代价。
5. **复核。** 找不到可行位置时恢复本次移动前的位置，写入失败原因。所有移动完成后重新检测并计算 `after`。节点能正常返回带残余冲突的结果。

## 输出

`scheduling`（`any`）透传原模型。`repair_result`（`any`）为下列字典。二者共同接入 N06。

| 键 | 内容与诊断用途 |
| --- | --- |
| `day`、`start_slot` | 各为 1 × S，零基日和起始节次。导出使用第 0 行 |
| `before`、`after` | 分别含 `teacher`、`class`、`room`、`global`、`fixed`、`total`。每项为单方案计数，可用 `.item()` 取值。总数为前五项直接相加 |
| `conflict_before`、`conflict_after` | `single`、`pair`、`room` 三组明细，用于定位涉及的课次和资源 |
| `best_history` | 局部重排阶段历史最佳冲突数，逐课次移动后的最终值另看 `after` |
| `degree`、`decisions`、`move_list`、`room_usage` | 冲突程度、移动决策、执行顺序和房型占用 |
| `failure_report` | 逐课次搜索失败记录，含 `session`、`original_day`、`original_slot`、`searched`、各类拒绝次数及 `best_score` |
| `hard_conflict_rows` | 末次检测仍有冲突的明细，写入硬约束报告 |
| `conflict_statistics` | 各类受影响课次去重数及其占全部 S 个课次的比例。`total_count` 取并集，`pe_count` 与 `fixed_count` 均统计固定课冲突 |

## 怎样排查残余冲突

先按 `after` 找到仍为正的类别，再由 `conflict_after` 确认课次。失败表的 `session` 为零基编号，对应课程总表 `session_id = session + 1`。`fixed_reject` 偏高时查学院、年级和周次偏移，`room_reject` 偏高时查同类教室需求及上限。每个候选只记录首先命中的拒绝原因。

例如两个课次只在一个有效周的一节课共用一名教师，无其他冲突。此时 `teacher=1`，受影响课次为 2。若没有可用时段，保留原位可以继续导出供人工排查，不能据此宣布排课可行。

[N04 执行排课算法](course_scheduling_algorithm.md) · [节点索引](README.md) · [工作流设计](../workflow_design.md) · [N06 输出课表](course_timetable_export.md)
