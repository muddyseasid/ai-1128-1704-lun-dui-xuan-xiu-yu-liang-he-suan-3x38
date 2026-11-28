# 模块与边界

领域 AI/ML / 传统ML。通勤轮必须预留同轴对件位。模型是岭回归。

## 功能模块

| 模块 | 职责 | 子包 | 核心源码 | 独立验证 |
| --- | --- | --- | --- | --- |
| M1 | 单据接收与隔离 | axle_cards | `src/wheelturn/axle_cards/service.py` `src/wheelturn/axle_cards/contracts.py` | `tests/test_axle_cards.py` |
| M2 | 时点修订与回执切片 | gauge_stamps | `src/wheelturn/gauge_stamps/service.py` `src/wheelturn/gauge_stamps/contracts.py` | `tests/test_gauge_stamps.py` |
| M3 | 信号编码与样本分布 | turning_signals | `src/wheelturn/turning_signals/service.py` `src/wheelturn/turning_signals/contracts.py` | `tests/test_turning_signals.py` |
| M4 | 模型训练和单据估值 | margin_ridge | `src/wheelturn/margin_ridge/service.py` `src/wheelturn/margin_ridge/contracts.py` | `tests/test_margin_ridge.py` |
| M5 | 基线回验与拒识 | machining_replay | `src/wheelturn/machining_replay/service.py` `src/wheelturn/machining_replay/contracts.py` | `tests/test_machining_replay.py` |
| M9 | 重训晋升门控与模型版本 | model_promotion | `src/wheelturn/model_promotion/service.py` `src/wheelturn/model_promotion/contracts.py` `src/wheelturn/model_promotion/fingerprint.py` | `tests/test_model_promotion.py` |
| M6 | 工位和容量分派 | axle_pairing | `src/wheelturn/axle_pairing/service.py` `src/wheelturn/axle_pairing/contracts.py` | `tests/test_axle_pairing.py` |
| M7 | 渠道会计和历史效果回放 | wheel_balance | `src/wheelturn/wheel_balance/service.py` `src/wheelturn/wheel_balance/contracts.py` | `tests/test_wheel_balance.py` |
| M8 | 签发事务、重试与归档 | lathe_register | `src/wheelturn/lathe_register/service.py` `src/wheelturn/lathe_register/contracts.py` | `tests/test_lathe_register.py` |

## 边界复核

| 编号 | 业务或模型后果 | 处理位置 | 验证用例 |
| --- | --- | --- | --- |
| TRAP-31 | 非有限标签会污染拟合 | `src/wheelturn/margin_ridge/service.py` | `tests/test_margin_ridge.py::test_trap_31_nonfinite_training_target_is_rejected` |
| TRAP-32 | 常量读数导致缩放除零 | `src/wheelturn/turning_signals/service.py` | `tests/test_turning_signals.py::test_trap_32_constant_signal_keeps_nonzero_scale` |
| TRAP-37 | 缺失和真实中位数不可混成一类 | `src/wheelturn/turning_signals/service.py` | `tests/test_turning_signals.py::test_trap_37_missing_flag_has_its_own_feature` |
| TRAP-41 | 未来修订污染当时计划 | `src/wheelturn/gauge_stamps/service.py` | `tests/test_gauge_stamps.py::test_trap_41_future_revision_is_not_visible` |
| TRAP-42 | 未成熟标签进训练窗 | `src/wheelturn/gauge_stamps/service.py` | `tests/test_gauge_stamps.py::test_trap_42_training_label_at_cutoff_is_mature` |
| TRAP-43 | 未知类别静默自动派工 | `src/wheelturn/machining_replay/service.py` | `tests/test_machining_replay.py::test_trap_43_unknown_cohort_cannot_be_automatically_dispatched` |
| TRAP-44 | 空校准桶显示假零 | `src/wheelturn/machining_replay/service.py` | `tests/test_machining_replay.py::test_trap_44_empty_reliability_bins_have_no_fake_zero` |
| TRAP-51 | 相同冻结窗重复拟合漂移 | `src/wheelturn/margin_ridge/service.py` | `tests/test_margin_ridge.py::test_trap_51_retraining_same_frozen_window_is_reproducible` |
| TRAP-61 | 回验窗或迟到标签混入重训造成未来信息泄漏 | `src/wheelturn/model_promotion/service.py` | `tests/test_model_promotion.py::test_holdout_and_late_labels_cannot_leak_into_training` |
| TRAP-62 | 候选总体略好但某车轮分类退化仍被接管 | `src/wheelturn/model_promotion/service.py` | `tests/test_model_promotion.py::test_overall_gain_with_a_degraded_cohort_cannot_take_over` |
| TRAP-63 | 单分类样本少导致旧模型被永久保留 | `src/wheelturn/model_promotion/service.py` | `tests/test_model_promotion.py::test_sparse_cohort_does_not_veto_but_is_marked_unsupported` |
| TRAP-64 | 门控拒绝后派工结果被候选改写 | `src/wheelturn/workflow.py` | `tests/test_model_promotion.py::test_rejection_keeps_dispatch_on_champion_unchanged` |
| TRAP-65 | 模型版本随时间戳漂移、旧签发无法追溯 | `src/wheelturn/model_promotion/fingerprint.py` | `tests/test_model_promotion.py::test_fingerprint_is_content_based_and_stable` |
| TRAP-54 | 批推理顺序影响个单结果 | `src/wheelturn/margin_ridge/service.py` | `tests/test_margin_ridge.py::test_trap_54_batch_order_does_not_change_a_forecast` |
| TRAP-19 | 裁决顺序随输入排序变化 | `src/wheelturn/axle_pairing/service.py` | `tests/test_axle_pairing.py::test_trap_19_priority_is_order_independent` |
| TRAP-23 | 隔离窗边界被重复归档 | `src/wheelturn/gauge_stamps/service.py` | `tests/test_gauge_stamps.py::test_trap_23_embargo_membership_is_half_open` |
| TRAP-26 | 旧版本覆盖签发 | `src/wheelturn/lathe_register/service.py` | `tests/test_lathe_register.py::test_trap_26_stale_version_preserves_signed_document` |
