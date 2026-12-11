# 校园交通节点

节点通过 `from nodes.campus_traffic import catalog` 加载，平台使用同名 JSON 节点定义。

| 节点 | ID | 版本 | 产物 |
| --- | --- | --- | --- |
| N01 校园交通分析与车辆配置 | `campus_traffic.vehicle_allocation` | `3.0.0` | 本次运行的 8 个地图快照文件 |
| N02 校园地图可视化 | `campus_traffic.map_visualization` | `2.0.0` | 交互地图标识 `description.json` |

修改节点类后，在仓库根目录运行 `python tools/export_node_json.py --clean` 重新生成节点定义，并用 `python tools/export_node_json.py --check` 检查同步情况。运行环境使用项目声明的 `cgraph==0.1.0`。

## 平台工作流

「智慧校园交通」应用使用[校园交通工作流](../../workflows/2127935765332758528/graph.json)。自建画布可对照[联调样例](../../tests/workflows/campus_traffic_map.json)接线。

1. 将【开始】的【存储】连到 N01 和 N02 的【任务结果目录】，再把七份工作簿连到 N01。
2. 将 N01 的【校园交通快照清单】连到 N02 的同名输入，并把 N01 的执行出口连到 N02 的执行入口。
3. 刷新 N02 定义，接出文件端口 `description_file`。应用提交页提供七份输入工作簿，教学周、星期、时段和线路由用户打开结果页后选择。

N01 在任务根目录写入 8 个快照文件，N02 校验成功后写入 `description.json`。平台按 `task_id` 读取这九个文件，选择 `campus-map` 组件展示结果。文件格式、默认窗口和样例见[前端接入说明](../../src/campus_traffic/campus-map/README.md)。


## 独立运行 N01

接入任务结果目录且未配置地图发布目录时，`map_url` 为 `null`。本地运行可省略【任务结果目录】，快照将保存到 `runs/completed/<run_id>/visualization/`。已有部署配置可以继续使用以下环境变量：

| 变量 | 平台配置 | 本地默认值（相对于仓库根目录） |
| --- | --- | --- |
| `CAMPUS_TRAFFIC_OUTPUT_ROOT` | 未连接【任务结果目录】时可指定可写输出目录 | `runs/` |
| `CAMPUS_TRAFFIC_MAP_DATA_DIR` | 计算容器可写的共享目录，由地图服务映射为 `/data/` | `src/campus_traffic/campus-map/public/data/` |
| `CAMPUS_TRAFFIC_MAP_URL` | 用户浏览器可访问的地图页面地址 | `http://127.0.0.1:5173/` |

地图发布目录须与平台任务结果目录分开。配置地图发布目录后，地图服务从 `/data/snapshots/<run_id>/map-data-manifest.json` 加载本次快照。
