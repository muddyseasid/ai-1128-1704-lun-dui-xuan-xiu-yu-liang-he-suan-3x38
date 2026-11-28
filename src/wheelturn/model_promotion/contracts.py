"""模型晋升评审的只读数据结构。

候选模型与在册模型在同一个回验窗上比较，结论必须可序列化、可追溯，
因此评审记录全部使用不可变数据对象。
"""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ModelFingerprint:
    """对训练结果做内容指纹，相同冻结窗重算必须得到同一版本号。"""
    model_id: str
    training_size: int
    fit_end: str
    estimator: str
    alpha: float

    def serialize(self):
        return {
            'model_id': self.model_id, 'training_size': self.training_size,
            'fit_end': self.fit_end, 'estimator': self.estimator, 'alpha': self.alpha,
        }


@dataclass(frozen=True, slots=True)
class CohortGate:
    cohort: str
    champion_count: int
    candidate_count: int
    champion_loss: float | None
    candidate_loss: float | None
    supported: bool
    delta: float | None
    regressed: bool

    def serialize(self):
        return {
            'cohort': self.cohort, 'champion_count': self.champion_count,
            'candidate_count': self.candidate_count, 'champion_loss': self.champion_loss,
            'candidate_loss': self.candidate_loss,
            'supported': self.supported, 'delta': self.delta, 'regressed': self.regressed,
        }


@dataclass(frozen=True, slots=True)
class PromotionDecision:
    accepted: bool
    reason: str
    champion: ModelFingerprint
    candidate: ModelFingerprint
    selected_model_id: str
    holdout_start: str
    holdout_end: str
    holdout_size: int
    champion_overall_loss: float
    candidate_overall_loss: float
    overall_delta: float
    overall_regressed: bool
    cohort_gates: tuple[CohortGate, ...]
    blocked_by: tuple[str, ...]
    training_keys: tuple[str, ...]
    holdout_keys: tuple[str, ...]

    def serialize(self):
        return {
            'accepted': self.accepted, 'reason': self.reason,
            'champion': self.champion.serialize(), 'candidate': self.candidate.serialize(),
            'selected_model_id': self.selected_model_id,
            'holdout_window': {'start': self.holdout_start, 'end': self.holdout_end, 'size': self.holdout_size},
            'overall': {
                'champion_loss': self.champion_overall_loss, 'candidate_loss': self.candidate_overall_loss,
                'delta': self.overall_delta, 'regressed': self.overall_regressed,
            },
            'cohorts': [gate.serialize() for gate in self.cohort_gates],
            'blocked_by': list(self.blocked_by),
        }
