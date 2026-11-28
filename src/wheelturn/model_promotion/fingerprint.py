"""训练结果的内容指纹。

版本号来自模型参数与训练切片元数据的确定性哈希，而不是时间戳或随机数，
这样同一个冻结窗重复拟合得到相同模型版本，旧签发结果仍可按版本追溯。
"""
import json
from hashlib import sha256

import numpy as np

from ..margin_ridge.contracts import RimMeasurementFit
from ..settings import EMBARGO_HOURS


def _canonical(payload):
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def model_identity(rim_measurement_fit: RimMeasurementFit, fit_end):
    estimator = rim_measurement_fit.rim_measurement_estimator
    coefficient = np.asarray(estimator.coef_, dtype=float)
    intercept = float(np.asarray(estimator.intercept_, dtype=float).reshape(-1)[0])
    scales = [
        {'center': round(scale.center, 10), 'span': round(scale.span, 10),
         'lower': round(scale.lower, 10), 'upper': round(scale.upper, 10), 'nonmissing': scale.nonmissing}
        for scale in rim_measurement_fit.axle_card_reference.axle_card_scales
    ]
    payload = _canonical({
        'estimator': type(estimator).__name__,
        'alpha': float(getattr(estimator, 'alpha', 0.0)),
        'coef': [round(float(value), 10) for value in coefficient.reshape(-1)],
        'intercept': round(intercept, 10),
        'scales': scales,
        'support': dict(sorted(rim_measurement_fit.axle_card_reference.support.items())),
        'pooled': round(rim_measurement_fit.pooled, 10),
        'baselines': {key: round(value, 10) for key, value in sorted(rim_measurement_fit.rim_measurement_group_reference.items())},
        'training_size': rim_measurement_fit.rim_measurement_training_size,
        'fit_end': fit_end.isoformat(),
        'embargo_hours': EMBARGO_HOURS,
    })
    return 'rim-' + sha256(payload.encode('utf-8')).hexdigest()[:16]


def fingerprint_fit(rim_measurement_fit: RimMeasurementFit, fit_end):
    from .contracts import ModelFingerprint
    estimator = rim_measurement_fit.rim_measurement_estimator
    return ModelFingerprint(
        model_identity(rim_measurement_fit, fit_end),
        rim_measurement_fit.rim_measurement_training_size,
        fit_end.isoformat(),
        type(estimator).__name__,
        float(getattr(estimator, 'alpha', 0.0)),
    )
