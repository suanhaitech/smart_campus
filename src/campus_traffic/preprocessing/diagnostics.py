"""共用诊断记录结构；分类及说明文字由各业务步骤定义。"""
from __future__ import annotations
from campus_traffic.contracts import VALIDATION_COLUMNS as VALIDATION_COLUMNS, VALIDATION_IDENTITY_COLUMNS as VALIDATION_IDENTITY_COLUMNS, make_issue as contract_issue

def make_issue(*, stage: str, record_type: str, error_type: str, error_message: str, source_id: str='', action: str) -> dict[str, str]:
    return contract_issue(record_type, error_type, error_message, stage=stage, source_id=source_id, action=action)

class PreprocessingError(ValueError):

    def __init__(self, issues: list[dict[str, str]] | dict[str, str]):
        self.issues = [issues] if isinstance(issues, dict) else issues
        self.stage = self.issues[0]['stage'] if self.issues else 'preprocessing'
        super().__init__('; '.join((row['error_message'] for row in self.issues)))

def require_valid(issues: list[dict[str, str]]) -> None:
    if issues:
        raise PreprocessingError(issues)

__all__ = ["VALIDATION_COLUMNS", "VALIDATION_IDENTITY_COLUMNS", "make_issue", "PreprocessingError", "require_valid"]
