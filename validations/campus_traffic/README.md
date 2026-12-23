# smart_campus | Validation | 校园配车地图工作流验证与验收报告

版本 v0.2，入库位置为 `validations/campus_traffic/README.md`。验收对象为 smart_campus 的 develop 分支、cd413d7 基础上的本地未提交修改。适用范围为 2026 年秋季四节点本地算例。

## 一、验收对象与目的

验证[串行工作流](../../tests/workflows/campus_traffic_serial.json)经数据预处理、需求预测、车辆分配和地图可视化后能复现双节点结果。节点版本、算法及交接方式见[工作流设计](../../kb/07_capabilities_workflows/campus_traffic/workflow_design.md)。本次检查本地 CGraph、计算程序、节点 JSON 和地图数据服务，天工真实任务与正式画布切换另行验收。

## 二、运行环境与输入

### 2.1 运行环境

| 项目 | 配置或版本 |
| --- | --- |
| 操作系统与硬件 | Windows NT 10.0.26300.0，Intel Core i7-12700，约 16 GB 内存 |
| 计算 | Python 3.13.9、CGraph 0.1.0、FEALPy 4.0.1、NumPy 2.3.5、pandas 2.3.3 |
| 文件与前端测试 | openpyxl 3.1.5、xlrd 2.0.2、Vitest 3.2.4，无外部商业求解器 |

### 2.2 输入与数据来源

| 数据或参数 | 版本与设置 | 来源或获取方式 |
| --- | --- | --- |
| 排课与住宿 | 秋季主修课表、学生信息，按行政班人数计算 | 本地 data/raw 下的 course_schedule.xlsx、student_data.xls，需经数据管理方授权 |
| 空间与运营 | 同批校园地点、道路节点和边、站点、线路 | data/raw 下的 locations、road_nodes、road_edges、xiaobai_stops、route_table 五个 xlsx 文件 |
| 参数 | S2 就餐参与率 40%，V6 随机种子 42，30 辆、每线至少 4 辆，窗口为半小时 | [配置示例](../../src/campus_traffic/configs/application.example.json)与本地 application.local.json |

工作簿按 R01 的 reports/parameters.json 中七项 SHA-256 识别。大文件、学生记录和本地运行目录不随报告提交。

## 三、验收标准

| 验收项 | 通过条件 |
| --- | --- |
| 节点 | 四节点均可加载，分类、标签、角色、领域、端口及导出声明与协议一致 |
| 链路 | 只依赖直接上游，拒绝异任务、缺失、越界或改写的文件，失败不发布地图标识 |
| 工作流与复现 | 运行结束只新增九个成果文件，逐窗口站点与线路记录完全一致，车辆数误差为零 |
| 地图 | 读取清理后的结果，校验三个代表性窗口。保留旧版 720 窗口兼容测试 |
| 效率 | 记录单次墙钟时间，不设性能门槛 |

## 四、验证结果与对照

### 4.1 工作流运行结果

按[本地运行说明](../../nodes/campus_traffic/README.md)启动独立进程。首次运行与前端数据服务验证见[首次验收记录](../campus_traffic_serial_local.md)。修订后重新执行四节点与原双节点，并按[测试说明](../../tests/campus_traffic/README.md)检查同版七表对应的结果。

复验任务 `702a0ea5163a4552942399e69027073a` 已成功结束。清理后保留八个快照文件和一个地图标识。通过 Vite 加载前端服务，以本地任务文件模拟同源请求。第 2 周周一 07:30、09:40 及第 18 周周五 22:05 的三线车辆数依次为 9/11/10、5/15/10、4/5/4。

### 4.2 结果对照

| 指标 | 四节点 | R01 | 误差 | 允许误差 | 判定 |
| --- | ---: | ---: | ---: | ---: | --- |
| 服务窗口 | 765 | 765 | 0 | 0 | 通过 |
| 线路记录 | 2295 | 2295 | 0 | 0 | 通过 |
| 有效需求（人次） | 1013884 | 1013884 | 0 | 0 | 通过 |
| 遗传算法投入（车时） | 8061.5 | 8061.5 | 0 | 0 | 通过 |
| 精确解投入（车时） | 7995.5 | 7995.5 | 0 | 0 | 通过 |

输入七表哈希与 R01 一致。七个业务文件逐字节相同。85 次短间隔衔接逐日核对，每次最多调动 2 辆。快照清单含新运行编号，不参与逐字节比较。

### 4.3 计算效率

复验端到端用时 168.73 秒，含 V6 求解 79.40 秒。双节点兼容测试与本次运行有重叠，耗时仅用于记录。

## 五、验收结果

| 验收项 | 结论 | 证据 |
| --- | --- | --- |
| 算例与工作流 | 通过 | 本地四节点测试 6 项通过，真实双节点兼容测试 5 项通过 |
| 节点声明 | 通过 | 重新导出后全仓 11 份 JSON 同步，节点角色、分类与端口检查通过 |
| 地图数据 | 通过 | 本地数据服务加载新结果，与首次验收代表性窗口一致 |
| 天工前端联调 | 不涉及 | 本地测试未覆盖在线任务 |
| 正式应用图 | 不通过 | 既有配置测试仍发现旧地图端口，见下节 |

**总体结论为本地四节点通过，正式应用切换尚不具备验收条件。**

## 六、适用范围与遗留问题

Python 测试共 17 项，合并单独执行的双节点真实算例后 16 项通过。唯一失败的 test_published_graph_and_canvas_use_the_same_marker_port 在改造前已存在。正式图仍保留 map_image 和四个旧筛选参数，后续须同步画布、执行图和 description_file。独立任务目录共享、可信上下文注入及运行中结果访问仍需线上验证。本算例验证软件复现性，客流预测尚缺实测数据验证。

## 七、引用与证据清单

| 编号 | 类型 | 名称 | 版本或日期 | 路径或获取方式 |
| --- | --- | --- | --- | --- |
| E01 | 代码 | [各节点入口](../../nodes/campus_traffic/README.md)与[工作流测试](../../tests/campus_traffic/test_serial.py) | cd413d7 加本地修改 | 当前工作树 |
| E02 | 输入 | 秋季七表 | 2026 秋 | 按 2.2 获取，R01 的参数报告记录哈希 |
| E03 | 复验 | 本地输出和日志 | 2026-12-21 | runs/serial/fall-02、build/serial-spec.log、build/serial-spec-suite.log、build/serial-spec-compat.log |
| R01 | 历史对照 | 双节点基线 | 2026-12-18 | runs/completed/20261218T040626Z-92b688ae-d6159dcb 下的 visualization 和 reports |
| R02 | 规范 | [天工验收模板](https://github.com/suanhaitech/tiangong/blob/develop/templates/application_scenarios/tiangong_workflow_validation_acceptance_report_template.md) | develop | [节点开发规范导航](https://github.com/suanhaitech/tiangong/blob/develop/guides/节点开发规范导航.md) |

## 附录 A 本文件版本演进记录

2026-12-21，Codex 协作整理 v0.2。基于首次本地记录，补充节点协议复验、输入版本、对照条件、误差与正式应用边界。
