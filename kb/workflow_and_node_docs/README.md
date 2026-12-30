# 工作流与计算节点文档

本目录按主题收录工作流设计和计算节点说明，描述工作流组织、节点职责及接口。研发文档与依赖的知识点相互引用。

## 组织方式

排课系统将节点说明集中在 `compute_nodes/`，校园交通沿用主题内平铺的结构。

```text
workflow_and_node_docs/
├── README.md
├── campus_traffic/
└── course_scheduling/
    ├── README.md
    ├── workflow_design.md
    ├── course_scheduling_workflow.svg
    └── compute_nodes/
        ├── README.md
        └── <节点名称>.md
```

各节点的说明独立成篇。主题入口为[排课系统](course_scheduling/README.md)和[校园交通](campus_traffic/README.md)。

## 工作流文档索引

- [智慧校园排课系统工作流设计](course_scheduling/workflow_design.md) · [六节点工作流图](course_scheduling/course_scheduling_workflow.svg)
- [校园配车地图工作流设计](campus_traffic/campus_traffic_workflow_design.md)

## 计算节点文档索引

### 排课系统六节点流程

[节点索引与公共约定](course_scheduling/compute_nodes/README.md)

- [N01 读取排课文件](course_scheduling/compute_nodes/course_file_read.md)
- [N02 准备排课数据](course_scheduling/compute_nodes/course_data_load.md)
- [N03 构建排课问题](course_scheduling/compute_nodes/course_problem_build.md)
- [N04 执行排课算法](course_scheduling/compute_nodes/course_scheduling_algorithm.md)
- [N05 修复排课冲突](course_scheduling/compute_nodes/course_scheduling_repair.md)
- [N06 输出课表](course_scheduling/compute_nodes/course_timetable_export.md)

### 校园交通四节点串行设计（待实现）

- [N01 校园交通数据预处理](campus_traffic/preprocessing_node.md)
- [N02 校园乘车需求预测](campus_traffic/demand_prediction_node.md)
- [N03 校园车辆优化分配](campus_traffic/fleet_allocation_node.md)
- [N04 校园地图可视化](campus_traffic/map_visualization_node.md)

### 校园交通现有双节点接口

- [原 N01 校园交通分析与车辆配置](campus_traffic/vehicle_allocation_node.md)
- [原 N02 校园地图可视化，复用为 N04](campus_traffic/map_visualization_node.md)

## 关联目录

- [专业知识主题](../topics/README.md)
- [共享知识](../shared/README.md)
