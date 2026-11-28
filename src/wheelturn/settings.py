from datetime import datetime

TITLE = '轮对镟修余量核算'
MODEL_LABEL = '岭回归'
TARGET_NAME = '车削余量毫米'
CLASSIFIER = False
TARGET_MAX = 12
HIGH_FIRST = False
QUANTILE = None
EXPOSURE_LIMIT = 6.6
SIGNALS = (('profile_mm', '轮缘厚度/mm', 18.0, 35.0), ('out_of_round', '径向跳动/mm', 0.0, 2.0), ('service_km', '入库里程/千公里', 4.0, 90.0))
COHORTS = ('城际车轮', '调车轮', '通勤轮')
CROSS_FIELDS = (1, 2)
MIN_GROUP = 6
CHANNELS = ('镟轮工位', '同轴工位', '量具复核')
CHANNEL_LIMITS = (8, 7, 11)
CAPACITY_LABEL = '镟轮工位'
AREA_LIMIT = 2
MAX_AREA_SHARES = {}
DEFAULT_BUDGET = 18
HISTORIC_SNAPSHOT_HOURS = 2
EMBARGO_HOURS = 48
VALIDATION_START = datetime.fromisoformat('2026-09-16T00:00:00+00:00')
EVALUATION_END = datetime.fromisoformat('2026-10-10T00:00:00+00:00')
FREEZE = datetime.fromisoformat('2026-10-15T12:00:00+00:00')
