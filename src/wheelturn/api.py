import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, StrictInt

from .axle_cards.service import import_axle_cards
from .lathe_register.contracts import PublishError, StalePlan
from .lathe_register.export import export_pairing_sheet_csv
from .lathe_register.service import compare_lathe_certificate_entries, active_axle_cards, summarize_lathe_certificate, lathe_certificate_history, sign_pairing_sheet, read_lathe_certificate
from .lathe_register.storage import LatheCertificate
from .settings import DEFAULT_BUDGET, TITLE
from .workflow import PairingSheetDesk


def _versions(pairing_sheet_desk):
    from .gauge_stamps.vintages import index_axle_cards
    return [rows for key, rows in sorted(index_axle_cards(pairing_sheet_desk.axle_card_intake.records).items()) if key in pairing_sheet_desk.active_axle_cards]


class PublishRequest(BaseModel):
    budget: StrictInt = Field(ge=0, le=150)
    expected_version: StrictInt = Field(ge=0)
    document: str = Field(pattern=r'^[0-9a-f]{64}$')
    operator: str = Field(min_length=1, max_length=40)


def create_app(pairing_sheet_desk=None, lathe_certificate=None):
    pairing_sheet_desk = pairing_sheet_desk if pairing_sheet_desk is not None else PairingSheetDesk()
    lathe_certificate = lathe_certificate if lathe_certificate is not None else LatheCertificate(Path(os.environ.get('APP_STATE', '.state')) / 'registrar.sqlite3')
    app = FastAPI(title=TITLE, version='1.0.0', description='样例训练、业务裁决与签发登记')


    @app.get('/healthz')
    def health():
        return {'status': 'ok', 'service': TITLE, 'live': len(pairing_sheet_desk.active_axle_cards), 'version': active_axle_cards(lathe_certificate)}

    @app.get('/api/plan')
    def pairing_sheet(budget: int = Query(DEFAULT_BUDGET, ge=0, le=150)):
        return {**pairing_sheet_desk.preview_pairing_sheet(budget), 'version': active_axle_cards(lathe_certificate)}

    @app.get('/api/inbox')
    def inbox():
        return pairing_sheet_desk.survey()

    @app.post('/api/inbox/check')
    async def check_csv(request: Request):
        content = bytearray()
        async for chunk in request.stream():
            content.extend(chunk)
            if len(content) > 256 * 1024:
                raise HTTPException(413, '本次校验最多接收 256 KiB 文本')
        try:
            pairing_check_report = import_axle_cards(content.decode('utf-8-sig'))
        except (UnicodeDecodeError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc
        return {'accepted': len(pairing_check_report.records), 'rejected': pairing_check_report.axle_card_rejections, 'retries': pairing_check_report.axle_card_retries}

    @app.get('/api/tickets/{key}')
    def detail(key: str):
        item = pairing_sheet_desk.detail(key)
        if item is None:
            raise HTTPException(404, '未找到可见单据')
        return item

    @app.get('/api/tickets/{key}/observations')
    def timestamps(key: str):
        if pairing_sheet_desk.detail(key) is None:
            raise HTTPException(404, '未找到可见单据')
        return {'key': key, 'events': pairing_sheet_desk.stamps(key)}

    @app.get('/api/tickets/{key}/sensitivity')
    def rim_measurement_sensitivity(key: str):
        item = pairing_sheet_desk.rim_measurement_stability(key)
        if item is None:
            raise HTTPException(404, '未找到当前单据')
        return item

    @app.get('/api/model/population')
    def population():
        return pairing_sheet_desk.pairing_check_signal_summary()

    @app.get('/api/plan/compare')
    def budget_replay(before: int = Query(DEFAULT_BUDGET, ge=0, le=150), after: int = Query(0, ge=0, le=150)):
        return pairing_sheet_desk.alternatives(before, after)

    @app.get('/api/release-compare')
    def release_replay(before: int = Query(ge=1), after: int = Query(ge=1)):
        changes = compare_lathe_certificate_entries(lathe_certificate, before, after)
        if changes is None:
            raise HTTPException(404, '至少一份签发版本不存在')
        return changes

    @app.get('/api/dispatch-history')
    def axle_card_dispatch_history(lathe_shed: str = Query(min_length=1, max_length=32, alias='area')):
        from .gauge_stamps.service import axle_card_dispatch_history as history_of_area
        return history_of_area(pairing_sheet_desk.axle_card_population, pairing_sheet_desk.axle_card_intake.records, lathe_shed)

    @app.get('/api/model/dispersion')
    def dispersion():
        from .turning_signals.service import dispersion_report
        return dispersion_report(pairing_sheet_desk.axle_card_population)

    @app.get('/api/model/worst-cases')
    def rim_measurement_residuals(limit: int = Query(6, ge=1, le=20)):
        from .margin_ridge.service import worst_cases
        return {'rows': worst_cases(pairing_sheet_desk.rim_measurement_model, pairing_sheet_desk.axle_card_population.pairing_check_holdout, limit)}

    @app.get('/api/model/release-gate')
    def release_gate_gate():
        from .machining_replay.service import lathe_certificate_eligibility
        return lathe_certificate_eligibility(pairing_sheet_desk.pairing_check_report)

    @app.get('/api/plan/unmet')
    def unmet_review():
        from .axle_pairing.service import pairing_sheet_unmet
        from .axle_pairing.service import prepare_pairing_sheet, propose_pairing_sheet_line
        candidates = [propose_pairing_sheet_line(row, pairing_sheet_desk.forecasts[key], pairing_sheet_desk.wheel_card_edition_window.wheel_card_edition_frozen_at) for key, row in pairing_sheet_desk.active_axle_cards.items()]
        return {'rows': pairing_sheet_unmet(candidates, prepare_pairing_sheet(candidates, pairing_sheet_desk.pairing_sheet_capacity(DEFAULT_BUDGET)))}

    @app.get('/api/budget-curve')
    def curve(maximum: int = Query(30, ge=5, le=80), step: int = Query(5, ge=1, le=15)):
        from .wheel_balance.service import pairing_sheet_budget_curve
        return {'rows': pairing_sheet_budget_curve(pairing_sheet_desk.rim_measurement_model, pairing_sheet_desk.pairing_check_report, pairing_sheet_desk.axle_card_population.pairing_check_holdout, maximum, step)}

    @app.get('/api/releases/{version}/summary')
    def release_summary(version: int):
        result = summarize_lathe_certificate(lathe_certificate, version)
        if result is None:
            raise HTTPException(404, '未找到签发版本')
        return result

    @app.get('/api/vintages')
    def vintage_overview():
        from .gauge_stamps.service import compare_wheel_card_editions
        found = next((rows for rows in _versions(pairing_sheet_desk) if len(rows) > 1), None)
        if not found:
            raise HTTPException(404, '没有可供比较的修订')
        return compare_wheel_card_editions(*sorted(found, key=lambda row: row.gauge_revision))

    @app.get('/api/plan/channels')
    def pairing_sheet_channels():
        return pairing_sheet_desk.pairing_sheet_channel_audit()

    @app.get('/api/ledger/rule')
    def ledger_rule():
        from .lathe_register.tax_rule import pair_share
        candidates = tuple(pairing_sheet_desk.active_axle_cards.values())
        scheduled = {item['key'] for item in pairing_sheet_desk.pairing_sheet()['rows'] if item['status'] == 'scheduled'}
        return {'rule': '成对比例',
                'rows': [{'key': row.key, 'share': pair_share(row, row.key in scheduled)} for row in candidates]}

    @app.get('/api/model/reference')
    def axle_card_reference():
        return pairing_sheet_desk.features()

    @app.get('/api/model/backcheck')
    def validation():
        return pairing_sheet_desk.pairing_check_report.serialize()

    @app.get('/api/model/promotion')
    def model_promotion():
        report = pairing_sheet_desk.promotion_report()
        if report is None:
            raise HTTPException(404, '当前冻结窗未执行重训评审')
        return report

    @app.get('/api/plan.csv')
    def csv_plan(budget: int = Query(DEFAULT_BUDGET, ge=0, le=150)):
        body = export_pairing_sheet_csv(pairing_sheet_desk.pairing_sheet(budget))
        return Response(body, media_type='text/csv; charset=utf-8', headers={
            'Content-Disposition': 'attachment; filename="wheelturn-plan.csv"', 'Cache-Control': 'no-store',
        })

    @app.get('/api/releases')
    def releases(limit: int = Query(30, ge=1, le=100), before: int | None = Query(None, ge=1)):
        return {'version': active_axle_cards(lathe_certificate), 'items': lathe_certificate_history(lathe_certificate, limit, before)}

    @app.get('/api/releases/{version}')
    def released(version: int):
        data = read_lathe_certificate(lathe_certificate, version)
        if data is None:
            raise HTTPException(404, '未找到签发版本')
        return data

    @app.post('/api/releases')
    def issue(request: PublishRequest):
        try:
            return sign_pairing_sheet(lathe_certificate, pairing_sheet_desk.pairing_sheet(request.budget), request.document, request.expected_version, request.operator)
        except StalePlan as exc:
            raise HTTPException(409, str(exc)) from exc
        except PublishError as exc:
            raise HTTPException(422, str(exc)) from exc

    return app
