# smart_campus | Workflow | 校园配车地图工作流设计

- **版本** v0.1
- **状态** 待评审。平台联调待验收。
- **入库位置** `kb/workflow_and_node_docs/campus_traffic/campus_traffic_workflow_design.md`
- **所属场景** 智慧校园 · 校园交通
- **负责人** 待确认
- **工作流标识** 仓内联调样例 `campus_traffic_map`，正式平台标识待确定
- **工作流文件** [N01 → N02 联调参考工作流](../../../tests/workflows/campus_traffic_map.json)

本文档定义从校园数据到分时配车地图的工作流。节点完整接口见 [N01 节点说明](vehicle_allocation_node.md)和 [N02 节点说明](map_visualization_node.md)。实际运行证据见[工作流验证与验收报告](../../../validations/campus_traffic_map_validation_acceptance_report.md)。

## 一、目标与范围

- **目标** 根据排课、住宿、校园空间和线路数据，给出三条小白固定线路在各服务窗口的配车方案。用户在工作流节点选择教学周、星期、时段和线路，平台打开包含校园地图和配车信息的 PNG。
- **覆盖范围** N01 使用默认 S2 就餐情景，完成需求估计、直达线路分配、V6 弹性配车及地图快照。一次计算覆盖 18 个教学周、每周 5 个教学日、每天 8 个服务窗口，共 720 个窗口。N02 从快照中选取一个窗口出图。
- **前提与限制** 输入使用当前校园的编号、坐标及三条固定线路格式。需求为模型估计，客流准确性待实测验证。输出粒度为线路和服务窗口，逐车位置、发车时刻表和停站过程属于进一步建模的范围。
- **设计依据** 单节点阶段的工作流设计与 N01 说明提供算法与算例背景。当前双节点的接口和连线依据本仓节点定义及联调工作流。 [旧版设计与节点文档（`0846fa9`）](http://172.20.163.11:1500/sftg/campus_traffic/-/tree/0846fa919006738e7ad4cb480a2c74d1d8b99d7d/kb/workflow_and_node_docs/campus_traffic)

## 二、整体输入与输出

### 2.1 整体输入

| 输入名称 | 含义及要求 | 来源或提供方式 |
| --- | --- | --- |
| 排课和学生住宿数据 | 课表与学生及住宿两份工作簿，班级和校园地点可关联 | 用户文件，接入 N01 |
| 校园空间和固定线路数据 | 地点、道路节点、道路边、小白站点和固定线路五份工作簿。站点与道路引用有效，线路数据提供三条固定线路的有序区段 | 用户文件，接入 N01 |
| 任务结果目录 | 计算进程可写且两个节点均可访问的同一目录 | 「开始」节点的「存储」，分别接入 N01 和 N02 |
| 地图展示参数 | 教学周、星期、时段开始时间和线路。默认第 1 周周一 07:30–08:00 的全部线路 | N02 节点属性面板 |

### 2.2 最终输出

| 输出名称 | 内容及用途 | 返回或展示方式 |
| --- | --- | --- |
| 校园配车地图 | 一张含校园底图、所选路线、服务站点及配车摘要的静态图片。选单条线路时保留同一底图范围，只绘制该线路及其服务站点 | 工作流最终暴露 N02 的 `map_image`，对应任务目录中的 `campus-map.png` |

N01 校验完成后只将 8 个快照文件保存到 `<storage>/campus_traffic/runs/completed/<run_id>/visualization/`。N02 在任务目录根部保存 PNG 和地图类型标识 `description.json`。空间文件按 `[经度, 纬度]` 排列，沿用输入坐标基准。车辆数以辆计，线路长度以米计，运营车时以辆·小时计。

## 三、工作流与节点划分

### 3.1 流程说明

| 步骤 | 节点编号 | 处理内容 | 执行依赖或条件 |
| --- | --- | --- | --- |
| 1 | N01 | 在临时目录预处理工作簿、估计需求、分配线路需求、求解并校验 V6 配车，发布地图快照 | 七份工作簿就绪，任务结果目录可写 |
| 2 | N02 | 校验 N01 的快照，按用户选定的窗口和线路渲染地图与配车信息 | N01 成功完成，快照和任务目录可访问，展示参数合法 |

### 3.2 节点清单

| 编号 | 节点名称 | 职责简述 | 复用或开发安排 | 计算节点文档 |
| --- | --- | --- | --- | --- |
| N01 | 校园交通分析与车辆配置 | 完成全学期配车，输出分时结果与本次运行快照 | 复用已有校园交通应用计算链路，提供供下游消费的快照端口 | [N01 节点说明](vehicle_allocation_node.md) |
| N02 | 校园地图可视化 | 消费快照和展示参数，生成一张 PNG | 独立的展示节点，复用校园地图配色与校园地物资料 | [N02 节点说明](map_visualization_node.md) |

**划分依据** 配车按全学期输出统一结果，地图按单个窗口和所选线路展示。快照让两者可以分别进行验证。复用已有快照时，可以独立执行 N02 生成不同的图片。

## 四、节点连接关系

| 上游节点 | 输出名称 | 下游节点 | 属性名称 | 连接说明 |
| --- | --- | --- | --- | --- |
| 开始 | 七份工作簿 | N01 | 对应的七个文件端口 | 按 [N01 属性表](vehicle_allocation_node.md#属性)逐一连接 |
| 开始 | 存储（`storage`） | N01、N02 | `storage` | 分别直连，两个节点接收同一个可写任务目录 |
| N01 | 校园交通快照清单（`snapshot_manifest`） | N02 | `snapshot_manifest` | 直连完成运行的清单路径。快照目录及其中的配套文件保持可访问 |
| N02 | 校园配车地图（`map_image`） | 工作流输出 | 最终展示文件 | 暴露任务目录根部的 PNG |

将 N01 执行出口连接到 N02 执行入口，使 N02 在快照写入并归档后执行。展示参数在 N02 属性面板设置。平台画布的连接步骤见[节点接入说明](../../../nodes/campus_traffic/README.md)。

## 五、验证计划与关联文档

### 5.1 验证计划

| 验证项 | 算例或检查方式 | 对照依据及通过条件 |
| --- | --- | --- |
| 分时配车一致性 | 用相同七份工作簿及 S2 默认参数执行 N01 | 按教学周、星期和窗口对照历史基线。720 个窗口，三线配车数、运营总数和待命数逐项相等，容许差值 0 辆 |
| 运力与服务约束 | 核对 V6 校验表、满编服务基准和短间隔调动表 | 各线至少 4 辆，总投入至多 30 辆。逐线逐窗口的直达未满足需求不超过满编基准。18:50–19:00 最多换线 2 辆 |
| 快照连接与端到端产物 | 执行参考工作流，核对 N01 的来源运行与 N02 的输入 | N02 使用本次运行的清单。工作流保留 8 个快照文件和任务目录根部的 `campus-map.png`、`description.json` |
| 时段和线路选择 | 分别绘制默认窗口、改为 09:40、再选择 2 号线 | 图片时段和车辆数据与同次快照一致。选择单线时仅显示该线路及其服务站点，底图范围保持一致 |
| 异常处理 | 分别传入越界展示参数及篡改后的快照文件 | 错误能定位到参数或快照校验，已有有效 PNG 保持原样 |
| 平台联调 | 按参考工作流接线并以对应节点版本运行新任务 | 平台「可视化」直接打开 N02 的地图。记录场景提交号、任务号、执行日志和截图 |

详细输入版本、历史基线及执行证据见[工作流验证与验收报告](../../../validations/campus_traffic_map_validation_acceptance_report.md)。平台联调仍待验收。

### 5.2 算法来源与运行条件

- 场景仓维护数据预处理、S2 需求估计、V6 调度、快照生成和渲染。V6 遗传算法调用 FEALPy 的 `GeneticAlg`，N02 使用 Matplotlib 的 Agg 后端。 [应用阶段编排](../../../src/campus_traffic/workflows/build_stage_plan.py) · [V6 求解与校验](../../../src/campus_traffic/scheduling/calculate_flexible_schedule.py) · [静态地图渲染](../../../src/campus_traffic/visualization/render_map_preview.py)
- 运行环境使用 Python 3.12 或以上、`cgraph==0.1.0`，并安装项目声明的工作簿读取、调度和绘图库依赖。FEALPy 的提交锁定在项目配置。 [项目依赖](../../../pyproject.toml)
- 两个节点由主进程启动子进程，读取计算环境中的输入文件和本仓源码。平台通过「存储」提供可写输出目录，静态出图所需的配色和字体资源随源代码或包提供。 [节点接入说明](../../../nodes/campus_traffic/README.md)

### 5.3 关联文档

| 类型 | 文档 |
| --- | --- |
| 需求与参数 | 业务范围见本文第一节，计算参数见[应用配置示例](../../../src/campus_traffic/configs/application.example.json) |
| 接口 | [N01 节点说明](vehicle_allocation_node.md) · [N02 节点说明](map_visualization_node.md) |
| 参考工作流 | [N01 → N02 工作流](../../../tests/workflows/campus_traffic_map.json) · [仅执行 N01 的联调样例](../../../tests/workflows/campus_traffic_n01.json) |
| 验证执行与证据 | [校园交通测试与复现](../../../tests/campus_traffic/README.md) · [独立验收报告](../../../validations/campus_traffic_map_validation_acceptance_report.md) |
| 天工规范 | [节点开发规范导航](https://github.com/suanhaitech/tiangong/blob/develop/guides/节点开发规范导航.md) · [工作流设计文档模板](https://github.com/suanhaitech/tiangong/blob/develop/templates/application_scenarios/workflow_design_document_template.md) · [工作流验证与验收报告模板](https://github.com/suanhaitech/tiangong/blob/develop/templates/application_scenarios/tiangong_workflow_validation_acceptance_report_template.md) |

## 附录 A 本文件版本演进记录

- **v0.1（2026-12-02，Codex 协作整理）** 依据旧版单节点文档与本仓实现，建立双节点地图工作流的设计、接口连接及验收条件。
