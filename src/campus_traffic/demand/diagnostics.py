from __future__ import annotations
from typing import Sequence



class InputReadError(RuntimeError):
    """包含结构化校验问题的输入读取异常。"""

    def __init__(self, issue: dict[str, str]) -> None:
        super().__init__(issue["error_message"])
        self.issue = issue

class BlockingValidationError(RuntimeError):
    """阻止结果发布的阻断性问题集合。"""

    def __init__(self, issues: Sequence[dict[str, str]]) -> None:
        super().__init__(f"发现 {len(issues)} 个阻断性校验问题")
        self.issues = list(issues)

class StatisticsInputError(InputReadError):
    """相应处理阶段读取输入失败时抛出的异常。"""

class StatisticsValidationError(RuntimeError):
    """阻止统计汇总发布的校验问题。"""

    def __init__(self, issues: Sequence[dict[str, str]]) -> None:
        super().__init__(f"发现 {len(issues)} 个阻断性统计校验问题")
        self.issues = list(issues)

class AnalysisInputError(InputReadError):
    """相应处理阶段读取输入失败时抛出的异常。"""
