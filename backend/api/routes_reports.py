"""Reproducible analytical reports (JSON, CSV, GeoJSON) & Monitor observation timelines."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse, Response

from backend.db.database import db_session
from backend.db.models import (
    AnalysisRecordORM,
    SARAnalysisRecordORM,
    SavedRegionORM,
    SpectralIndexRecordORM,
    TemporalComparisonORM,
)
from backend.services.repository import get_analysis_record, list_analysis_history

router = APIRouter(tags=["reports-and-monitor"])


@router.get("/monitor/timeline")
def get_monitor_timeline() -> dict[str, Any]:
    """Return genuine persisted observation timelines without fabricating missing dates."""
    with db_session() as s:
        analyses = (
            s.query(AnalysisRecordORM)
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
        region_count = s.query(SavedRegionORM).count()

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
def list_available_reports(limit: int = Query(default=25, ge=1, le=100)) -> dict[str, Any]:
    """List completed analyses available for reproducible report generation."""
    items = list_analysis_history(limit=limit)
    return {"reports": [i.model_dump() for i in items]}


@router.get("/reports/{analysis_id}/export")
def export_analysis_report(
    analysis_id: str,
    format: str = Query(default="json", pattern="^(json|csv|geojson)$"),
) -> Response:
    """Export a reproducible analytical report from an actual persisted analysis."""
    rec = get_analysis_record(analysis_id)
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

    return JSONResponse(content=rec.model_dump())
