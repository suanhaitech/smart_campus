# 校园交通节点

`vehicle_allocation.py` 为节点实现，`vehicle_allocation.json` 为单节点导出定义。节点 ID 为 `campus_traffic.vehicle_allocation`，通过 `from nodes.campus_traffic import catalog` 加载。

只读挂载场景仓库时，在启动计算任务的环境中设置以下变量：

| 变量 | 平台配置 | 本地默认值（相对于仓库根目录） |
| --- | --- | --- |
| `CAMPUS_TRAFFIC_OUTPUT_ROOT` | 容器内任务可写目录下的 `runs` 子目录，例如 `${docker_file_path}/runs`，由任务启动器填入实际路径 | `runs/` |
| `CAMPUS_TRAFFIC_MAP_DATA_DIR` | 计算容器可写的共享目录，由地图服务映射为 `/data/` | `src/campus_traffic/campus-map/public/data/` |
| `CAMPUS_TRAFFIC_MAP_URL` | 用户浏览器可访问的地图页面地址 | `http://127.0.0.1:5173/` |

任务完成后，计算产物位于输出根目录的 `application/completed/<run_id>/`，地图服务从 `/data/snapshots/<run_id>/map-data-manifest.json` 加载本次快照。
