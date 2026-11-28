"""候选余量回归模型的晋升门控。

规则来自业务约定：
* 重训只能用截止前已成熟的实测余量，回验窗和迟到标签不得混入训练；
* 候选与在册模型在同一回验窗上比较，逐分类核对；
* 总体不退化、且每个达到最小支持量的分类都不退化才接管；
* 样本不足的分类记为证据不足而非永久否决，也不静默放行；
* 不接管时派工继续使用在册模型，结果保持不变。
"""
from ..machining_replay.service import replay_pairing_sheet
from ..machining_replay.validation import loss
from ..margin_ridge.service import estimate_axle_card_batch, fit
from ..settings import MIN_GROUP
from .contracts import CohortGate, PromotionDecision
from .fingerprint import fingerprint_fit

# 浮点比较的容差带：小于该幅度的差异视为持平，不算退化。
REGRESSION_TOLERANCE = 1e-9


def _loss_series(rim_measurement_fit, examples):
    estimates = estimate_axle_card_batch(rim_measurement_fit, (example.axle_card for example in examples))
    return [loss(example.target, rim_measurement.value) for example, rim_measurement in zip(examples, estimates, strict=True)]


def guard_training_slice(training_examples, holdout_examples, fit_end, holdout_start):
    """训练切片防泄漏与成熟度校验，违规直接拒绝重训。"""
    training_keys = [example.axle_card.key for example in training_examples]
    holdout_keys = {example.axle_card.key for example in holdout_examples}
    overlap = sorted(set(training_keys) & holdout_keys)
    if overlap:
        raise ValueError('holdout_leaked_into_training:' + ','.join(overlap[:5]))
    if len(training_keys) != len(set(training_keys)):
        raise ValueError('duplicate_training_examples')
    late = sorted({example.axle_card.key for example in training_examples
                   if example.lathe_gauge.signed_at > fit_end})
    if late:
        raise ValueError('immature_label_in_training:' + ','.join(late[:5]))
    after_cutoff = sorted({example.axle_card.key for example in training_examples
                           if example.axle_card.measurement_at >= fit_end})
    if after_cutoff:
        raise ValueError('training_reading_after_cutoff:' + ','.join(after_cutoff[:5]))
    if holdout_start <= fit_end:
        raise ValueError('embargo_window_required')
    for example in holdout_examples:
        if not (holdout_start <= example.axle_card.measurement_at):
            raise ValueError('holdout_window_violation:' + example.axle_card.key)


def review_candidate(champion_fit, training_examples, holdout_examples, window, candidate_fit=None):
    """执行完整晋升评审，返回不依赖外部状态的 PromotionDecision。"""
    fit_end = window.rim_measurement_fit_end
    guard_training_slice(training_examples, holdout_examples, fit_end, window.pairing_check_holdout_start)
    candidate_fit = candidate_fit or fit(training_examples)

    champion_report = replay_pairing_sheet(champion_fit, holdout_examples)
    candidate_report = replay_pairing_sheet(candidate_fit, holdout_examples)
    if champion_report.overall.count != candidate_report.overall.count:
        raise ValueError('holdout_window_mismatch')

    champion_fingerprint = fingerprint_fit(champion_fit, fit_end)
    candidate_fingerprint = fingerprint_fit(candidate_fit, fit_end)
    identical = champion_fingerprint.model_id == candidate_fingerprint.model_id

    champion_overall = champion_report.overall.rim_measurement_error
    candidate_overall = candidate_report.overall.rim_measurement_error
    overall_delta = candidate_overall - champion_overall
    overall_regressed = overall_delta > REGRESSION_TOLERANCE

    grouped = {}
    for example in holdout_examples:
        grouped.setdefault(example.axle_card.wheel_service, []).append(example)
    gates = []
    blockers = []
    for cohort, examples in sorted(grouped.items()):
        support = len(examples)
        champion_losses = _loss_series(champion_fit, examples)
        candidate_losses = _loss_series(candidate_fit, examples)
        champion_loss = sum(champion_losses) / support
        candidate_loss = sum(candidate_losses) / support
        delta = candidate_loss - champion_loss
        supported = support >= MIN_GROUP
        regressed = delta > REGRESSION_TOLERANCE
        gate = CohortGate(cohort, support, support, round(champion_loss, 10), round(candidate_loss, 10),
                          supported, round(delta, 10), regressed)
        gates.append(gate)
        if regressed and supported:
            blockers.append('cohort_regressed:' + cohort)

    sparse = tuple(gate.cohort for gate in gates if not gate.supported)
    if overall_regressed:
        blockers.append('overall_regressed')
    if not gates:
        blockers.append('holdout_empty')

    accepted = not blockers
    if identical:
        reason = 'candidate_identical_to_champion'
    elif accepted:
        reason = 'promoted_no_regression'
    elif overall_regressed and not any(blocker.startswith('cohort_regressed:') for blocker in blockers):
        reason = 'rejected_overall_regression'
    else:
        reason = 'rejected_cohort_regression'
    if sparse:
        reason += ';sparse_cohorts:' + ','.join(sparse)

    holdout = sorted(example.axle_card.key for example in holdout_examples)
    training = sorted(example.axle_card.key for example in training_examples)
    return PromotionDecision(
        accepted, reason, champion_fingerprint, candidate_fingerprint,
        candidate_fingerprint.model_id if accepted else champion_fingerprint.model_id,
        window.pairing_check_holdout_start.isoformat(), window.pairing_check_holdout_end.isoformat(),
        len(holdout_examples), round(champion_overall, 10), round(candidate_overall, 10),
        round(overall_delta, 10), overall_regressed, tuple(gates), tuple(blockers),
        tuple(training), tuple(holdout),
    )
