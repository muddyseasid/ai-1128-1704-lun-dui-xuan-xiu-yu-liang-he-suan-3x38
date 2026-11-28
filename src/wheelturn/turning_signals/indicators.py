from math import isfinite

from .scaling import axle_card_clip_scaled

DERIVED_SIGNALS = (('usable_flange', '跳动复测后的轮缘厚度', (0, 1)), ('wobble_service_index', '单位长途周转的径向跳动', (1, 2)))


def _indicators(values):
    profile_mm, out_of_round, service_km = values
    usable_flange = profile_mm - 1.5 * out_of_round
    wobble_service_index = out_of_round * (service_km / 90)
    return usable_flange, wobble_service_index


def derived_profile(axle_card_scales, values):
    centers = tuple(scale.center for scale in axle_card_scales)
    filled = tuple(center if raw is None else raw for raw, center in zip(values, centers, strict=True))
    raw_indicators = _indicators(filled)
    reference_indicators = _indicators(centers)
    width = 20
    return tuple({'signal': name, 'label': label, 'value': round(value, 5),
                   'uses_imputation': any(values[index] is None for index in indices),
                   'feature': axle_card_clip_scaled((value - center) / max(minimum_width, abs(center)))}
                 for (name, label, indices), value, center, minimum_width in zip(
                     DERIVED_SIGNALS, raw_indicators, reference_indicators, (width / 6, .5), strict=True)
                 if isfinite(value))
