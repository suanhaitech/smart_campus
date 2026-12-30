from cgraph.library import DataPort, ExeNodeType


class CourseSchedulingRepairNode(ExeNodeType):
    id = "course_scheduling.CourseSchedulingRepairNode"
    version = "1.0.0"
    display_name = "修复排课冲突"
    description = "按课次修复最优解中的排课冲突，输出修复结果和原排课模型。"
    category = "optimization.algorithm"
    tags = ("course scheduling", "repair")
    extensions = {"semantic_role": "compute", "physics_domains": "general", "constraints": {}}

    inputs = (
        DataPort(
            name="scheduling",
            display_name="排课模型",
            dtype="any",
            semantic_type="none",
            description="执行排课算法节点输出的 TimetableV3 对象。",
            extensions={"why_no_default": "需要本次求解使用的排课模型。"},
        ),
        DataPort(
            name="optimal_sol",
            display_name="最优解",
            dtype="tensor",
            semantic_type="float",
            description="优化器返回的最优解 optimizer.gbest。",
            extensions={"why_no_default": "需要本次求解得到的最佳排课解。"},
        ),
    )
    outputs = (
        DataPort(
            name="scheduling",
            display_name="排课模型",
            dtype="any",
            semantic_type="none",
            description="原样传递本次求解使用的 TimetableV3 对象。",
        ),
        DataPort(
            name="repair_result",
            display_name="修复结果",
            dtype="any",
            semantic_type="none",
            description="包含修复后的课次时间、冲突统计和修复失败明细。",
        ),
    )

    @staticmethod
    def run(*, scheduling, optimal_sol):
        from src.course_scheduling.repair_engine import RepairEngine

        repair_result = RepairEngine(scheduling).repair(optimal_sol)
        return {"scheduling": scheduling, "repair_result": repair_result}
