"""API views that word engine output and alerts in the caller's language."""

from __future__ import annotations

from fastapi import HTTPException

from .. import schemas
from ..i18n import render, translate
from ..models import Alert, Recommendation
from ..services.automation import IrrigationError


def localize_details(details: dict | None, lang: str) -> dict:
    d = dict(details or {})
    for texts_key, codes_key in (("reasons", "reason_codes"), ("warnings", "warning_codes")):
        codes = d.get(codes_key)
        texts = d.get(texts_key) or []
        if codes and len(codes) == len(texts):
            d[texts_key] = [render(c, lang, fallback=t) for c, t in zip(codes, texts)]
    return d


def recommendation_out(rec: Recommendation, lang: str) -> dict:
    out = schemas.RecommendationOut.model_validate(rec).model_dump()
    out["details"] = localize_details(out["details"], lang)
    return out


def alert_out(alert: Alert, lang: str) -> dict:
    out = schemas.AlertOut.model_validate(alert).model_dump()
    out["message"] = translate(alert.kind, alert.details or {}, lang) or alert.message
    return out


def irrigation_error(e: IrrigationError, lang: str, status_code: int = 409) -> HTTPException:
    return HTTPException(status_code, render(e.message(), lang, fallback=str(e)))
