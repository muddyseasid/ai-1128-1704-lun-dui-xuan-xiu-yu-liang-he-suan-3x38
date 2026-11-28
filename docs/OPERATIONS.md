# 签发和排查

1. `GET /api/inbox` 确认隔离原因，`GET /api/model/backcheck` 检查历史表现。
2. `GET /api/model/promotion` 查看重训晋升评审：`accepted` 为候选是否接管，`blocked_by` 逐分类列阻断原因，`sparse_cohorts` 标注证据不足但不否决的分类。门控拒绝时派工仍用在册模型，计划不变化。
3. `GET /api/plan` 获取待签发计划。在候补和留置中抽查单据去向，核对 `opening = used + remaining + reserved`。计划顶层的 `model_version` 记录本次派工使用的模型内容指纹。
4. 按预览内容原样提交 `budget` 和 `document`，把读到的登记 `version` 填入 `expected_version`。`operator` 填当班签发人。重新提交同一份计划返回原版本和 `replay=true`，使用旧台账请求签发另一份计划返回 409。
5. `GET /api/releases/版本号` 读取实际落库结果；签发文档内嵌 `model_version`，旧版本不可变，可按模型版本追溯当时的预测依据。生成 CSV 可用 `docker compose exec -T app python -m wheelturn.cli plan --export /tmp/plan.csv`。导出包含签发范围外的候补和留置行。
6. 命令行 `python -m wheelturn.cli promotion` 输出与接口一致的门控评审，便于离线核查。
7. `docker compose down` 停止服务。卷 `register` 保留签发版本，本地服务监听环回地址，适合演练和评测。
