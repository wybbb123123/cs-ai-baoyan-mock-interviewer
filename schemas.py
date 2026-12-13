from typing import List, Literal, Optional
from pydantic import BaseModel, Field


StageId = Literal[
    "english",
    "research",
    "foundation",
    "algorithm",
    "boundary",
]

STAGE_ORDER: List[StageId] = [
    "english",
    "research",
    "foundation",
    "algorithm",
    "boundary",
]

# 每串固定追问层数（由代码写死，不交给模型判断“本串是否过关”）
STAGE_SPECS = {
    "english": {
        "index": 1,
        "label": "英文突袭",
        "max_followups": 0,
        "recommended_seconds": 150,
    },
    "research": {
        "index": 2,
        "label": "科研/项目深挖",
        "max_followups": 2,
        "recommended_seconds": 180,
    },
    "foundation": {
        "index": 3,
        "label": "数学/AI/CS 基础",
        "max_followups": 1,
        "recommended_seconds": 150,
    },
    "algorithm": {
        "index": 4,
        "label": "口头算法思路",
        "max_followups": 1,
        "recommended_seconds": 180,
    },
    "boundary": {
        "index": 5,
        "label": "压力与诚实边界",
        "max_followups": 0,
        "recommended_seconds": 120,
    },
}


class InterviewConfig(BaseModel):
    peer_match: Literal["same_field", "cross_field"] = "same_field"
    pressure_mode: Literal["strict", "guided"] = "strict"
    english_mode: Literal["research_en", "abstract_translate", "self_intro"] = "research_en"
    minefield_tags: List[str] = Field(default_factory=list, max_length=5)
    pending_mistakes: List[str] = Field(default_factory=list, max_length=5)
    recent_asked_questions: List[str] = Field(default_factory=list, max_length=20)


class QATurn(BaseModel):
    stage: StageId
    followup_index: int = Field(ge=0, le=3)
    question: str
    answer: str = ""
    elapsed_seconds: int = 0
    overtime_seconds: int = 0


class InterviewNextRequest(BaseModel):
    resume: str = Field(min_length=20, max_length=12000)
    ppt_notes: str = Field(default="", max_length=8000)
    config: InterviewConfig = Field(default_factory=InterviewConfig)
    stage: StageId = "english"
    followup_index: int = Field(default=0, ge=0, le=3)
    history: List[QATurn] = Field(default_factory=list, max_length=20)


class ChecklistItem(BaseModel):
    id: str = Field(min_length=1, max_length=32)
    category: str = Field(min_length=1, max_length=40, description="短类别提示，如：卡点定位、排查假设、方案取舍")
    criterion: str = Field(min_length=4, max_length=350, description="仅凭回答文本即可客观判定的具体得分点")
    initial_passed: bool
    initial_reason: str = Field(min_length=2, max_length=400)


class FactCheckResult(BaseModel):
    has_private_materials: bool = False
    missed_highlights: List[str] = Field(default_factory=list, max_length=5)
    potential_exaggerations: List[str] = Field(default_factory=list, max_length=5)


class ThreadDiagnosisRaw(BaseModel):
    professor_verdict: str = Field(min_length=4, max_length=500)
    key_question: str = Field(min_length=4, max_length=2500)
    key_answer: str = Field(min_length=1, max_length=4000)
    weak_quotes: List[str] = Field(default_factory=list, max_length=5)
    rewrite_direction: str = Field(min_length=6, max_length=1500)
    checklist: List[ChecklistItem] = Field(min_length=2, max_length=5)
    fact_check: FactCheckResult = Field(default_factory=FactCheckResult)


class ThreadDiagnosisResponse(ThreadDiagnosisRaw):
    stage: StageId
    stage_label: str
    passed_count: int
    total_count: int
    verdict: Literal["passed", "failed"]
    needs_retry: bool


class DiagnoseThreadRequest(BaseModel):
    resume: str = Field(min_length=20, max_length=12000)
    ppt_notes: str = Field(default="", max_length=8000)
    private_materials: str = Field(default="", max_length=15000)
    stage: StageId
    turns: List[QATurn] = Field(min_length=1, max_length=5)


class DiagnoseSummaryRequest(BaseModel):
    diagnoses: List[ThreadDiagnosisResponse] = Field(min_length=1, max_length=6)


class MinefieldSummaryResponse(BaseModel):
    overall_comment: str = Field(min_length=4, max_length=300)
    minefield_tags: List[str] = Field(min_length=2, max_length=3)


class FrozenCriterion(BaseModel):
    id: str
    category: str
    criterion: str


class ReanswerGradeRequest(BaseModel):
    resume: str = Field(min_length=20, max_length=12000)
    ppt_notes: str = Field(default="", max_length=8000)
    private_materials: str = Field(default="", max_length=15000)
    stage: StageId
    key_question: str = Field(min_length=4, max_length=2500)
    frozen_checklist: List[FrozenCriterion] = Field(min_length=2, max_length=5)
    reanswer_text: str = Field(min_length=1, max_length=4000)
    used_full_hint: bool = False
    overtime_seconds: int = 0


class GradedCriterionItem(BaseModel):
    id: str
    passed: bool
    reason: str = Field(min_length=2, max_length=400)


class ReanswerGradeRaw(BaseModel):
    items: List[GradedCriterionItem] = Field(min_length=2, max_length=5)
    fact_integrity_warning: Optional[str] = None
    brief_comment: str = Field(min_length=4, max_length=500)


class ReanswerGradeResponse(BaseModel):
    items: List[GradedCriterionItem]
    passed_count: int
    total_count: int
    verdict: Literal["passed", "barely_passed", "failed"]
    used_full_hint: bool
    fact_integrity_warning: Optional[str] = None
    brief_comment: str


def compute_next_step(stage: StageId, followup_index: int) -> dict:
    """无状态代码状态机：根据当前 stage 和 followup_index 确定下一步。"""
    max_fu = STAGE_SPECS[stage]["max_followups"]
    if followup_index < max_fu:
        next_stage = stage
        next_fu = followup_index + 1
        is_last = False
    else:
        idx = STAGE_ORDER.index(stage)
        if idx + 1 < len(STAGE_ORDER):
            next_stage = STAGE_ORDER[idx + 1]
            next_fu = 0
            is_last = False
        else:
            next_stage = None
            next_fu = None
            is_last = True
    return {
        "current_stage": stage,
        "current_stage_label": STAGE_SPECS[stage]["label"],
        "current_followup_index": followup_index,
        "current_max_followups": max_fu,
        "recommended_seconds": STAGE_SPECS[stage]["recommended_seconds"],
        "next_stage": next_stage,
        "next_followup_index": next_fu,
        "is_last_question": is_last,
    }


def compute_reanswer_verdict(
    items: List[GradedCriterionItem],
    used_full_hint: bool,
    fact_integrity_warning: Optional[str],
) -> Literal["passed", "barely_passed", "failed"]:
    """过关判定完全由代码计算，不交给模型。"""
    if fact_integrity_warning and fact_integrity_warning.strip():
        return "failed"
    all_passed = len(items) > 0 and all(item.passed for item in items)
    if not all_passed:
        return "failed"
    if used_full_hint:
        return "barely_passed"
    return "passed"
