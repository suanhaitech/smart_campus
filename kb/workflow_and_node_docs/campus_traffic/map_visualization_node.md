# N02 校园地图可视化

N02 在 N01 完成后检查当前任务根目录的地图快照，并写入前端识别交互地图所需的标识。教学周、星期、时段与线路在结果页选择。节点 ID 为 `campus_traffic.map_visualization`，版本为 `2.0.0`。 [Python 实现](../../../nodes/campus_traffic/map_visualization.py) · [节点定义](../../../nodes/campus_traffic/map_visualization.json)

## 平台端口

| 方向 | 端口名 | 类型 | 连接和用途 |
| --- | --- | --- | --- |
| 输入 | `snapshot_manifest` | file | 连接 N01 同名输出。可传当前任务根目录中 `snapshot.json` 的绝对路径或相对路径 |
| 输入 | `storage` | file | 连接开始节点的存储端口，与 N01 共用同一任务目录 |
| 输出 | `description_file` | file | 返回 `<storage>/description.json` 的绝对路径，作为工作流结果 |

节点校验清单和七个配套文件的路径、大小、SHA-256、数据版本及站点与线路引用关系。校验通过后原子写入 `{"type":"campus-map"}`。新任务校验失败时会报告错误，结果目录中不会出现成功标识。在同一份有效快照上重复运行会得到相同的标识。 [快照校验](../../../src/campus_traffic/visualization/validate_snapshot.py)

## 用户打开结果时

平台根据当前 `task_id` 读取标识和快照，在结果页绘制地图。用户选择时段或线路后，网页更新车辆数、线路和站点。文件名及示例数据见[前端接入说明](../../../src/campus_traffic/campus-map/README.md)。平台工作流接线见[节点使用说明](../../../nodes/campus_traffic/README.md)。

如需为报告导出一张图片，可在仓库根目录激活 `campus-traffic` 环境，将下例的两个路径替换为实际路径。输出 PNG 可放在任务目录以外。

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
python -m campus_traffic.visualization.render_map_preview "<任务根目录>" "<图片输出路径>.png" --week 1 --day-of-week 1 --window-start 09:40 --line 2
```
