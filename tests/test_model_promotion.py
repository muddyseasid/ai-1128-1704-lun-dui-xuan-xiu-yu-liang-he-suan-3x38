from dataclasses import replace

import pytest

from wheelturn.margin_ridge.contracts import RimMeasurementFit
from wheelturn.model_promotion.contracts import PromotionDecision
from wheelturn.model_promotion.fingerprint import fingerprint_fit, model_identity
from wheelturn.model_promotion.service import guard_training_slice, review_candidate
from wheelturn.settings import MIN_GROUP


def _perturbed_candidate(pairing_sheet_desk, coefficient_shifts, intercept_shift=0.0):
    """克隆在册岭回归并施加确定性系数扰动，得到指纹不同、行为可控的候选。"""
    import numpy as np
    base = pairing_sheet_desk.champion_model
    source = base.rim_measurement_estimator
    estimator = type(source)(alpha=source.alpha)
    estimator.coef_ = np.asarray(source.coef_, dtype=float).copy() + np.asarray(coefficient_shifts, dtype=float)
    estimator.intercept_ = float(np.asarray(source.intercept_).reshape(-1)[0]) + intercept_shift
    return RimMeasurementFit(estimator, base.axle_card_reference, base.pooled,
                             base.rim_measurement_group_reference, base.rim_measurement_training_size)


def _cohort_loss(fit, holdout, cohort):
    from wheelturn.margin_ridge.service import estimate_axle_card_batch
    from wheelturn.machining_replay.validation import loss
    rows = [p for p in holdout if p.axle_card.wheel_service == cohort]
    estimates = estimate_axle_card_batch(fit, (p.axle_card for p in rows))
    return sum(loss(p.target, m.value) for p, m in zip(rows, estimates, strict=True)) / len(rows)


def _candidate_degrading_cohort(pairing_sheet_desk, holdout, target_cohort, magnitudes=(.08, .2, .45, .9, 1.6)):
    """在确定性的候选扰动序列中，找到让指定分类退化、且其余门控可比较的候选。"""
    base = pairing_sheet_desk.champion_model
    width = len(base.rim_measurement_estimator.coef_)
    champion_loss = _cohort_loss(base, holdout, target_cohort)
    for magnitude in magnitudes:
        shifts = [magnitude] * width
        candidate = _perturbed_candidate(pairing_sheet_desk, shifts)
        if _cohort_loss(candidate, holdout, target_cohort) > champion_loss:
            return candidate
    raise AssertionError('未能构造出目标分类退化的候选')


def test_same_frozen_window_recomputes_identical_candidate_and_version(pairing_sheet_desk):
    # 同一冻结窗重算：候选、在册与版本指纹必须一致（TRAP-51 在晋升链路上的延伸）。
    report = pairing_sheet_desk.model_promotion
    assert isinstance(report, PromotionDecision)
    assert report.champion.model_id == report.candidate.model_id
    assert report.reason == 'candidate_identical_to_champion'
    second = review_candidate(pairing_sheet_desk.champion_model,
                              pairing_sheet_desk.axle_card_population.rim_measurement_training,
                              pairing_sheet_desk.axle_card_population.pairing_check_holdout,
                              pairing_sheet_desk.wheel_card_edition_window,
                              candidate_fit=pairing_sheet_desk.candidate_model)
    assert second.candidate.model_id == report.candidate.model_id
    assert pairing_sheet_desk.model_version.model_id == report.selected_model_id


def test_promotion_compares_both_models_on_the_same_holdout(pairing_sheet_desk):
    report = pairing_sheet_desk.model_promotion
    holdout = pairing_sheet_desk.axle_card_population.pairing_check_holdout
    assert report.holdout_size == len(holdout)
    assert sum(gate.champion_count for gate in report.cohort_gates) == len(holdout)
    assert all(gate.champion_count == gate.candidate_count for gate in report.cohort_gates)
    # 每个达到支持量的分类都在门控中给出独立判定，而不是只看总体。
    assert {gate.cohort for gate in report.cohort_gates} == {p.axle_card.wheel_service for p in holdout}
    assert all(gate.supported for gate in report.cohort_gates)


def test_overall_gain_with_a_degraded_cohort_cannot_take_over(pairing_sheet_desk):
    # 候选总体略好，但某个有足够样本的车轮分类退化：不能接管。
    holdout = pairing_sheet_desk.axle_card_population.pairing_check_holdout
    degraded_cohort = sorted({p.axle_card.wheel_service for p in holdout})[0]
    candidate = _candidate_degrading_cohort(pairing_sheet_desk, holdout, degraded_cohort)
    report = review_candidate(pairing_sheet_desk.champion_model,
                              pairing_sheet_desk.axle_card_population.rim_measurement_training,
                              holdout, pairing_sheet_desk.wheel_card_edition_window, candidate_fit=candidate)
    gate = next(gate for gate in report.cohort_gates if gate.cohort == degraded_cohort)
    assert gate.supported and gate.regressed and gate.delta > 0
    assert not report.accepted
    assert f'cohort_regressed:{degraded_cohort}' in report.blocked_by
    assert report.selected_model_id == report.champion.model_id
    assert report.reason.startswith('rejected_cohort_regression')
    # 即使总体误差没有恶化，分类退化也必须独立阻断接管。
    assert any(gate.regressed for gate in report.cohort_gates)


def test_sparse_cohort_does_not_veto_but_is_marked_unsupported(pairing_sheet_desk):
    # 分类样本少不是永久否决：低于 MIN_GROUP 的分类不阻断接管，但必须显式标注证据不足。
    from collections import defaultdict
    holdout = list(pairing_sheet_desk.axle_card_population.pairing_check_holdout)
    by_cohort = defaultdict(list)
    for example in holdout:
        by_cohort[example.axle_card.wheel_service].append(example)
    names = sorted(by_cohort)
    sparse_cohort = names[0]
    # 其余分类保留完整支持量，稀疏分类只留 1 个样本，单独构造一个小子集回验窗。
    trimmed = [example for cohort in names[1:] for example in by_cohort[cohort]]
    trimmed.append(by_cohort[sparse_cohort][0])
    report = review_candidate(pairing_sheet_desk.champion_model,
                              pairing_sheet_desk.axle_card_population.rim_measurement_training,
                              trimmed, pairing_sheet_desk.wheel_card_edition_window,
                              candidate_fit=pairing_sheet_desk.candidate_model)
    gate = next(gate for gate in report.cohort_gates if gate.cohort == sparse_cohort)
    assert not gate.supported and gate.champion_count < MIN_GROUP
    assert sparse_cohort in report.reason
    # 其余达支持量分类不退化时门控通过，稀疏分类不构成永久否决。
    assert report.accepted
    supported = [gate for gate in report.cohort_gates if gate.supported]
    assert supported and all(not gate.regressed for gate in supported)


def test_holdout_and_late_labels_cannot_leak_into_training(pairing_sheet_desk):
    # TRAP-42 在重训门控上的延伸：回验窗样本与迟到标签混入训练必须被拒绝。
    window = pairing_sheet_desk.wheel_card_edition_window
    training = list(pairing_sheet_desk.axle_card_population.rim_measurement_training)
    holdout = pairing_sheet_desk.axle_card_population.pairing_check_holdout
    with pytest.raises(ValueError, match='holdout_leaked_into_training'):
        guard_training_slice([*training, holdout[0]], holdout, window.rim_measurement_fit_end,
                             window.pairing_check_holdout_start)
    late = replace(training[0], lathe_gauge=replace(training[0].lathe_gauge,
                                                    signed_at=window.rim_measurement_fit_end + window.rim_measurement_fit_end.resolution))
    with pytest.raises(ValueError, match='immature_label_in_training'):
        guard_training_slice([late, *training[1:]], holdout, window.rim_measurement_fit_end,
                             window.pairing_check_holdout_start)
    future_reading = replace(training[1], axle_card=replace(training[1].axle_card,
                                                            measurement_at=window.rim_measurement_fit_end))
    with pytest.raises(ValueError, match='training_reading_after_cutoff'):
        guard_training_slice([future_reading, *training[2:]], holdout, window.rim_measurement_fit_end,
                             window.pairing_check_holdout_start)


def test_rejection_keeps_dispatch_on_champion_unchanged(pairing_sheet_desk):
    # 不接管时派工结果保持不变：由在册模型生成的预测与计划不被候选影响。
    holdout = pairing_sheet_desk.axle_card_population.pairing_check_holdout
    target_cohort = sorted({p.axle_card.wheel_service for p in holdout})[-1]
    bad_candidate = _candidate_degrading_cohort(pairing_sheet_desk, holdout, target_cohort)
    decision = review_candidate(pairing_sheet_desk.champion_model,
                                pairing_sheet_desk.axle_card_population.rim_measurement_training,
                                holdout, pairing_sheet_desk.wheel_card_edition_window, candidate_fit=bad_candidate)
    assert not decision.accepted
    # 门控拒绝时选择器必须保留在册模型，而非候选。
    assert pairing_sheet_desk.select_active_model(decision) is pairing_sheet_desk.champion_model
    baseline_plan = pairing_sheet_desk.pairing_sheet()
    baseline_fingerprint = baseline_plan['model_version']['model_id']
    # 再次评审同一候选仍被拒绝，结论不随调用次数漂移，计划摘要也不变化。
    again = review_candidate(pairing_sheet_desk.champion_model,
                             pairing_sheet_desk.axle_card_population.rim_measurement_training,
                             holdout, pairing_sheet_desk.wheel_card_edition_window, candidate_fit=bad_candidate)
    assert again.blocked_by == decision.blocked_by
    assert again.selected_model_id == decision.champion.model_id
    assert pairing_sheet_desk.select_active_model(again) is pairing_sheet_desk.champion_model
    assert pairing_sheet_desk.pairing_sheet()['model_version']['model_id'] == baseline_fingerprint


def test_fingerprint_is_content_based_and_stable(pairing_sheet_desk):
    window = pairing_sheet_desk.wheel_card_edition_window
    first = fingerprint_fit(pairing_sheet_desk.champion_model, window.rim_measurement_fit_end)
    second = fingerprint_fit(pairing_sheet_desk.champion_model, window.rim_measurement_fit_end)
    assert first == second and first.model_id.startswith('rim-') and len(first.model_id) == 20
    # 训练切片规模不同则版本不同，旧版本仍按各自指纹保留。
    smaller = pairing_sheet_desk.champion_model
    refit = type(smaller)(
        pairing_sheet_desk.champion_model.rim_measurement_estimator,
        pairing_sheet_desk.champion_model.axle_card_reference,
        pairing_sheet_desk.champion_model.pooled,
        pairing_sheet_desk.champion_model.rim_measurement_group_reference,
        smaller.rim_measurement_training_size - 1,
    )
    other = fingerprint_fit(refit, window.rim_measurement_fit_end)
    assert other.model_id != first.model_id
    assert model_identity(smaller, window.rim_measurement_fit_end) == first.model_id


def test_promotion_report_serializes_for_audit(pairing_sheet_desk):
    report = pairing_sheet_desk.promotion_report()
    assert report['selected_model_id'] == report['active_model_id']
    assert report['holdout_window']['size'] > 0
    assert all({'cohort', 'supported', 'regressed', 'delta'} <= row.keys() for row in report['cohorts'])
    assert isinstance(report['blocked_by'], list)


def test_evaluate_candidate_never_mutates_active_dispatch_model(pairing_sheet_desk):
    holdout = pairing_sheet_desk.axle_card_population.pairing_check_holdout
    target_cohort = sorted({p.axle_card.wheel_service for p in holdout})[1]
    bad_candidate = _candidate_degrading_cohort(pairing_sheet_desk, holdout, target_cohort)
    active_before = pairing_sheet_desk.rim_measurement_model
    outcome = pairing_sheet_desk.evaluate_candidate(bad_candidate)
    assert outcome['decision']['accepted'] is False
    assert outcome['active_model_id'] == pairing_sheet_desk.model_version.model_id
    assert pairing_sheet_desk.rim_measurement_model is active_before


def test_matured_supplementary_receipts_can_promote_a_retrained_model(pairing_sheet_desk):
    # 端到端：补录回执成熟后，新增的成熟实测余量进入重训，候选在同一回验窗逐分类通过才接管。
    from wheelturn.margin_ridge.service import fit
    population = pairing_sheet_desk.axle_card_population
    holdout = population.pairing_check_holdout
    window = pairing_sheet_desk.wheel_card_edition_window
    training = population.rim_measurement_training

    before_maturity = training[: len(training) // 2]
    champion = fit(before_maturity)
    # 全量切片代表补录回执成熟后的重训输入，仍严格早于训练截止。
    assert all(example.lathe_gauge.signed_at <= window.rim_measurement_fit_end for example in training)
    candidate = fit(training)
    decision = review_candidate(champion, training, holdout, window, candidate_fit=candidate)

    assert decision.accepted
    assert decision.reason == 'promoted_no_regression'
    assert decision.champion.training_size == len(before_maturity)
    assert decision.candidate.training_size == len(training)
    assert decision.selected_model_id == decision.candidate.model_id
    assert decision.champion.model_id != decision.candidate.model_id
    # 总体和每个达支持量分类都必须不退化。
    assert decision.overall_delta <= 1e-9 and not decision.overall_regressed
    assert all(not gate.regressed for gate in decision.cohort_gates if gate.supported)
    # 训练键与回验键不相交，回验窗样本从未进入重训。
    assert not set(decision.training_keys) & set(decision.holdout_keys)
