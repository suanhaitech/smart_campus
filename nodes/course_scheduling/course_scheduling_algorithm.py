import sys
from numbers import Integral
from pathlib import Path

from cgraph.library import DataPort, ExeNodeType


class CourseSchedulingAlgorithmNode(ExeNodeType):
    id = "course_scheduling.CourseSchedulingAlgorithmNode"
    version = "1.0.0"
    display_name = "执行排课算法"
    description = "根据排课模型参数执行优化，输出最佳排课解、适应度和排课模型。"
    category = "optimization.algorithm"
    tags = ("optimization", "course scheduling", "metaheuristic")

    inputs = (
        DataPort(
            name="options",
            display_name="排课模型参数",
            dtype="any",
            semantic_type="none",
            description="CourseProblemBuildNode 输出的 TimetableOptions 对象。",
            extensions={"why_no_default": "必须接收数据构建节点提供的排课模型参数。"},
        ),
        DataPort(
            name="population_size",
            display_name="种群规模",
            dtype="int",
            semantic_type="int",
            description="参与优化的个体数量，必须是至少为 12 的偶数。",
            default=100,
            minimum=50,
        ),
        DataPort(
            name="max_iterations",
            display_name="最大迭代次数",
            dtype="int",
            semantic_type="int",
            description="优化算法的最大迭代次数。",
            default=1000,
            minimum=1,
        ),
    )

    outputs = (
        DataPort(
            name="optimal_sol",
            display_name="最优解",
            dtype="tensor",
            semantic_type="float",
            description="优化算法找到的最佳排课解。",
        ),
        DataPort(
            name="optimal_val",
            display_name="最优适应度值",
            dtype="float",
            semantic_type="float",
            description="最佳排课解对应的适应度值。",
        ),
        DataPort(
            name="scheduling",
            display_name="排课模型",
            dtype="any",
            semantic_type="none",
            description="供输出课表节点解码最优解和分配教室的 TimetableV3 对象。",
        ),
    )

    extensions = {
        "semantic_role": "compute",
        "physics_domains": "general",
        "constraints": {},
    }

    @staticmethod
    def run(options, population_size: int, max_iterations: int):
        """使用 CourseProblemBuildNode 输出的模型参数求解排课问题。"""
        # 交叉策略两两配对，且按种群规模的 5% 取整生成非空小组。
        if not isinstance(population_size, Integral) or population_size < 50 or population_size % 2:
            raise ValueError("population_size 必须是至少为 50 的偶数。")
        if isinstance(max_iterations, bool) or not isinstance(max_iterations, Integral) or max_iterations < 1:
            raise ValueError("max_iterations 必须是正整数。")

        project_root = str(Path(__file__).resolve().parents[2])
        if project_root not in sys.path:
            sys.path.insert(0, project_root)

        from fealpy.opt import initialize, opt_alg_options

        from src.course_scheduling.kangaroo_escape_opt import HybridCrossoverKangarooEscapeOpt
        from src.course_scheduling.timetable_v3 import TimetableV3

        scheduling = TimetableV3(options)
        lb, ub = scheduling.get_bounds()
        dimension = options.problem.n_course
        initial_population = initialize(population_size, dimension, ub, lb)
        optimizer_options = opt_alg_options(
            initial_population,
            scheduling.evaluate,
            (lb, ub),
            population_size,
            MaxIters=max_iterations,
        )
        optimizer = HybridCrossoverKangarooEscapeOpt(optimizer_options)
        optimizer.run()

        return optimizer.gbest, optimizer.gbest_f, scheduling
