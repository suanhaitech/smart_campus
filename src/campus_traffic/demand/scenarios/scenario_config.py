"""显式活动参数；情景 ID 仅作为标签。"""
from dataclasses import dataclass
import math
SCENARIOS = {'S0': 0.0, 'S1': 0.2, 'S2': 0.4, 'S3': 0.6, 'S4': 0.8}

@dataclass(frozen=True)
class ScenarioConfig:
    id: str
    participation_rate: float
    meal_enabled: bool = True

def parse_scenario(document):
    if isinstance(document, str):
        if document not in SCENARIOS:
            raise ValueError(f'未知就餐情景：{document}')
        return ScenarioConfig(document, SCENARIOS[document], document != 'S0')
    if not isinstance(document, dict) or set(document) != {'id', 'meal'}:
        raise ValueError('情景必须包含 id 和 meal')
    label, meal = document['id'], document['meal']
    if not isinstance(label, str) or not label or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in label):
        raise ValueError('情景 id 仅允许字母、数字、下划线与连字符')
    if not isinstance(meal, dict) or set(meal) != {'enabled','participation_rate'} or type(meal['enabled']) is not bool:
        raise ValueError('meal 必须包含 enabled 和 participation_rate')
    rate=meal['participation_rate']
    if isinstance(rate,bool) or not isinstance(rate,(int,float)) or not math.isfinite(rate) or not 0 <= rate <= 1:
        raise ValueError('就餐比例必须在 0—1 之间')
    if not meal['enabled'] and rate != 0:
        raise ValueError('禁用就餐时比例必须为零')
    return ScenarioConfig(label,float(rate),meal['enabled'])
