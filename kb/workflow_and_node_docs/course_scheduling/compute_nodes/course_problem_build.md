# N03 构建排课问题

- 节点 ID　`course_scheduling.CourseProblemBuildNode`
- 分类　`optimization.algorithm`
- [端口声明](../../../../nodes/course_scheduling/course_problem_build_node.json) · [节点实现](../../../../nodes/course_scheduling/course_problem_build.py)

相关知识　[教学周编排与实训避让](../../../topics/course_scheduling/02_教学周编排与实训避让.md) · [资源占用与冲突计数](../../../topics/course_scheduling/03_资源占用与冲突计数.md) · [教室分配与距离代价](../../../topics/course_scheduling/06_教室分配与距离代价.md)

## 功能说明

以 N02 的 `course_data`（`any`，字典）为唯一输入。先分配授课周，再构造排课单元、课次和资源关系，输出 `options`（`any`，[TimetableOptions](../../../../src/course_scheduling/timetable_options.py)）。求解器随后选择周内上课日和起始节次，具体教室留到 N06 分配。

## 构建顺序

1. [WeekConstraintBuilder](../../../../src/course_scheduling/week_constraint_builder.py) 按 `(group_id, order)` 去掉每周重复模板，按子序排列阶段。阶段周数用 `总课时数 // (单次课时 × 每周次数)` 估算。遇到余数应核对末周实际学时。
2. [WeekScheduler](../../../../src/course_scheduling/week_scheduler.py) 结合周界、阶段顺序、师生负载和班级实训区间分配授课周。遇到分散实训周时要逐周排除，不能直接拿结束周减起始周当授课周数。
3. [DatasetBuilder](../../../../src/course_scheduling/dataset_builder.py) 先构建单元，再按模板生成课次和资源关系。`problem.n_course` 等于单元数 U。N03 将单元和课次的教学起止周都减一，形成模型下标。
4. 将固定课、时间限制、资源元数据和权重写入 `options`。N04 初始化模型时再构建固定课占位和逐周有效课次。

## 输出字段与维度

下表中 C 表示班级数，P 表示教师数。U、S、W、T 见[公共约定](README.md)。

| 字段 | 结构 | 读取方式 |
| --- | --- | --- |
| `problem`、`templates` | 问题对象、模板列表 | 原始资源索引及用于导出的模板，须保持课次顺序 |
| `start_week`、`end_week`、`unit_duration`、`spw` | 各 U 项 | 单元起止周、首个课次时长、周次数 |
| `unit_class` | U × C | 单元与班级关系 |
| `session_of_block` | S 项 | 第 s 项为所属单元编号，范围为 0 至 U−1 |
| `session_teacher`、`session_class` | S × P、S × C | 一行可关联多名教师或多个班级 |
| `session_rooms`、`session_types` | 每课次一个列表 | 教室类型需求与课型，重复房型可表达多间需求 |
| `session_duration`、`session_student_count`、`session_spw` | 各 S 项 | 连堂节数、人数和周次数 |
| `session_start_week`、`session_end_week`、`session_blocked_week_mask` | S、S、S × W | 在闭区间内且未屏蔽的周才占资源 |
| `session_order`、`session_has_order` | 各 S 项 | 子序和是否有顺序要求 |
| `session_repeat_group`、`session_repeat_index`、`session_repeat_count` | 各 S 项 | 每周重复的组、组内序号和次数 |
| `forbidden_time`、`preferred_time`、`global_forbidden_time` | S × T、S × T、T | 前两项查课次起点，全局禁排查每个占用节次 |
| `num_rooms`、`room_metadata` | 按类型计数、字典 | 区分同类房间总量与可选房间明细 |

例如 `session_of_block=[0,0,1]` 表示两个决策变量控制三个课次。调试第二个课次应查 `session_of_block[1]`，不能把其课次编号直接当作解向量下标。

## 教学班与场地关联

求解和修复使用的 `num_rooms` 固定为 `[999, 277, 15, 22]`，按下述类型编号取值。教室表提供实际选房清单。若清单和固定数量不一致，即使求解阶段没有房型冲突，N06 仍可能选房失败。

- 先使用模板中的教学班、主教学班，必要时以课程名和规范化班级组成查任务表。在候选代码中查找有学生构成记录的教学班。
- 学生构成表去掉完全重复的行后，按教学班汇总男女生人数，以合计人数最多的记录取宿舍楼。缺失教学班会打印并跳过该单元的 `course_profiles` 构建，须复核日志。
- `room_metadata` 中 `rooms` 和 `rooms_by_type` 保存房间及类型索引，`distance_matrix` 由 `dorm_index`、`building_index` 定位。教室属性映射为 0 不需要、1 多媒体教室、2 语音教室、3 计算中心。
- 核对 `session_of_block` 不越界、有效周数满足学时、教室属性在映射内、教学区能匹配距离表。权重及实际计分见[执行排课算法](course_scheduling_algorithm.md)。

[N02 准备排课数据](course_data_load.md) · [节点索引](README.md) · [工作流设计](../workflow_design.md) · [N04 执行排课算法](course_scheduling_algorithm.md)
