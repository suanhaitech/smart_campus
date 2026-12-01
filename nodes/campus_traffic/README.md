# 校园交通节点

`vehicle_allocation.py` 为节点实现，`vehicle_allocation.json` 为单节点导出定义。节点 ID 为 `campus_traffic.vehicle_allocation`，通过 `from nodes.campus_traffic import catalog` 加载。

在平台工作流画布中，把【开始】的【存储】连到 N01 的【任务结果目录】。节点将计算产物和地图数据写到该目录下的 `campus_traffic/runs/application/completed/<run_id>/`，并在结果中返回 `schedule_csv` 和 `snapshot_dir`，二者均相对于任务结果目录。平台网页对 CSV 或快照目录的预览和下载取决于现有的结果展示能力。

打开平台结果查看器的【查看文件列表】，选择 `campus-map-<run_id>.png`。这是本次运行的校园线路配车地图，标有站点、三条线路和默认时段的配车数。图片保存在任务目录根部，文件名由结果字段 `map_image` 返回。图片中的英文字标可在无中文字体的容器中显示。

接入任务结果目录时，若未配置地图发布目录，地图数据保存在运行目录的 `visualization/`，结果中的 `map_url` 为 `null`。本地运行可省略【任务结果目录】。已有部署配置可以继续使用以下环境变量：

| 变量 | 平台配置 | 本地默认值（相对于仓库根目录） |
| --- | --- | --- |
| `CAMPUS_TRAFFIC_OUTPUT_ROOT` | 未连接【任务结果目录】时可指定可写输出目录 | `runs/` |
| `CAMPUS_TRAFFIC_MAP_DATA_DIR` | 计算容器可写的共享目录，由地图服务映射为 `/data/` | `src/campus_traffic/campus-map/public/data/` |
| `CAMPUS_TRAFFIC_MAP_URL` | 用户浏览器可访问的地图页面地址 | `http://127.0.0.1:5173/` |

配置地图发布目录后，地图服务从 `/data/snapshots/<run_id>/map-data-manifest.json` 加载本次快照。
