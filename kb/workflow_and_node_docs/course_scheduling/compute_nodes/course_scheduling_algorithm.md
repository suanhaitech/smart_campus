# N04 执行排课算法

- 节点 ID　`course_scheduling.CourseSchedulingAlgorithmNode`
- 分类　`optimization.algorithm`
- [端口声明](../../../../nodes/course_scheduling/course_scheduling_algorithm_node.json) · [节点实现](../../../../nodes/course_scheduling/course_scheduling_algorithm.py)

相关知识　[资源占用与冲突计数](../../../topics/course_scheduling/03_资源占用与冲突计数.md) · [课表编码与优化求解](../../../topics/course_scheduling/04_课表编码与优化求解.md)

## 功能说明

构造 [TimetableV3](../../../../src/course_scheduling/timetable_v3.py)，使用 FEALPy 初始化种群，由 [HybridCrossoverKangarooEscapeOpt](../../../../src/course_scheduling/kangaroo_escape_opt.py) 搜索适应度更小的编码。返回本次运行找到的最好候选，仍可能包含硬冲突。

## 输入与属性

| 端口 | 类型 | 默认值 | 约束 |
| --- | --- | --- | --- |
| `options` | `any` | 必接 | N03 的 `TimetableOptions`，含 `problem` |
| `population_size` | `int` | 100 | 至少 50 且为偶数，供交叉配对和分组使用 |
| `max_iterations` | `int` | 1000 | 正整数，布尔值无效 |

[示例脚本](../../../../tests/course_scheduling/course_scheduling_example.py)显式设置为 300 和 3000。直接调用 Python 的 `run` 时须传入这两个参数。无效规模会在初始化模型前抛出 `ValueError`。

## 编码与解码

种群为“种群规模 × U”。每个变量在 `−0.5 + 10⁻⁸` 至 `T − 0.5 − 10⁻⁸` 之间，取整并裁剪到 0 至 T−1。用每天节数整除得到日索引，余数作为候选起点序号，再按候选数取模。

| 连堂节数 | 当前模型允许的起点（零基） |
| --- | --- |
| 1 | 0、1、2、3、4、5、6、7 |
| 2 | 0、2、4、6、8 |
| 3 | 0、1、4、5 |
| 4 | 0、4 |

例如编码 13 对应日索引 1、候选序号 3。两节连排取起点 6，即周二第 7、8 节，命中两个全局禁排时段。模型初始化时会拒绝没有合法起点的连堂时长。

`_expand_sessions` 按 `session_of_block` 展开，再调整重复组。每周两次时第二次与第一次相隔两天并按周取模，三次时使用周一、三、五。修复可能改变展开后的时间。

## 评价函数

按有效周展开连堂的每一节。设 A 为教师超额占用、B 为班级超额占用、R 为同类教室需求超额、G 为全局禁排命中、F 为班级固定课命中。教师、班级以占用数超过 1 的部分累计，教室以超过该类型房间数的部分累计。

```text
硬冲突罚分 = 100000 × (10A + 10B + 10R + 50G + 10F)
偏好罚分   = 50 × 局部禁排起点命中数 + 50 × 有偏好但未命中的课次数
适应度     = 硬冲突罚分 + 偏好罚分
```

N03 沿用 `include_preferences=True`。关闭时只返回硬冲突罚分。偏好按课次起点查表，不随有效周和连堂时长重复计分。上例若只有一个有效周、无其他冲突或偏好，适应度为 10,000,000。

## 输出

| 端口 | 声明类型 | 含义与去向 |
| --- | --- | --- |
| `optimal_sol` | `tensor` | `gbest`，长度 U 的原始编码，接 N05 |
| `optimal_val` | `float` | `gbest_f`，修复前适应度，供诊断与同口径比较 |
| `scheduling` | `any` | 本次 `TimetableV3` 实例，与编码一起接 N05 |

实现按表中顺序返回三元组。复现实验时记录输入版本、参数和多次运行结果。当前节点没有随机种子端口，不宜把某个具体最优编码作为回归标准。

[N03 构建排课问题](course_problem_build.md) · [节点索引](README.md) · [工作流设计](../workflow_design.md) · [N05 修复排课冲突](course_scheduling_repair.md)
