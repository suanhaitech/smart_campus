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

本地配置使用当前仓库 `data/raw/` 中的七份工作簿，输入路径相对于配置文件解析。手动运行默认在 `runs/` 下保留 8 个快照文件，并将独立网页的数据发布到 `src/campus_traffic/campus-map/public/data/`。自动验收运行 N01 → N02 工作流，检查任务根目录新增 8 个快照文件和 `description.json`，并验证快照损坏、重复运行和网页发布。未设置 `N01_TEST_CONFIG` 时跳过真实算例。`N01_TEST_BASELINE_DIR` 须指向含 `visualization/v6-scheduling.json` 的历史运行目录，测试会对照完整的 720 个窗口。

要保留本次验收的任务目录，将 `N01_TEST_ARTIFACT_DIR` 设为新的证据目录。联调样例取其 `task/` 根目录的九个文件。测试夹具另有平台日志和输入工作簿，交接时只复制快照清单、清单列出的七个文件和地图标识。页面操作与预期车辆数见[前端接入说明](../../src/campus_traffic/campus-map/README.md)。
