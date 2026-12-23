# 校园交通测试

迁移来源为 campus_traffic 仓库 develop 分支的 0846fa9。

在仓库根目录使用 `campus-traffic` 环境。手动运行算例并取得本次地图链接：

```powershell
python tests/campus_traffic/run_n01_example.py --config src/campus_traffic/configs/application.local.json
```

运行自动验收时，设置本地配置即可同时检查全学期配车基线：

```powershell
python tools/export_node_json.py --check
$env:PYTHONPATH = (Resolve-Path src).Path
$env:N01_TEST_CONFIG = 'src/campus_traffic/configs/application.local.json'
$env:N01_TEST_BASELINE_DIR = '<基线运行目录的绝对路径>'
python -m unittest discover -s tests/campus_traffic -v
```

本地配置使用当前仓库 `data/raw/` 中的七份工作簿，输入路径相对于配置文件解析。手动运行默认在 `runs/` 下保留 8 个快照文件，并将独立网页的数据发布到 `src/campus_traffic/campus-map/public/data/`。自动验收运行 N01 → N02 工作流，检查任务根目录新增 8 个快照文件和 `description.json`，并验证快照损坏、重复运行和网页发布。未设置 `N01_TEST_CONFIG` 时跳过真实算例。`N01_TEST_BASELINE_DIR` 须指向含 `visualization/v6-scheduling.json` 的历史运行目录，测试会对照新学期完整的 765 个窗口。

要保留本次验收的任务目录，将 `N01_TEST_ARTIFACT_DIR` 设为新的证据目录。联调样例取其 `task/` 根目录的九个文件。测试夹具另有平台日志和输入工作簿，交接时只复制快照清单、清单列出的七个文件和地图标识。页面操作与预期车辆数见[前端接入说明](../../src/campus_traffic/campus-map/README.md)。


## 2026 年秋季全学期复算

在仓库根目录设置 `$env:PYTHONPATH=(Resolve-Path src).Path`，运行
`python -m campus_traffic.workflows.command_line application --config src/campus_traffic/configs/application.local.json`。
本地运行目录中的 `v6/time_window_schedule_v6.csv` 按周、星期和窗口列出三条线的配车数，
正式方案使用 `v6_ga_line_*_vehicles`，精确方案仅供比较。
`reports/parameters.json` 保存输入哈希、模型和时间参数。平台任务只发布地图文件。

默认读取 `configs/semester_2026_fall.json`，接受已筛选的主修课表，人数取学生表。
同班同日重叠课程按连通区间处理，同楼取完整覆盖区间，异楼排除冲突成员。
阶段边界为第 4、8 节之后。出发时间精确匹配窗口，未匹配的活动记入
`reports/non_service_flows.csv`，不计为运力缺口。
如需读取旧版输入，可在单独进程设置 `CAMPUS_SEMESTER=legacy` 使用第 1 至 18 周、8 个窗口。
旧版日历仍使用更新后的清洗规则，历史结果应使用原版程序和数据复现。

## 四节点本地验收

在仓库根目录运行[本地入口](run_workflow.py)。它通过 CGraph 加载[四节点执行图](../workflows/campus_traffic_serial.json)。运行成功后，将打印的任务目录粘贴到提示中，与相同七表、参数及种子的双节点基线比对。可选参数见[运行说明](../../nodes/campus_traffic/README.md)。

```powershell
python tests/campus_traffic/run_workflow.py
$env:SERIAL_TASK = Read-Host "本次任务目录的完整路径"
$env:N01_TEST_BASELINE_DIR = (Resolve-Path runs/completed/20261218T040626Z-92b688ae-d6159dcb).Path
python -m unittest discover -s tests/campus_traffic -p test_serial.py -v
python tools/export_node_json.py --check
npm.cmd --prefix src/campus_traffic/campus-map test
```

未设置 SERIAL_TASK 时跳过全学期文件比对。完整比对会检查清理后的文件集合、快照完整性、站点需求、逐窗口配车、车时、短间隔约束和三个地图切换样例。既有正式画布测试仍针对原应用图，须在后续平台迁移时单独处理。
