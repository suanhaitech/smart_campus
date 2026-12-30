# N01 读取排课文件

- 节点 ID　`course_scheduling.CourseFileReadNode`
- 分类　`optimization.algorithm`
- [端口声明](../../../../nodes/course_scheduling/course_file_read_node.json) · [节点实现](../../../../nodes/course_scheduling/course_file_read.py)

相关知识　[教学任务与排课单元](../../../topics/course_scheduling/01_教学任务与排课单元.md)

## 功能说明

[SchoolCourseLoader](../../../../src/course_scheduling/school_course_loader.py) 读取教务数据，按课程分组、解析课型与教师顺序、生成有序授课阶段，最后把标准化课程表挂到加载器上。此处不排时间，也不写中间工作簿。

## 输入

八个端口均为 `file`，无默认值。下表按[工作流示例](../../../../tests/course_scheduling/course_scheduling_example.py)列出文件及关键列。列名要保留原写法，尤其注意“课程名”和“课程名称”。

| 端口 | 示例文件 | 关键列与用途 |
| --- | --- | --- |
| `teacher_task_path` | 教师任务落实.xlsx | 课程名称、教学班组成、教学班、主教学班、选课人数、教工号、教师名称、学时类型、课程周学时、任务学时、备注、选课备注、教学地点、要求起始结束周、要求起始周、要求结束周。组织授课阶段，保留原表用于回填 |
| `semester_task_path` | 学期任务落实.xlsx | 按教学班匹配教工号、教师名称，确定教师顺序 |
| `class_student_map_path` | 教学班学生构成情况中间表2.csv | 教学班、男生数、女生数、男生人数最多的楼栋名称、女生人数最多的楼栋名称。供 N03 汇总人数与宿舍信息 |
| `priority_courses_path` | 先行排课课程.xlsx | 课程名、教学班组成、教学班所在学院、教师名称、上课时间、排课起始周、排课结束周。N02 区分固定课和工程训练 |
| `dormitory_distance_path` | 宿舍区到教学区距离表.xlsx | 宿舍区为行标识，除序号与宿舍区外的列名为教学楼，值须可转为浮点数 |
| `room_info_path` | 教室信息表.xlsx | 教学区、教室名称、教室容量、属性。教学区与距离矩阵的教学楼名对应 |
| `class_info_path` | 班级信息表.xlsx | 学院、年级、班号、班级、班级人数。按学院和年级展开固定课覆盖范围 |
| `calendar_path` | Calendar.json | UTF-8 JSON，解析到 `calendar_data`。N02 没有把活动列表转换成禁排时段 |

[表格读取器](../../../../src/course_scheduling/table_io.py)支持 `.xlsx`、`.xls`、`.csv`。显式后缀优先，未给后缀时按前述顺序查找。CSV 先用 UTF-8（兼容 BOM），解码失败后尝试 GBK。教师任务原表须保留到 N06 完成。

## 输出

`load`（`any`）是 `SchoolCourseLoader` 实例。包含七张原表的 DataFrame、解析后的校历、教师任务文件路径及 `canonical_df`。N02 只连接这一个端口。

| `canonical_df` 字段组 | 代表列 | 下游用途 |
| --- | --- | --- |
| 课程阶段 | 课程、课程类型、子序、总课时数、单次课时、每周次数 | 构造模板、计算阶段长度和每周重复次数 |
| 授课资源 | 班级、教师、人数、教室类型、教学班、主教学班 | 关联班级、教师、学生构成及教室需求 |
| 时间要求 | 要求起始周、要求结束周、禁止起始节次 | 形成周界和时段限制 |

## 跨表核对与异常

1. 初始分组键为“课程名称＋教学班组成”。同名课程应检查班级组成是否误并，保留教学班与主教学班用于后续关联。
2. 教师顺序查找取学期任务表中首条匹配记录，教工号和姓名按英文逗号拆分后配对。无匹配返回空序列，两列数量不等会截短，须提前核对顺序、数量和前导零。
3. 同一课次内两段学时要求不同教室、共享授课周无法确定教师与教室时，解析会报错。回查任务学时、课型和教师顺序。
4. 文件不存在、JSON 无法解析或所需列缺失时，根据异常定位原表。读取成功后仍须在 N03 检查缺失教学班和资源关联。

[节点索引](README.md) · [工作流设计](../workflow_design.md) · [N02 准备排课数据](course_data_load.md)
