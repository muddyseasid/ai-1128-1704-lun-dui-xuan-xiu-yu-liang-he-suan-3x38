from sklearn.linear_model import Ridge


def fit_rim_measurement_estimator(features, lathe_gauge_outcomes):
    if features.ndim != 2 or len(features) != len(lathe_gauge_outcomes):
        raise ValueError('misaligned_training_rows')
    rim_measurement_estimator = Ridge(alpha=2.0)
    rim_measurement_estimator.fit(features, lathe_gauge_outcomes)
    return rim_measurement_estimator
