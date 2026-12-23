# 工作流与计算节点文档

本目录按主题收录工作流设计和计算节点说明，描述工作流组织、节点职责及接口。研发文档与依赖的知识点相互引用。

## 组织方式

后续新增研发文档按以下结构组织。

```text
workflow_and_node_docs/
├── README.md
└── <主题>/
    ├── README.md
    ├── <工作流设计>.md
    ├── <节点名称>_node.md
    └── …
```

各节点的说明独立成篇。已建立[校园交通主题](campus_traffic/README.md)。

## 工作流文档索引

- [校园配车地图工作流设计](campus_traffic/campus_traffic_workflow_design.md)

## 计算节点文档索引

### 四节点串行设计（待实现）

- [N01 校园交通数据预处理](campus_traffic/preprocessing_node.md)
- [N02 校园乘车需求预测](campus_traffic/demand_prediction_node.md)
- [N03 校园车辆优化分配](campus_traffic/fleet_allocation_node.md)
- [N04 校园地图可视化](campus_traffic/map_visualization_node.md)

### 现有双节点接口

- [原 N01 校园交通分析与车辆配置](campus_traffic/vehicle_allocation_node.md)
- [原 N02 校园地图可视化，复用为 N04](campus_traffic/map_visualization_node.md)

## 关联目录

- [专业知识主题](../topics/README.md)
- [共享知识](../shared/README.md)
