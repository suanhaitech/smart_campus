# 排课系统计算节点

[工作流设计](../workflow_design.md)给出完整的执行顺序和数据连接。下表按执行顺序列出当前六个 `Execute` 节点，声明版本均为 `1.0.0`。

| 顺序 | 节点与接口 | 节点 ID | 主要输出 |
| --- | --- | --- | --- |
| N01 | [读取排课文件](course_file_read.md) | `course_scheduling.CourseFileReadNode` | `load` |
| N02 | [准备排课数据](course_data_load.md) | `course_scheduling.CourseDataLoadNode` | `course_data` |
| N03 | [构建排课问题](course_problem_build.md) | `course_scheduling.CourseProblemBuildNode` | `options` |
| N04 | [执行排课算法](course_scheduling_algorithm.md) | `course_scheduling.CourseSchedulingAlgorithmNode` | `optimal_sol`、`optimal_val`、`scheduling` |
| N05 | [修复排课冲突](course_scheduling_repair.md) | `course_scheduling.CourseSchedulingRepairNode` | `scheduling`、`repair_result` |
| N06 | [输出课表](course_timetable_export.md) | `course_scheduling.CourseTimetableExportNode` | `timetable_file`、`timetable_json` |

## 公共约定

- 端口名、类型和默认值见[节点声明](../../../../nodes/course_scheduling/)，校验、计算和文件写入以相应 Python 实现为准。除 N04 的两个算法参数外，按工作流接齐所有输入。
- `any` 表示端口接受运行时对象。模型、加载器和张量保留在同一次任务中，不能用文件名或手工拼接的 JSON 替代。换一批数据后，从读取节点重新执行。
- 模型用零基周、日、节索引。业务输入和输出的换算见[工作流的时间约定](../workflow_design.md#时间约定)。
- 节点说明中的 U 为排课单元数，S 为课次数，W 为教学周数，T 为每周时段数。一个单元可对应多个课次，同一课次可跨多个有效周。

返回[排课系统](../README.md) · [排课专业知识](../../../topics/course_scheduling/README.md)
