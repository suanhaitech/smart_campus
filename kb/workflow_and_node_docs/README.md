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

- [N01 校园交通分析与车辆配置](campus_traffic/vehicle_allocation_node.md)
- [N02 校园地图可视化](campus_traffic/map_visualization_node.md)

## 关联目录

- [专业知识主题](../topics/README.md)
- [共享知识](../shared/README.md)
