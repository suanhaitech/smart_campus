# 校园交通节点

节点通过 `from nodes.campus_traffic import catalog` 加载，平台使用同名 JSON 节点定义。

| 节点 | ID | 版本 | 产物 |
| --- | --- | --- | --- |
| N01 校园交通分析与车辆配置 | `campus_traffic.vehicle_allocation` | `3.0.0` | 本次运行的 8 个地图快照文件 |
| N02 校园地图可视化 | `campus_traffic.map_visualization` | `1.0.0` | `campus-map.png` 和 `description.json` |

修改节点类后，在仓库根目录运行 `python tools/export_node_json.py --clean` 重新生成节点定义，并用 `python tools/export_node_json.py --check` 检查同步情况。运行环境使用项目声明的 `cgraph==0.1.0`。

## 平台工作流

按 [联调参考工作流](../../tests/workflows/campus_traffic_map.json) 接线。旧画布原先从 N01 的 `result.map_image` 取图时，先刷新节点定义，再将最终输出接到 N02。

1. 将【开始】的【存储】连到 N01 和 N02 的【任务结果目录】，再把七份工作簿连到 N01。
2. 将 N01 的【校园交通快照清单】连到 N02 的同名输入，并把 N01 的执行出口连到 N02 的执行入口。
3. 将 N02 的【校园配车地图】作为工作流的最终输出。在 N02 面板选择教学周、星期、时段和线路，保存后运行。`all` 表示全部线路，星期 `1` 表示周一，`5` 表示周五。

默认图显示第 1 周周一 07:30–08:00 的全部线路。选单条线路时，图中保留校园底图，只画该线路及其服务站点。N02 将 `campus-map.png` 和 `description.json` 写到任务目录根部。N01 只把 8 个快照文件写入 `campus_traffic/runs/completed/<run_id>/visualization/`。分时配车数据见快照中的 `v6-scheduling.json`。

图片沿用校园地图网页的道路节点、教学楼、宿舍区、食堂图标与地名，配合线路、站点及所选时段的配车摘要。教学周、星期、时段和线路仍在 N02 节点面板设置。无系统中文字体时使用随包提供的字体，生僻地名字符缺失时显示地点编号。

## 独立运行 N01

接入任务结果目录时，若未配置地图发布目录，地图数据保存在运行目录的 `visualization/`，结果中的 `map_url` 为 `null`。本地运行可省略【任务结果目录】。已有部署配置可以继续使用以下环境变量：

| 变量 | 平台配置 | 本地默认值（相对于仓库根目录） |
| --- | --- | --- |
| `CAMPUS_TRAFFIC_OUTPUT_ROOT` | 未连接【任务结果目录】时可指定可写输出目录 | `runs/` |
| `CAMPUS_TRAFFIC_MAP_DATA_DIR` | 计算容器可写的共享目录，由地图服务映射为 `/data/` | `src/campus_traffic/campus-map/public/data/` |
| `CAMPUS_TRAFFIC_MAP_URL` | 用户浏览器可访问的地图页面地址 | `http://127.0.0.1:5173/` |

地图发布目录须与平台任务结果目录分开。配置地图发布目录后，地图服务从 `/data/snapshots/<run_id>/map-data-manifest.json` 加载本次快照。
