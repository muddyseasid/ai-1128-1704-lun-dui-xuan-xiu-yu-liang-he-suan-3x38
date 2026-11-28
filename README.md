# 轮对镟修余量核算

车辆段镟轮工位员用这套服务处理待决单据。估算剩余镟修余量，先保留可同轴配对工位。模型采用岭回归，预估「车削余量毫米」，派工阶段执行「通勤轮必须预留同轴对件位」。同轴身份待核对留置复核，原单号与版本保留在台账中。

## 从样例单据走一遍

```sh
docker compose up -d --build --wait
docker compose exec -T app python -m wheelturn.cli plan --summary
docker compose exec -T app pytest -q
```

运行 `docker compose exec -T app python -m wheelturn.cli --help` 查看业务命令。按下方接口回读待办、预览和签发。

## 接口

| 路径 | 结果 |
| --- | --- |
| `GET /healthz` | 进程状态、可见单据和登记版本 |
| `GET /api/inbox` | 来源摘要、冲突隔离行和迟到排除统计 |
| `POST /api/inbox/check` | 校验外部 CSV 文本，返回可接受和隔离数量 |
| `GET /api/plan?budget=0` | 零额度演练，留置保留，合规单转候补 |
| `GET /api/tickets/{key}` | 业务读数、点时版本、模型估值和退回原因 |
| `GET /api/model/backcheck` | 留出窗与历史中位数或正例率基线对照 |
| `GET /api/model/promotion` | 重训候选在同一回验窗的总体与逐分类晋升门控 |
| `GET /api/plan.csv` | 导出全量去向 |
| `POST /api/releases` | 提交 `budget`、`document`、`expected_version`、`operator` 签发 |
| `GET /api/releases/{version}` | 固定版本的完整计划 |

[数据与模型约定](docs/SPEC.md) · [模块与边界](docs/DEPTH.md) · [运行和签发](docs/OPERATIONS.md) · [样例数据](sample_data/README.md)。
