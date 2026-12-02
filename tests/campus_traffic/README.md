# 校园交通测试

迁移来源为 campus_traffic 仓库 develop 分支的 0846fa9。

在仓库根目录使用 `campus-traffic` 环境。手动运行算例并取得本次地图链接：

```powershell
python tests/campus_traffic/run_n01_example.py --config src/campus_traffic/configs/application.local.json
```

运行自动验收时，设置本地配置即可同时检查全学期配车基线：

```powershell
python tools/export_node_json.py --check
$env:N01_TEST_CONFIG = 'src/campus_traffic/configs/application.local.json'
$env:N01_TEST_BASELINE_DIR = '<基线运行目录的绝对路径>'
python -m unittest discover -s tests/campus_traffic -p test_n01_workflow.py -v
```

本地配置使用当前仓库 `data/raw/` 中的七份工作簿，输入路径相对于配置文件解析。手动运行默认将计算产物写入当前仓库的 `runs/`，将地图快照写入 `src/campus_traffic/campus-map/public/data/`。自动验收运行 N01 → N02 工作流，逐项比较全学期配车结果，并验证默认地图、切换时段、单线路筛选和损坏快照处理。临时任务目录中只应有一张 PNG。未设置 `N01_TEST_CONFIG` 时跳过真实算例，未设置 `N01_TEST_BASELINE_DIR` 时从当前仓库的原基线位置读取。

如需保留本次验收证据，设置 `N01_TEST_ARTIFACT_DIR` 为 `runs/validation/campus_traffic_map/` 下的新目录。测试保留 `task/` 中的完整结果和三张地图对照图。如需同时保存日志，先创建证据目录，再在测试命令末尾加 `2>&1 | Tee-Object -FilePath <日志路径>`。
