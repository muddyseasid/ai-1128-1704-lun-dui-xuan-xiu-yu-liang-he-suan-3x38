from dataclasses import asdict
from functools import lru_cache
from pathlib import Path

from .axle_cards.service import load_axle_card_packet
from .gauge_stamps.contracts import WheelCardEditionWindow
from .gauge_stamps.service import trace_wheel_card_edition, reconstruct_axle_card_history
from .turning_signals.service import describe_rim_measurement_inputs, explain_indicators
from .margin_ridge.service import fit, estimate_axle_card
from .machining_replay.service import replay_pairing_sheet, review_rim_measurement
from .model_promotion.fingerprint import fingerprint_fit
from .model_promotion.service import review_candidate
from .axle_pairing.contracts import PairingSheetCapacity
from .axle_pairing.service import prepare_pairing_sheet, propose_pairing_sheet_line
from .wheel_balance.service import compare, districts, pairing_sheet_physical_readout, balance_pairing_sheet
from .lathe_register.export import digest
from .settings import AREA_LIMIT, CHANNELS, CHANNEL_LIMITS, DEFAULT_BUDGET, SIGNALS, TARGET_NAME
from .settings import EVALUATION_END, FREEZE, VALIDATION_START, EMBARGO_HOURS, MODEL_LABEL, CAPACITY_LABEL

ROOT = Path(__file__).resolve().parents[2]


class PairingSheetDesk:
    def __init__(self, records=ROOT / 'sample_data', wheel_card_edition_window=None, retrain=True):
        self.wheel_card_edition_window = wheel_card_edition_window or WheelCardEditionWindow(VALIDATION_START, EVALUATION_END, FREEZE, EMBARGO_HOURS)
        self.axle_card_intake, lathe_gauges, self.lathe_gauge_rejections = load_axle_card_packet(records)
        self.axle_card_population = reconstruct_axle_card_history(self.axle_card_intake.records, lathe_gauges, self.wheel_card_edition_window)
        # 在册模型沿用冻结窗内成熟实测余量训练的既有口径。
        self.champion_model = fit(self.axle_card_population.rim_measurement_training)
        # 候选模型由同一份成熟切片重训；门控内部的防泄漏校验拒绝任何回验窗或迟到标签混入。
        self.candidate_model = fit(self.axle_card_population.rim_measurement_training)
        self.model_promotion = self._review_retraining() if retrain else None
        # 只有晋升门控通过时才接管，否则派工继续使用在册模型，结果保持不变。
        self.rim_measurement_model = self.select_active_model(self.model_promotion)
        self.model_version = fingerprint_fit(self.rim_measurement_model, self.wheel_card_edition_window.rim_measurement_fit_end)
        self.pairing_check_report = replay_pairing_sheet(self.rim_measurement_model, self.axle_card_population.pairing_check_holdout)
        self.active_axle_cards = {row.key: row for row in self.axle_card_population.active_axle_cards}
        self.rim_measurements = {key: estimate_axle_card(self.rim_measurement_model, axle_card, attribution=True) for key, axle_card in self.active_axle_cards.items()}
        self.forecasts = {key: review_rim_measurement(self.active_axle_cards[key], rim_measurement, self.pairing_check_report)
                          for key, rim_measurement in self.rim_measurements.items()}
        self.replay = lru_cache(maxsize=16)(self._replay)

    @property
    def model_promotion_candidate(self):
        return self.candidate_model

    def promotion_accepted(self):
        return self.model_promotion is not None and self.model_promotion.accepted

    def select_active_model(self, promotion_decision):
        """门控不通过或未评审时一律保留在册模型，派工结果不被候选影响。"""
        if promotion_decision is not None and promotion_decision.accepted:
            return self.candidate_model
        return self.champion_model

    def evaluate_candidate(self, candidate_fit):
        """对外部给定候选执行同一门控；不接管时当前派工模型与结果保持不变。"""
        decision = review_candidate(self.champion_model, self.axle_card_population.rim_measurement_training,
                                    self.axle_card_population.pairing_check_holdout, self.wheel_card_edition_window,
                                    candidate_fit=candidate_fit)
        selected = self.select_active_model(decision)
        return {'decision': decision.serialize(), 'would_take_over': decision.accepted,
                'active_model_id': self.model_version.model_id,
                'dispatch_unchanged': selected is self.rim_measurement_model}

    def _review_retraining(self):
        # 重训只允许使用截止前已成熟的实测余量；回验窗与迟到标签由
        # reconstruct_axle_card_history 的时点切片排除，门控内再做一次防泄漏校验。
        return review_candidate(self.champion_model, self.axle_card_population.rim_measurement_training,
                                self.axle_card_population.pairing_check_holdout, self.wheel_card_edition_window,
                                candidate_fit=self.candidate_model)

    def promotion_report(self):
        if self.model_promotion is None:
            return None
        return {**self.model_promotion.serialize(),
                'active_model_id': self.model_version.model_id,
                'training_counts': len(self.axle_card_population.rim_measurement_training)}

    def _replay(self, budget):
        return compare(self.rim_measurement_model, self.pairing_check_report, self.axle_card_population.pairing_check_holdout, self.pairing_sheet_capacity(budget)).json()

    def pairing_sheet_capacity(self, budget):
        if not isinstance(budget, int) or not 0 <= budget <= 150:
            raise ValueError('budget_out_of_range')
        return PairingSheetCapacity(budget, CHANNEL_LIMITS, AREA_LIMIT)

    def pairing_sheet(self, budget=DEFAULT_BUDGET):
        pairing_sheet_capacity = self.pairing_sheet_capacity(budget)
        choices = [propose_pairing_sheet_line(row, self.forecasts[key], self.wheel_card_edition_window.wheel_card_edition_frozen_at) for key, row in self.active_axle_cards.items()]
        pairing_sheet = prepare_pairing_sheet(choices, pairing_sheet_capacity)
        audit = balance_pairing_sheet(pairing_sheet, pairing_sheet_capacity)
        rows = []
        for item in pairing_sheet.rows:
            key = item.propose_pairing_sheet_line.key
            rows.append({**item.axle_card_reference(), **self.forecasts[key].serialize(),
                         'revision': self.active_axle_cards[key].gauge_revision, 'impact': self.active_axle_cards[key].workshop_priority,
                         'operational_evidence': pairing_sheet_physical_readout(self.active_axle_cards[key], self.forecasts[key].chosen, item, self.rim_measurement_model.axle_card_reference)})
        return {'budget': budget, 'freeze': self.wheel_card_edition_window.wheel_card_edition_frozen_at.isoformat(), 'audit': audit,
                'model_validated': self.pairing_check_report.usable,
                'model_version': self.model_version.serialize(), 'rows': rows, 'districts': districts(pairing_sheet)}

    def preview_pairing_sheet(self, budget=DEFAULT_BUDGET):
        pairing_sheet = self.pairing_sheet(budget)
        return {'plan': pairing_sheet, 'document': digest(pairing_sheet), 'backcheck': self.pairing_check_report.serialize(),
                'replay': self.replay(budget), 'dataset': self.axle_card_population.counts(),
                'model': MODEL_LABEL, 'model_version': self.model_version.model_id,
                'promotion': self.promotion_report(),
                'capacity_label': CAPACITY_LABEL, 'target': TARGET_NAME, 'channels': CHANNELS}

    def survey(self):
        return {'counts': self.axle_card_population.counts(), 'retries': self.axle_card_intake.axle_card_retries,
                'rejected': [asdict(entry) for entry in self.axle_card_intake.axle_card_rejections],
                'invalid_receipts': [asdict(entry) for entry in self.lathe_gauge_rejections]}

    def detail(self, key):
        if key not in self.active_axle_cards:
            evidence = trace_wheel_card_edition(self.axle_card_population, key)
            return {'key': key, 'evidence': evidence} if evidence else None
        row = self.active_axle_cards[key]
        measurements = {label: value for (_, label, *_), value in zip(SIGNALS, row.values, strict=True)}
        return {'key': key, 'area': row.lathe_shed, 'cohort': row.wheel_service, 'due_at': row.reserved_slot_until.isoformat(),
                'evidence': trace_wheel_card_edition(self.axle_card_population, key), 'measurements': measurements,
                'indicators': explain_indicators(self.rim_measurement_model.axle_card_reference, row),
                'estimator': self.rim_measurements[key].display(), 'review': self.forecasts[key].serialize()}

    def pairing_sheet_channel_audit(self):
        from .wheel_balance.service import operations_readout
        from .axle_pairing.service import prepare_pairing_sheet, propose_pairing_sheet_line
        choices = [propose_pairing_sheet_line(row, self.forecasts[key], self.wheel_card_edition_window.wheel_card_edition_frozen_at) for key, row in self.active_axle_cards.items()]
        sheet = prepare_pairing_sheet(choices, self.pairing_sheet_capacity(DEFAULT_BUDGET))
        lathe_gauge_outcomes = {key: rim_measurement.value for key, rim_measurement in self.rim_measurements.items()}
        return operations_readout(sheet, lathe_gauge_outcomes)

    def features(self):
        return describe_rim_measurement_inputs(self.rim_measurement_model.axle_card_reference)

    def rim_measurement_stability(self, key):
        from .margin_ridge.service import rim_measurement_sensitivity
        axle_card = self.active_axle_cards.get(key)
        return rim_measurement_sensitivity(self.rim_measurement_model, axle_card) if axle_card else None

    def stamps(self, key):
        from .gauge_stamps.service import axle_card_offered_versions
        return axle_card_offered_versions(self.axle_card_population, self.axle_card_intake.records, key)

    def pairing_check_signal_summary(self):
        from .turning_signals.service import drift_report
        from .machining_replay.service import pairing_check_register
        return {'population': drift_report(self.axle_card_population.rim_measurement_training, self.active_axle_cards.values()),
                'cohorts': pairing_check_register(self.active_axle_cards.values(), self.rim_measurements, self.pairing_check_report)}

    def alternatives(self, before, after):
        from .axle_pairing.service import scenario
        pairing_sheet_candidates = [propose_pairing_sheet_line(row, self.forecasts[key], self.wheel_card_edition_window.wheel_card_edition_frozen_at) for key, row in self.active_axle_cards.items()]
        return scenario(pairing_sheet_candidates, self.pairing_sheet_capacity(before), self.pairing_sheet_capacity(after))
