"""Reproducible analytical reports (JSON, CSV, GeoJSON) & Monitor observation timelines."""

from __future__ import annotations

import csv
import html
import io
import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import or_

from backend.db.database import db_session
from backend.db.models import (
    AnalysisRecordORM,
    SARAnalysisRecordORM,
    SavedRegionORM,
    SpectralIndexRecordORM,
    TemporalComparisonORM,
    UserORM,
    UserSessionORM,
)
from backend.services.auth_service import get_optional_user
from backend.services.repository import get_analysis_record, list_analysis_history

router = APIRouter(tags=["reports-and-monitor"])
telemetry_logger = logging.getLogger("satquery.telemetry")

_TELEMETRY_COUNTERS: dict[str, int] = {}
_ALLOWED_EVENTS = {
    "workspace_launch",
    "first_analysis_success",
    "analysis_failure",
    "saved_region",
    "report_exported",
    "monitor_used",
    "landing_cta_click",
    "explorer_objective_selected",
    "explorer_area_selected",
    "explorer_analysis_completed",
    "studio_mode_opened",
}


class TelemetryEventRequest(BaseModel):
    event: str = Field(..., max_length=64)
    duration_ms: float | None = Field(default=None, ge=0.0, le=600000.0)
    objective: str | None = Field(default=None, max_length=32)
    mode: str | None = Field(default=None, max_length=32)
    format: str | None = Field(default=None, max_length=16)


@router.post("/telemetry/events", status_code=202)
def record_telemetry_event(body: TelemetryEventRequest) -> dict[str, Any]:
    """Record privacy-safe product funnel events (no coordinates, queries, or PII)."""
    if body.event not in _ALLOWED_EVENTS:
        raise HTTPException(status_code=400, detail="Unsupported telemetry event.")
    _TELEMETRY_COUNTERS[body.event] = _TELEMETRY_COUNTERS.get(body.event, 0) + 1
    telemetry_logger.info(
        "funnel_event=%s duration_ms=%s objective=%s mode=%s format=%s",
        body.event,
        body.duration_ms,
        body.objective,
        body.mode,
        body.format,
    )
    return {"recorded": True, "event": body.event}


@router.get("/telemetry/summary")
def get_telemetry_summary() -> dict[str, Any]:
    """Return aggregated privacy-safe funnel counts for operational visibility."""
    return {"counts": dict(_TELEMETRY_COUNTERS)}


@router.get("/monitor/timeline")
def get_monitor_timeline(
    auth: tuple[UserORM, UserSessionORM] | None = Depends(get_optional_user),
) -> dict[str, Any]:
    """Return genuine persisted observation timelines without fabricating missing dates."""
    viewer_id = auth[0].user_id if auth else None
    with db_session() as s:
        if viewer_id:
            vis = or_(
                AnalysisRecordORM.owner_user_id.is_(None),
                AnalysisRecordORM.owner_user_id == viewer_id,
            )
            region_count = (
                s.query(SavedRegionORM)
                .filter(SavedRegionORM.user_id == viewer_id)
                .count()
            )
        else:
            vis = AnalysisRecordORM.owner_user_id.is_(None)
            region_count = 0
        analyses = (
            s.query(AnalysisRecordORM)
            .filter(vis)
            .order_by(AnalysisRecordORM.acquisition_date.desc())
            .limit(40)
            .all()
        )
        indices = (
            s.query(SpectralIndexRecordORM)
            .order_by(SpectralIndexRecordORM.acquisition_date.desc())
            .limit(40)
            .all()
        )
        comparisons = (
            s.query(TemporalComparisonORM)
            .order_by(TemporalComparisonORM.created_at.desc())
            .limit(20)
            .all()
        )
        sar_runs = (
            s.query(SARAnalysisRecordORM)
            .order_by(SARAnalysisRecordORM.acquisition_date.desc())
            .limit(20)
            .all()
        )
        region_count = region_count

    events: list[dict[str, Any]] = []
    for a in analyses:
        stats = json.loads(a.class_statistics_json or "[]")
        top = max(stats, key=lambda x: x.get("percentage_valid", 0.0), default=None)
        events.append(
            {
                "id": a.analysis_id,
                "kind": "segmentation",
                "sensor": "Sentinel-2 L1C",
                "scene_id": a.scene_id,
                "acquisition_date": a.acquisition_date,
                "valid_area_km2": a.valid_area_km2,
                "summary": (
                    f"{top['class_name']} {top['percentage_valid']:.1f}%"
                    if top
                    else "8-class segmentation"
                ),
            }
        )
    for idx in indices:
        idx_stats = json.loads(idx.stats_json or "{}")
        mean_val = idx_stats.get("mean")
        events.append(
            {
                "id": idx.index_id,
                "kind": f"spectral_{idx.index_type.lower()}",
                "sensor": "Sentinel-2 L1C",
                "scene_id": idx.scene_id,
                "acquisition_date": idx.acquisition_date,
                "valid_area_km2": idx.valid_area_km2,
                "summary": (
                    f"{idx.index_type} mean {mean_val:.2f}"
                    if isinstance(mean_val, (int, float))
                    else idx.index_type
                ),
            }
        )
    for sr in sar_runs:
        payload = json.loads(sr.payload_json or "{}")
        vv = payload.get("vv_stats") or {}
        mean_db = vv.get("mean_db")
        events.append(
            {
                "id": sr.sar_analysis_id,
                "kind": "sar_rtc",
                "sensor": "Sentinel-1 RTC",
                "scene_id": sr.scene_id,
                "acquisition_date": sr.acquisition_date,
                "valid_area_km2": sr.valid_area_km2,
                "summary": (
                    f"VV mean {mean_db:.1f} dB"
                    if isinstance(mean_db, (int, float))
                    else "Sentinel-1 RTC"
                ),
            }
        )
    for cmp in comparisons:
        events.append(
            {
                "id": cmp.comparison_id,
                "kind": "temporal_change",
                "sensor": "Sentinel-2 L1C",
                "scene_id": f"{cmp.before_scene_id} → {cmp.after_scene_id}",
                "acquisition_date": cmp.after_date,
                "valid_area_km2": cmp.intersection_valid_area_km2,
                "summary": f"Raw diff {cmp.changed_percentage:.1f}% ({cmp.before_date} → {cmp.after_date})",
            }
        )

    events.sort(key=lambda e: e["acquisition_date"], reverse=True)
    return {
        "saved_regions_count": region_count,
        "timeline": events,
        "note": "Observations reflect real persisted runs only; missing dates indicate no completed analysis rather than zero change.",
    }


@router.get("/reports")
def list_available_reports(
    limit: int = Query(default=25, ge=1, le=100),
    auth: tuple[UserORM, UserSessionORM] | None = Depends(get_optional_user),
) -> dict[str, Any]:
    """List completed analyses available for reproducible report generation."""
    viewer_id = auth[0].user_id if auth else None
    items = list_analysis_history(limit=limit, viewer_user_id=viewer_id)
    return {"reports": [i.model_dump() for i in items]}


@router.get("/reports/{analysis_id}/export")
def export_analysis_report(
    analysis_id: str,
    format: str = Query(default="json", pattern="^(json|csv|geojson|html)$"),
    auth: tuple[UserORM, UserSessionORM] | None = Depends(get_optional_user),
) -> Response:
    """Export a reproducible analytical report from an actual persisted analysis."""
    viewer_id = auth[0].user_id if auth else None
    try:
        rec = get_analysis_record(analysis_id, viewer_user_id=viewer_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if rec is None:
        raise HTTPException(status_code=404, detail=f"Analysis {analysis_id!r} not found.")

    if format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "analysis_id",
                "scene_id",
                "acquisition_date",
                "crs",
                "class_id",
                "class_name",
                "area_km2",
                "percentage_valid",
            ]
        )
        for c in rec.class_statistics:
            writer.writerow(
                [
                    rec.analysis_id,
                    rec.scene_id,
                    rec.acquisition_date,
                    rec.crs,
                    c.class_id,
                    c.class_name,
                    f"{c.area_km2:.4f}",
                    f"{c.percentage_valid:.2f}",
                ]
            )
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="{analysis_id}_report.csv"'
            },
        )

    if format == "geojson":
        with db_session() as s:
            orm = (
                s.query(AnalysisRecordORM)
                .filter(AnalysisRecordORM.analysis_id == analysis_id)
                .first()
            )
            geom = json.loads(orm.aoi_geojson_json) if orm else None
        fc = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": geom,
                    "properties": {
                        "analysis_id": rec.analysis_id,
                        "scene_id": rec.scene_id,
                        "acquisition_date": rec.acquisition_date,
                        "crs": rec.crs,
                        "valid_area_km2": rec.valid_area_km2,
                        "model_run_name": rec.model_run_name,
                        "checkpoint_sha256": rec.checkpoint_sha256,
                        "class_statistics": [c.model_dump() for c in rec.class_statistics],
                        "disclaimer": rec.prediction_disclaimer,
                    },
                }
            ],
        }
        return Response(
            content=json.dumps(fc, indent=2),
            media_type="application/geo+json",
            headers={
                "Content-Disposition": f'attachment; filename="{analysis_id}_boundary.geojson"'
            },
        )

    if format == "html":
        rows_html = "".join(
            f"<tr><td>{html.escape(c.class_name)}</td>"
            f"<td style='text-align:right'>{c.area_km2:.4f} km²</td>"
            f"<td style='text-align:right'>{c.percentage_valid:.2f}%</td>"
            f"<td><div style='background:{html.escape(c.color_hex)};height:10px;width:{max(2.0, min(100.0, c.percentage_valid)):.1f}%;border-radius:3px'></div></td></tr>"
            for c in rec.class_statistics
        )
        html_doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>SatQuery AI Report — {html.escape(rec.analysis_id)}</title>
<style>body{{font-family:system-ui,-apple-system,sans-serif;max-width:860px;margin:32px auto;padding:0 20px;color:#0f172a;line-height:1.5}}
h1,h2{{margin:0 0 8px}}table{{width:100%;border-collapse:collapse;margin:16px 0}}th,td{{padding:8px;border-bottom:1px solid #cbd5e1;font-size:13px}}
.meta{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px;background:#f8fafc;padding:14px;border:1px solid #e2e8f0;border-radius:8px;font-size:12px}}
.warn{{background:#fffbeb;border:1px solid #fcd34d;padding:12px;border-radius:8px;font-size:12px;margin-top:16px}}</style></head>
<body>
<h1>SatQuery AI — Reproducible Land-Cover Report</h1>
<p style="color:#475569;font-size:13px">Analysis ID: <code>{html.escape(rec.analysis_id)}</code> · Scene: <code>{html.escape(rec.scene_id)}</code></p>
<div class="meta">
  <div><strong>Acquisition Date</strong><br>{html.escape(rec.acquisition_date)}</div>
  <div><strong>Collection / Level</strong><br>{html.escape(rec.collection)} ({html.escape(rec.processing_level)})</div>
  <div><strong>CRS / Resolution</strong><br>{html.escape(rec.crs)} · {rec.pixel_resolution_m:.1f} m</div>
  <div><strong>Valid Area</strong><br>{rec.valid_area_km2:.4f} km²</div>
  <div><strong>Model Run</strong><br>{html.escape(rec.model_run_name)}</div>
  <div><strong>Checkpoint SHA-256</strong><br><code>{html.escape((rec.checkpoint_sha256 or '')[:16])}…</code></div>
</div>
<h2>Class Area Distribution</h2>
<table><thead><tr><th>Class</th><th style="text-align:right">Area (km²)</th><th style="text-align:right">Valid Share</th><th>Distribution</th></tr></thead>
<tbody>{rows_html}</tbody></table>
<h2>Methodology &amp; Provenance</h2>
<p style="font-size:13px">Windowed Sentinel-2 L1C 13-band acquisition (B01–B12) with PB04.00+ radiometric offset harmonization, training-derived per-band z-score normalization, and 256×256 tiled inference using the locked DFC2020 MS13 U-Net (4,321,512 parameters; 58.01% validation mIoU).</p>
<div class="warn"><strong>Scientific Limitations:</strong> {html.escape(rec.prediction_disclaimer)}</div>
</body></html>"""
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{analysis_id}_report.html"'
            },
        )

    return JSONResponse(content=rec.model_dump())
