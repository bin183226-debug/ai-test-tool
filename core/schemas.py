"""
Pydantic 数据模型
用于校验 LLM 输出的结构化数据格式
"""

from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field


# ============================================================
#  测试用例 Schema
# ============================================================

class TestCase(BaseModel):
    """单个测试用例"""
    id: str = Field(..., description="用例编号，如 TC-001")
    name: str = Field(..., description="用例名称")
    description: str = Field(default="", description="用例描述")
    priority: str = Field(..., description="优先级: P0/P1/P2")
    method: str = Field(..., description="HTTP 方法")
    endpoint: str = Field(..., description="接口路径")
    expected_status: int = Field(..., description="期望状态码")
    assertions: List[str] = Field(default_factory=list, description="断言列表")
    test_code: str = Field(..., description="Pytest 测试代码")


class TestCasesSummary(BaseModel):
    """测试用例生成结果摘要"""
    total: int = Field(..., description="用例总数")
    by_priority: Dict[str, int] = Field(default_factory=dict, description="按优先级统计")
    by_method: Dict[str, int] = Field(default_factory=dict, description="按方法统计")
    coverage: str = Field(default="", description="覆盖说明")


class TestCasesResult(BaseModel):
    """测试用例生成完整结果"""
    __test__ = False
    test_cases: List[TestCase] = Field(..., description="测试用例列表")
    summary: TestCasesSummary = Field(..., description="摘要统计")


# ============================================================
#  测试数据 Schema
# ============================================================

class FieldData(BaseModel):
    """单个字段的测试数据"""
    valid: List[Any] = Field(default_factory=list, description="正常值")
    boundary: List[Any] = Field(default_factory=list, description="边界值")
    invalid: List[Any] = Field(default_factory=list, description="异常值")


class DataCombination(BaseModel):
    """数据组合"""
    model_config = {"extra": "allow"}  # 允许额外字段（各 API 的字段名不同）
    scenario: str = Field(..., description="场景标签")


class TestDataResult(BaseModel):
    """测试数据生成完整结果"""
    __test__ = False
    test_data_sets: Dict[str, FieldData] = Field(..., description="各字段测试数据")
    data_combinations: List[DataCombination] = Field(default_factory=list, description="数据组合")


# ============================================================
#  缺陷分析 Schema
# ============================================================

class DefectAnalysis(BaseModel):
    """缺陷分析结果"""
    error_type: str = Field(default="", description="错误类型")
    error_message: str = Field(default="", description="错误信息摘要")
    root_cause: str = Field(..., description="根本原因")
    impact: str = Field(default="", description="影响评估")
    fix_suggestions: List[str] = Field(default_factory=list, description="修复建议")
    related_test_cases: List[str] = Field(default_factory=list, description="相关用例")
    prevention: str = Field(default="", description="预防措施")


class DefectAnalysisResult(BaseModel):
    """缺陷分析完整结果"""
    defect_analysis: DefectAnalysis = Field(..., description="缺陷分析详情")
