"""每个情景均从同一份只读课程基准人流独立构建。"""
from .build_meal_flows import build_activity_result
from .scenario_config import ScenarioConfig

def build_scenario_flows(course_flows, timeline, dorm_distribution, locations, road_nodes, road_edges, config: ScenarioConfig):
    return build_activity_result(course_flows, timeline, dorm_distribution, locations, road_nodes, road_edges, config)
