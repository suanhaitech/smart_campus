# 校园交通测试

迁移来源为 campus_traffic 仓库 develop 分支的 0846fa9。

在仓库根目录使用 `campus-traffic` 环境。手动运行算例并取得本次地图链接：

```powershell
python tests/campus_traffic/run_n01_example.py --config src/campus_traffic/configs/application.local.json
```

运行自动验收时，设置本地配置即可同时检查全学期配车基线：

```powershell
$env:N01_TEST_CONFIG = 'src/campus_traffic/configs/application.local.json'
$env:N01_TEST_BASELINE_DIR = '<基线运行目录的绝对路径>'
python -m unittest discover -s tests/campus_traffic -p test_n01_workflow.py -v
```

本地配置使用当前仓库 `data/raw/` 中的七份工作簿，输入路径相对于配置文件解析。手动运行默认将计算产物写入当前仓库的 `runs/`，将地图快照写入 `src/campus_traffic/campus-map/public/data/`。自动验收将临时目录连到【任务结果目录】，验证计算产物和地图数据。未设置 `N01_TEST_CONFIG` 时跳过真实算例，未设置 `N01_TEST_BASELINE_DIR` 时从当前仓库的原基线位置读取。基线目录仅供回归测试使用，手动运行算例只需要本地配置和输入工作簿。
