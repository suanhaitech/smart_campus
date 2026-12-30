# 智慧校园排课系统专业知识

一张课表要同时说明学生在哪些周上课、教师承担多少学时、每一节占用哪些资源。本主题从教务任务出发，解释排课模型怎样表达这些要求，以及怎样用原始任务和导出明细复核结果。

## 1. 知识点与阅读顺序

| 顺序 | 知识点 | 阅读后应能回答 |
| ---: | --- | --- |
| 01 | [教学任务与排课单元](01_教学任务与排课单元.md) | 两位教师、两条任务记录、每周两次课，究竟要排几个时间位置？ |
| 02 | [教学周编排与实训避让](02_教学周编排与实训避让.md) | 两段各需两周的课碰到两次实训，为什么要跨六个自然周？ |
| 03 | [资源占用与冲突计数](03_资源占用与冲突计数.md) | 两个课次连上两节，冲突数、冲突课次数和罚分各是多少？ |
| 04 | [课表编码与优化求解](04_课表编码与优化求解.md) | 不同的解向量为什么可能生成完全相同的课表？ |
| 05 | [冲突修复与不可行性诊断](05_冲突修复与不可行性诊断.md) | 修复没有找到新位置，能否判定整个学期无解？ |
| 06 | [教室分配与距离代价](06_教室分配与距离代价.md) | 同类教室数量够用，为什么仍会出现“分配失败”？ |
| 07 | [授课学时与课表验收](07_授课学时与课表验收.md) | 一周两次课产生三行教师记录，怎样证明学时没有多算？ |

共 7 个专业知识点，主题入口不计入。教务人员可先读 01、02、07，核对任务、周号与学时。算法开发可沿 03、04、05 比较评价和修复，再用 06、07 检查交付结果。

## 2. 从问题反查证据

| 发现的问题 | 优先检查 | 相关实现 |
| --- | --- | --- |
| 分班人数翻倍、教师顺序错误 | 教学班与主教学班、重复统计行、教工号对应关系 | [读取排课文件](../../workflow_and_node_docs/course_scheduling/compute_nodes/course_file_read.md) |
| 整体错一周或实训时仍有课 | 校历周与教学周、先行课类型、实训屏蔽集合 | [准备排课数据](../../workflow_and_node_docs/course_scheduling/compute_nodes/course_data_load.md) |
| 两门课同一节却未报冲突 | 有效周交集、课次与师生关联、连堂覆盖范围 | [构建排课问题](../../workflow_and_node_docs/course_scheduling/compute_nodes/course_problem_build.md) |
| 换了运行入口后分数差几个数量级 | 冲突总权重、偏好开关、求解前后的统计对象 | [执行排课算法](../../workflow_and_node_docs/course_scheduling/compute_nodes/course_scheduling_algorithm.md) |
| 修复后仍有撞课 | 失败记录中的候选数、拒绝原因及未修复冲突明细 | [修复排课冲突](../../workflow_and_node_docs/course_scheduling/compute_nodes/course_scheduling_repair.md) |
| 硬冲突为零但教室或教师任务未落实 | 实际房间清单、学时交接和原始任务行 | [输出课表](../../workflow_and_node_docs/course_scheduling/compute_nodes/course_timetable_export.md) |

## 复算两课案例

下面的例子调用仓库[合成测试模型](../../../tests/course_scheduling/test_aps_migration.py)，不读取真实师生数据。使用已安装[项目依赖](../../../pyproject.toml)及 CGraph 的 Python 环境，在仓库根目录的 PowerShell 执行。先运行回归测试，再直接比较两组安排。

```powershell
python -m unittest discover -s tests/course_scheduling -p "test_*.py"
@'
import sys
sys.path.insert(0, "tests/course_scheduling")
from test_aps_migration import timetable, fixed_course, bm, np
bm.set_backend("numpy")
x = np.array([[0., 0.], [2., 0.]])
for blocked in (False, True):
    m = timetable(shared=True, blocked=blocked)
    print(blocked, m.evaluate(x).tolist())
    a = m.repair(x[0])
    print(a["before"]["total"].item(), a["after"]["total"].item())
for days in (1, 5):
    fixed = [fixed_course(day=d, duration=10) for d in range(days)]
    r = timetable(fixed=fixed).repair(x[0])
    print(days, r["after"]["total"].item(), r["conflict_statistics"]["total_count"])
    print(r["failure_report"])
'@ | python -
```

### 实验一　改变实训周

两门课各上两周、每周一次、每次一节，共用一位教师和一个班级。第一种编码 `[0,0]` 让两课同时开始，第二种 `[2,0]` 将第一课移到第 3 节。`blocked=True` 时第一课第二周停排。

| 屏蔽第二周 | 两个候选的修复前评分 | 同时开始方案修复前冲突数 | 修复后冲突数 |
| --- | --- | ---: | ---: |
| 否 | 40000、0 | 4 | 0 |
| 是 | 20000、0 | 2 | 0 |

### 实验二　增加固定课占位

恢复两课各自的教师和班级。将第一课所在班级的周一全天占满，随后改为五天都占满。第一组修复后冲突为 0，失败列表为空。第二组修复后仍有 2 次固定课命中，涉及 1 个课次，40 个候选均因固定课被拒。第 05 篇解释这三个数字。

### 复算边界

以上数值以排课相关代码提交 `25004b1`、NumPy 后端的两周合成模型为依据。该模型直接评价给定编码并调用修复，未执行整学期随机优化。它的权重、房型数量与全局禁排不同于六节点工作流。手算示例和合成用例用来核对规则，真实学期仍需使用校方数据验收。

[工作流设计](../../workflow_and_node_docs/course_scheduling/workflow_design.md) · [节点索引](../../workflow_and_node_docs/course_scheduling/compute_nodes/README.md) · [全部专业主题](../README.md) · [知识库首页](../../README.md)
