# N06 输出课表

- 节点 ID　`course_scheduling.CourseTimetableExportNode`
- 分类　`optimization.result`
- [端口声明](../../../../nodes/course_scheduling/course_timetable_export_node.json) · [节点实现](../../../../nodes/course_scheduling/course_timetable_export.py)

相关知识　[教室分配与距离代价](../../../topics/course_scheduling/06_教室分配与距离代价.md) · [授课学时与课表验收](../../../topics/course_scheduling/07_授课学时与课表验收.md)

## 功能说明

使用 N05 返回的课次安排分配具体教室，再从同一份授课明细生成课表和教师任务回填。入口为 [TimetableV3.output_result_from_decoded](../../../../src/course_scheduling/timetable_v3.py)。此节点不会重新解码 `optimal_sol`。

## 输入

| 端口 | 类型 | 要求 |
| --- | --- | --- |
| `scheduling` | `any` | N05 透传的模型，含课程模板、教室信息和回填资料 |
| `repair_result` | `any` | 同任务完整修复字典，需时间数组、失败记录、统计和硬冲突明细 |
| `storage` | `file` | 语义为 `task_output_directory`，平台接开始节点的任务目录，本地传可写目录路径 |

三个参数按关键字传递。空目录参数会触发 `ValueError`。建议每次运行使用独立目录，同名文件会覆盖，途中失败可能留下部分文件。

## 选房与学时分配

1. 按课程优先级处理，检查房型、座位容量和楼栋。开课学院及班级所属学院均为外国语学院时只用外语楼，其他课程排除外语楼。
2. 先找容量在人数至 `max(int(人数 × 1.5), 人数 + 10)` 之间的房间，再考虑更大的合规房间。各组按距离代价、容量、房间编号排序。房间需覆盖全部有效周和连堂时段，同一单元同类型、同起点且周次错开的安排还要检查共用房间要求。
3. 课型无需教室时地点为“不需要”，找不到合规房间时为“分配失败”。后者需要单独复核，即使 N05 的教室计数为零也可能出现。
4. 按课程、班级、子序和教学班组织明细，按实际日、节排序。多教师共用单一课型和房型时依次扣减剩余任务学时，可在同一课次内交接。教师、课型、房型组合不匹配时可能抛出 `ValueError`。
5. 合并相同安排的连续周，跳过实训周。末周不足整次的学时和教师交接要分段处理，不能用导出行数直接推算课时。

## 输出与文件

以下路径均相对 `storage`。两个 `file` 输出端口返回绝对路径。

| 路径 | 返回方式与用途 |
| --- | --- |
| `teacher_course_table.xlsx` | `timetable_file`，教师课表 |
| `teacher_course_table.json` | `timetable_json`，前端使用的记录数组 |
| `course_schedule.xlsx`、`class_course_table.xlsx` | 课程总表和班级课表 |
| `教师任务落实_排课回填.xlsx` | 原任务文件路径和模板数据均存在时生成，使用校历周 |
| `description.json` | `{"type": "teacher-course"}` |
| `report/repair_failure_report.xlsx` | 搜索失败的课次和拒绝原因 |
| `report/hard_constraint_report.xlsx` | “硬约束达成情况”和“未修复冲突明细”两个工作表 |
| `report/soft_constraint_report.xlsx` | 固定模板值，不能作为真实偏好达成度 |

教师 Excel 和 JSON 由同一张表配对写入。JSON 每条记录含 `teacher`、`course`、`course_type`、`order`、`classes`、`room`、`start_week`、`end_week`、`day`、`start_slot`、`end_slot`。`classes` 用顿号连接，周、日、节均从 1 起算，结束周和结束节均包含在内。

## 课表核对步骤

- 对照 N05 的 `after` 和硬约束明细。报告“体育课冲突”对应所有固定课命中。“总体”按受影响课次去重。逐条解释失败记录。
- 查找“分配失败”，逐周展开后复核教师、班级、实际教室是否重叠，检查座位容量与禁排时段。
- 对普通未拆分课次，课表日和起点等于 `day[0,s]+1` 和 `start_slot[0,s]+1`。教师交接时按授课分段核对。
- 按教师和任务汇总 `(结束周 − 起始周 + 1) × (结束节 − 起始节 + 1)`，与任务学时核对。回填的“上课时间”保留断开的周段，不能只读首末周。
- 原表需保留“排课起始周”“排课结束周”“排课起始结束周”“上课时间”列。缺少“上课地点”时实现会补列。原始 xlsx 保留模板，xls 或 CSV 根据单元格值新建工作簿。

[N05 修复排课冲突](course_scheduling_repair.md) · [节点索引](README.md) · [工作流设计](../workflow_design.md)
