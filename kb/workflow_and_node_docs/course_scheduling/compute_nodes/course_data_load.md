# N02 准备排课数据

- 节点 ID　`course_scheduling.CourseDataLoadNode`
- 分类　`optimization.algorithm`
- [端口声明](../../../../nodes/course_scheduling/course_data_load_node.json) · [节点实现](../../../../nodes/course_scheduling/course_data_load.py)

相关知识　[教学任务与排课单元](../../../topics/course_scheduling/01_教学任务与排课单元.md) · [教学周编排与实训避让](../../../topics/course_scheduling/02_教学周编排与实训避让.md)

## 功能说明

从同一个加载器构造课程模板、固定课、实训区间和时间配置，保留建模与回填仍要使用的原始数据。

## 输入与固定配置

`load`（`any`）接 N01 的加载器，必须能访问 `canonical_df`、`priority_courses_df`、`class_info_df` 及下表中的原始数据。节点没有额外的课程工作簿输入。

| 配置 | 实现值 | 含义 |
| --- | --- | --- |
| `weeks` | 18 | 教学周数 |
| `days_per_week` | 5 | 周一到周五 |
| `slots_per_day` | 10 | 每周 50 个时段 |
| `global_forbidden` | `[(1, 6), (1, 7)]` | 零基日、节，对应每周二第 7、8 节 |

这些值写在 `run` 内。更换校历文件不会更改它们。

## 先行排课的两种规则

[PriorityCourseBuilder](../../../../src/course_scheduling/priority_course_builder.py) 按去除首尾空白后的“课程名”分流。

| 条件 | 教学班组成的含义 | 处理结果 |
| --- | --- | --- |
| 名称等于“工程训练” | 班级名称列表，支持中英文逗号、分号和换行 | 每行形成一个 `TrainingBlock`，按班级和周区间屏蔽整周 |
| 其余先行课 | 可转为整数的年级 | 联合教学班所在学院查班级表，用上课时间建立 `FixedCourseTemplate`，按周、班级、节次占位 |

例如“星期三第3-4节”解析成 `fixed_day=2`、`fixed_slot=2`、`duration=2`。固定课跨校历第 2 至 3 周时，占用教学第 1 至 2 周。若班级匹配为空或固定课落在周末，五天模型可能没有对应占位，应在求解前复核。时间文本无法解析时会抛出 `ValueError`。

## 输出

`course_data`（`any`）实际为字典，供 N03 逐键取用。

| 键 | 数据内容 |
| --- | --- |
| `templates` | [CourseDataLoader](../../../../src/course_scheduling/course_data_loader.py) 从 `canonical_df` 创建的模板列表，按每周次数展开 |
| `fixed_courses`、`training_blocks` | 固定课列表与工程训练区间列表 |
| `config` | `TimetableConfig` 实例 |
| `teacher_task_path`、`teacher_task_df` | 原始教师任务文件路径及数据表 |
| `semester_task_df`、`class_student_df` | 学期任务、教学班人数与宿舍统计 |
| `distance_df`、`room_info_df`、`class_info_df` | 楼栋距离、教室资源和班级资料 |

## 校验示例

总课时 8、单次 2 节、每周 2 次的标准行会产生两个模板，正常需要两个有效教学周。要求起始校历周 4 在模板中变成教学周 3。进入 N03 时核对模板数量和周号，避免把两个模板各算成 8 学时。实训周会影响实际结束周，须按有效授课周复核。

[N01 读取排课文件](course_file_read.md) · [节点索引](README.md) · [工作流设计](../workflow_design.md) · [N03 构建排课问题](course_problem_build.md)
