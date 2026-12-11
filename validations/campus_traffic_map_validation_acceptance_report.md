# smart_campus | Validation | 校园配车地图工作流验证与验收报告

## 交互式任务地图（N02 2.0.0）

2026-12-11 在本机使用 `campus-traffic` 环境和七份校园样例工作簿完成验收。实际保存的校园交通工作流也在本地用对应工作簿替代平台资源 ID 执行成功。天工服务端的文件接口、组件注册和线上任务仍待平台联调。

| 验收项 | 本地结果 |
| --- | --- |
| 工作流与快照 | 7 项 Python 测试通过。本次配车结果与历史基线在 720 个时段完全一致。任务根目录新增 8 个快照文件和 `description.json`，结果端口返回该标识路径 |
| 前端与交付包 | 30 项前端测试通过。从干净解压的交接包安装依赖，任务版构建成功 |
| 浏览器交互 | Edge 从同一任务加载九个文件。第 1 周周一 07:30 三线投入 8、5、5 辆，切到 09:40 后为 11、7、6 辆，选 2 号线显示 7 辆并高亮对应的 10 个站点。两次切换均没有发起新的网络请求 |
| 历史任务 | 浏览器在任务根目录缺少快照清单时成功显示已有的 `campus-map.png` |

[本次任务产物](../runs/validation/interactive-map-20261211-090330/task/) · [浏览器验收截图](../runs/validation/interactive-map-20261211-090330/browser-task-line-2.png) · [复现方法](../tests/campus_traffic/README.md)

## 历史静态地图验收（N02 1.0.0）

- **报告版本** v0.1
- **状态** 本地验证通过，平台联调待验收
- **验证日期** 2026-12-02（UTC+8）
- **被测版本** `smart_campus/develop` 基准提交 `9055ec05e1a186da132e0360214037b7b91336f0` 加本次未提交的节点和工作流调整。实际被测文件见 E01。

## 一、验收对象与目的

验证 [N01 → N02 校园配车地图工作流](../tests/workflows/campus_traffic_map.json) 在 S2 就餐情景下能生成与历史基线一致的分时配车结果，并用同一次运行的快照生成一张 PNG。N01 `2.0.0` 执行需求估计和 V6 遗传算法配车，N02 `1.0.0` 根据选定时段和线路绘图。节点端口及平台接线见 [校园交通节点](../nodes/campus_traffic/README.md)。

## 二、运行环境与输入

| 项目 | 实际环境或输入 |
| --- | --- |
| 计算环境 | Windows 11 x64，20 个逻辑处理器，Python 3.13.9，CGraph 0.1.0 |
| 关键依赖 | FEALPy 4.0.1、NumPy 2.3.5、pandas 2.3.3、Matplotlib 3.10.6、openpyxl 3.1.5、xlrd 2.0.2 |
| FEALPy 来源 | 本地 `fealpy` 仓安装。环境未记录对应 Git 提交号，实际加载的源文件指纹见 E02 |
| 算例数据 | 现有校园交通本地算例 `data/raw/` 下的七份工作簿，涵盖排课、学生住宿、地点、道路节点、道路边、站点和固定线路。通过原算例数据渠道获取，配置入口见 E03 |
| 数据版本 | 本次运行和历史基线的输入摘要均为 `6ef2be0bd64185a1c91aa43785e8f7542e689be4d5f6745b4199cca323bbd55a`。各工作簿的文件名与 SHA-256 见 E02 |
| 分时配置 | 第 1–18 周、周一至周五、每天 8 个服务窗口，三条固定线路。车辆数以辆计 |

## 三、验收标准

| 验收项 | 通过条件 |
| --- | --- |
| 节点定义 | Python 与单节点 JSON 同步，分类、角色、物理域、端口类型和默认值符合规范 |
| 配车结果 | 720 个窗口索引一致。三条线路的配车数、运营总数和待命数逐项完全一致，允许差值 0 辆 |
| 两节点链路 | N02 读取 N01 当次运行清单，任务目录只有 `campus-map.png` 一张可预览 PNG，N01 保留 `convergence.csv` |
| 地图参数 | 改变时段后图上时段和车辆数与快照一致。选择单条线路时仅显示该线路及其服务站点 |
| 异常处理 | 越界参数触发明确错误。破坏快照文件触发校验失败，已有有效图片保持原样 |
| 平台联调 | 新任务加载对应版本，以参考工作流核对节点、连线、参数，点击「可视化」直接打开地图 |
| 计算效率 | 记录本地耗时作为参考，无验收时间门槛 |

## 四、验证结果与对照

本地运行 `tools/export_node_json.py --check` 成功。按 [测试与复现说明](../tests/campus_traffic/README.md) 设置真实算例、基线目录和证据目录，再运行 `unittest`，**4 项全部通过**，耗时 139.406 秒。运行号为 `20261202T010305Z-6ef2be0b-7e10c724`。`v6_schedule` 阶段耗时 78.18 秒，完整 N01 运行约 129 秒。耗时对应本地环境及本次输入。见 E02、E03。

| 检查 | 实际结果 | 对照及判定 |
| --- | --- | --- |
| 全学期配车 | 720 个窗口、每窗口 5 列车辆数全部一致 | 与 R01 逐项比较，最大差值 0 辆，通过 |
| 默认地图 | 第 1 周周一 07:30–08:00，各线路 8、5、5 辆，合计 18 辆，19 个站点 | 与同次快照一致，通过 |
| 切换时段 | 第 1 周周一 09:40–10:10，各线路 11、7、6 辆，合计 24 辆，19 个站点 | 与同次快照一致，通过 |
| 单线路 | 同一 09:40 窗口只绘制 2 号线及 10 个服务站点，投入 7 辆 | 线路和站点坐标与快照匹配，通过 |
| 图片与诊断输出 | 任务目录只找到 `campus-map.png`。运行清单记录 `convergence.csv` | 输出符合约定，通过 |
| 无效输入 | 教学周、星期、时段和线路越界均报错。篡改快照后的校验失败，原 PNG 字节一致 | 通过 |

地图对照检查复绘了三张样图，逐一核对车辆数、站点坐标和地图范围，复绘像素与保留的样图一致。样图和核查日志见 E04。

## 五、验收结果

| 验收项 | 结论 | 依据 |
| --- | --- | --- |
| 算例正确性与可复现性 | 本地通过 | E01、E02、E03、R01 |
| 节点接口与工作流 | 本地通过 | E02、E03、E04 |
| 平台参数和默认图片展示 | 待联调 | 待记录场景提交号、任务号、执行日志及「可视化」截图 |

**总体结论为有条件通过。** 本地证据支持校园交通算例、节点链路和静态地图输出。

## 六、适用范围与遗留问题

验收范围限本次 S2 算例、既定服务窗口和三条固定线路。平台更新后需按联调指南运行新任务，确认默认打开 N02 的地图。证据目录中任务根部的图片是最后一次成功重绘的 2 号线图，三次出图的单独副本见 E04。

## 七、引用与证据清单

本次证据保存在仓库的 `runs/validation/campus_traffic_map/20261202-090259/`。该目录中的日志与运行产物由 Git 忽略，可按 E03 重新生成。

| 编号 | 证据 | 版本或位置 |
| --- | --- | --- |
| E01 | 被测源码、节点和工作流文件摘要 | [tested-files.sha256](../runs/validation/campus_traffic_map/20261202-090259/tested-files.sha256)，清单 SHA-256 `023996efb795d7d40cc017d168a59d5eb95ac74502a5fc00d0938b3a19c04bad` |
| E02 | 运行清单、数据版本、阶段耗时 | [manifest.json](../runs/validation/campus_traffic_map/20261202-090259/task/campus_traffic/runs/application/completed/20261202T010305Z-6ef2be0b-7e10c724/manifest.json) |
| E03 | 本地测试入口及日志 | [复现说明](../tests/campus_traffic/README.md) · [unittest.log](../runs/validation/campus_traffic_map/20261202-090259/unittest.log) |
| E04 | 画面与地理要素对照 | [默认地图](../runs/validation/campus_traffic_map/20261202-090259/default.png) · [换时段地图](../runs/validation/campus_traffic_map/20261202-090259/alternate.png) · [2 号线地图](../runs/validation/campus_traffic_map/20261202-090259/line-2.png) · [map-check.log](../runs/validation/campus_traffic_map/20261202-090259/map-check.log) |
| R01 | `campus-traffic` 历史配车基线 | 完成运行 `20261119T032333Z-6ef2be0b-9f6f7d96` 内的 `scheduling/v6/time_window_schedule_v6.csv`。通过原算例产物渠道取得后，将运行目录设为 `N01_TEST_BASELINE_DIR` |

文档结构和平台核对步骤依据 [工作流验证与验收报告模板](https://github.com/suanhaitech/tiangong/blob/develop/templates/application_scenarios/tiangong_workflow_validation_acceptance_report_template.md) 和 [场景仓和前后端联调指南](https://github.com/suanhaitech/tiangong/blob/develop/guides/场景仓和前后端联调指南.md)。

## 附录 A 版本演进记录

- **v0.1（2026-12-02）** 记录规范化后的本地真实算例、图像对照和待完成的平台验收。
