# 校园交通工作流与计算节点文档

四节点串行方案已在本地实现，见[运行说明](../../../nodes/campus_traffic/README.md)。接入现有应用时请使用双节点接口。

## 工作流文档索引

- [天工标准工作流与节点接口](../../07_capabilities_workflows/campus_traffic/workflow_design.md)
- [四节点本地验收报告](../../../validations/campus_traffic/README.md)

- [校园配车地图工作流设计](campus_traffic_workflow_design.md)

## 计算节点文档索引

### 四节点串行工作流（本地）

- [N01 校园交通数据预处理](preprocessing_node.md)
- [N02 校园乘车需求预测](demand_prediction_node.md)
- [N03 校园车辆优化分配](fleet_allocation_node.md)
- [N04 校园地图可视化](map_visualization_node.md)

### 现有双节点接口

- [原 N01 校园交通分析与车辆配置](vehicle_allocation_node.md)
- [原 N02 校园地图可视化，复用为 N04](map_visualization_node.md)

## 关联目录

- [工作流与计算节点文档](../README.md)
- [校园交通专业知识](../../topics/campus_traffic/README.md)
- [校园配车地图工作流验证与验收报告](../../../validations/campus_traffic_map_validation_acceptance_report.md)

## 规范与验证

- 节点注册、属性和输出遵守 CGraph 节点库协议。修改节点类后，用 `python tools/export_node_json.py --clean` 同步导出，使用 `python tools/export_node_json.py --check` 检查定义。 [节点开发规范导航](https://github.com/suanhaitech/tiangong/blob/develop/guides/节点开发规范导航.md) · [节点库协议](https://github.com/suanhaitech/tiangong/blob/develop/kb/explanation/node-library-protocol.md)
- 节点分类按主职责和主产物确定，属性与输出沿用导出的类型、显示名称及默认值。 [节点分类定义](https://github.com/suanhaitech/tiangong/blob/develop/kb/reference/node_taxonomy_definition.md) · [计算节点文档规范](https://github.com/suanhaitech/tiangong/blob/develop/kb/explanation/compute_node_documentation_spec.md)
- 自定义场景节点的接口检查、异常用例和双节点端到端验证由现有测试覆盖。 [校园交通测试与复现](../../../tests/campus_traffic/README.md) · [工作流验证与验收报告](../../../validations/campus_traffic_map_validation_acceptance_report.md)
