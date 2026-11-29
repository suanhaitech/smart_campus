"""可视化来源预检与完整应用有效配置。"""
from campus_traffic.file_io import filesystem_path

from dataclasses import dataclass
from pathlib import Path
from importlib.util import find_spec
from .run_config import ConfigError, parse_preprocessing_config
from .execute_stage import sha256_file
from .config_document import read_run_document,parse_config_value


@dataclass(frozen=True)
class ApplicationRunConfig:
    config_path: Path
    preprocessing: object
    route_table: Path
    scenario: object
    model: object
    scheduling: object
    source_hashes: dict
    kind: str = "application"
    config_source: dict | None = None

    @property
    def output_root(self):
        return self.preprocessing.output_root

    def snapshot(self):
        raw = self.preprocessing.snapshot()
        return {
            "schema_version": 1,
            "inputs": {**raw["inputs"], "route_table": str(self.route_table)},
            "student_sheet": raw["student_sheet"],
            "scenario": {
                "id": self.scenario.id,
                "meal": {
                    "enabled": self.scenario.meal_enabled,
                    "participation_rate": self.scenario.participation_rate,
                },
            },
            "demand_model": self.model.snapshot(),
            "scheduling": self.scheduling.snapshot(),
            "output_root": str(self.output_root),
            "publication": {"enabled": False},
            "artifact_roots": {
                "preprocessing": "base_data",
                "demand": "demand",
                "scheduling": "scheduling",
                "visualization": "visualization",
            },
        }


def _resolve(value, root):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("路径必须为非空字符串")
    return (root / Path(value)).resolve()


def load_application_config(path):
    from campus_traffic.demand.scenarios.scenario_config import parse_scenario
    from campus_traffic.demand.prediction.demand_model_config import parse_demand_model
    from campus_traffic.scheduling.scheduling_config import SchedulingConfig

    path = Path(path).resolve()
    try:
        doc,config_source=read_run_document(path)
        required = {
            "schema_version",
            "inputs",
            "student_sheet",
            "route_table",
            "output_root",
        }
        if required - set(doc) or set(doc) - (
            required | {"scenario", "demand_model", "scheduling", "publication"}
        ):
            raise ValueError("应用配置字段不匹配")
        pre = parse_preprocessing_config(
            {
                k: doc[k]
                for k in ("schema_version", "inputs", "student_sheet", "output_root")
            },
            path,
        )
        route = _resolve(doc["route_table"], path.parent)
        if not filesystem_path(route).is_file() or route.is_relative_to(pre.output_root):
            raise ValueError("线路输入不存在或位于输出目录中")
        if find_spec("fealpy") is None or find_spec("matplotlib") is None:
            raise ValueError("应用需要真实 FEALPy 与绘图依赖")
        scene = parse_config_value(parse_scenario,doc.get("scenario", "S2"),"demand.scenarios",config_source)
        model = parse_config_value(parse_demand_model,doc.get("demand_model", {}),"demand.model",config_source)
        schedule = parse_config_value(SchedulingConfig.from_dict,doc.get("scheduling", {}),"scheduling",config_source)
        files = [Path(p) for p in pre.snapshot()["inputs"].values()] + [route]
        publication = doc.get("publication", {})
        if not isinstance(publication, dict) or set(publication) - {"enabled", "data_dir"} or publication.get("enabled", False) is not False:
            raise ValueError("本应用仅生成快照，publication.enabled 须为 false")
        return ApplicationRunConfig(
            path, pre, route, scene, model, schedule, {p: sha256_file(p) for p in files},config_source=config_source
        )
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
        raise ConfigError(f"应用配置错误：{error}") from error
