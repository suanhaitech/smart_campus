"""解析应用所用的预处理配置。"""
from __future__ import annotations
from campus_traffic.file_io import filesystem_path
from dataclasses import dataclass, asdict
from pathlib import Path
from campus_traffic.preprocessing.prepare_data import SpatialInputs, CourseInputs

INPUT_NAMES = ('course_schedule', 'student_data', 'locations', 'road_nodes', 'road_edges', 'xiaobai_stops')

from .config_document import ConfigError as ConfigError

@dataclass(frozen=True)
class RunConfig:
    config_path: Path
    spatial: SpatialInputs
    courses: CourseInputs
    output_root: Path
    config_source: dict | None = None

    def snapshot(self) -> dict:
        inputs = {**asdict(self.spatial), **asdict(self.courses)}
        sheet = inputs.pop('student_sheet')
        return {'schema_version': 1, 'inputs': {name: str(inputs[name]) for name in INPUT_NAMES}, 'student_sheet': sheet, 'output_root': str(self.output_root), 'config_path': str(self.config_path)}


def parse_preprocessing_config(document, path):
    path=Path(path).resolve()
    if not isinstance(document, dict):
        raise ConfigError('配置必须是 JSON 对象')
    required = {'schema_version', 'inputs', 'student_sheet', 'output_root'}
    if set(document) != required:
        raise ConfigError(f'配置字段不匹配；缺少：{sorted(required-set(document))}，未知：{sorted(set(document)-required)}')
    if type(document['schema_version']) is not int or document['schema_version'] != 1:
        raise ConfigError('预处理配置 schema_version 只支持 1')
    inputs = document['inputs']
    if not isinstance(inputs, dict) or set(inputs) != set(INPUT_NAMES):
        raise ConfigError('inputs 必须包含且仅包含六类预处理输入')
    def resolve(value, label):
        if not isinstance(value, str) or not value.strip():
            raise ConfigError(f'{label} 必须是非空路径')
        p = Path(value)
        return (p if p.is_absolute() else path.parent / p).resolve()
    inputs = {name: resolve(inputs[name], name) for name in INPUT_NAMES}
    if len(set(inputs.values())) != len(inputs):
        raise ConfigError('输入路径不能重复')
    missing = [str(p) for p in inputs.values() if not filesystem_path(p).is_file()]
    if missing:
        raise ConfigError('输入文件不存在：' + '; '.join(missing))
    sheet = document['student_sheet']
    if not isinstance(sheet, str) or not sheet.strip():
        raise ConfigError('student_sheet 必须是非空字符串')
    output = resolve(document['output_root'], 'output_root')
    if any(p.is_relative_to(output) for p in [*inputs.values(), path]):
        raise ConfigError('输出目录不能包含输入文件或配置')
    return RunConfig(path, SpatialInputs(*(inputs[name] for name in ['locations', 'road_nodes', 'road_edges', 'xiaobai_stops'])), CourseInputs(inputs['course_schedule'], inputs['student_data'], sheet.strip()), output)
