"""输入配置版本适配；业务参数仍由所属模块解析。"""

from __future__ import annotations
from campus_traffic.file_io import filesystem_path
import json
import hashlib
from pathlib import Path


class ConfigError(ValueError):
    """配置结构、参数或来源不满足运行要求。"""


def _fields(value, allowed, required, label):
    if not isinstance(value, dict):
        raise ConfigError(f"{label} 必须是对象")
    unknown = set(value) - set(allowed)
    missing = set(required) - set(value)
    if unknown or missing:
        raise ConfigError(
            f"{label} 字段不匹配；未知 {sorted(unknown)}，缺少 {sorted(missing)}"
        )
    return value


def _section(document, name, allowed, required=()):
    return _fields(document.get(name, {}), allowed, required, name)


def _single_scenario(document):
    demand = _section(document, "demand", {"scenarios", "model"})
    scenarios = demand.get("scenarios", ["S2"])
    if not isinstance(scenarios, list) or len(scenarios) != 1:
        raise ConfigError("demand.scenarios 需要一个应用情景")
    return scenarios[0]


def parse_config_value(parser, value, label, source):
    try:
        return parser(value)
    except (ValueError, TypeError, KeyError, RuntimeError) as error:
        if source["schema_version"] == 2:
            raise ConfigError(f"{label}: {error}") from error
        raise


def read_run_document(path):
    path = Path(path).resolve()
    try:
        data = filesystem_path(path).read_bytes()
        document = json.loads(data.decode("utf-8-sig"))
    except (OSError, UnicodeError, ValueError) as error:
        raise ConfigError(f"无法读取配置 {path}：{error}") from error
    if not isinstance(document, dict):
        raise ConfigError("配置必须是 JSON 对象")
    version = document.get("schema_version")
    if type(version) is not int or version not in (1, 2):
        raise ConfigError("schema_version 只支持整数 1 或 2")
    metadata = {
        "path": str(path),
        "schema_version": version,
        "kind": document.get("kind", "application"),
        "sha256": hashlib.sha256(data).hexdigest(),
        "cli_selection": {},
    }
    if version == 1:
        return document, metadata
    from .run_config import INPUT_NAMES

    _fields(
        document,
        {
            "schema_version",
            "kind",
            "inputs",
            "preprocessing",
            "demand",
            "scheduling",
            "output_root",
            "publication",
        },
        {"schema_version", "kind", "output_root"},
        "配置",
    )
    if document["kind"] != "application":
        raise ConfigError("kind 必须是 application")
    inputs = _section(document, "inputs", (*INPUT_NAMES, "route_table"), (*INPUT_NAMES, "route_table"))
    preprocessing = _section(document, "preprocessing", {"student_sheet"}, {"student_sheet"})
    output = {
        "schema_version": 1,
        "output_root": document["output_root"],
        "inputs": {name: inputs[name] for name in INPUT_NAMES},
        "student_sheet": preprocessing["student_sheet"],
        "route_table": inputs["route_table"],
        "scenario": _single_scenario(document),
        "demand_model": document.get("demand", {}).get("model", {}),
        "scheduling": document.get("scheduling", {}),
        "publication": document.get("publication", {}),
    }
    return output, metadata
