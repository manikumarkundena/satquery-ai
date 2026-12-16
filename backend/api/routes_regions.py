"""Protected saved geographical regions API with strict backend ownership enforcement."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.core.config import get_settings
from backend.db.database import db_session
from backend.db.models import SavedRegionORM, UserORM, UserSessionORM
from backend.services.aoi_validation import AOIValidationError, validate_aoi_geometry
from backend.services.auth_service import require_authenticated_user, require_csrf

router = APIRouter(prefix="/regions", tags=["regions"])


class SaveRegionRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    objective: str = Field(default="vegetation", max_length=32)
    aoi: dict[str, Any]
    notes: str = Field(default="", max_length=1000)


class UpdateRegionRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    objective: str | None = Field(default=None, max_length=32)
    notes: str | None = Field(default=None, max_length=1000)


def _serialize_region(r: SavedRegionORM) -> dict[str, Any]:
    return {
        "region_id": r.region_id,
        "name": r.name,
        "objective": r.objective,
        "aoi": json.loads(r.aoi_geojson_json),
        "area_km2": r.area_km2,
        "centroid": json.loads(r.centroid_json),
        "notes": r.notes,
        "monitoring_paused": bool(getattr(r, "monitoring_paused", False)),
        "last_checked_at": r.last_checked_at.isoformat() if getattr(r, "last_checked_at", None) else None,
        "last_scene_id": getattr(r, "last_scene_id", None),
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


@router.get("")
def list_saved_regions(
    auth: tuple[UserORM, UserSessionORM] = Depends(require_authenticated_user),
) -> dict[str, Any]:
    user, _ = auth
    with db_session() as s:
        rows = (
            s.query(SavedRegionORM)
            .filter(SavedRegionORM.user_id == user.user_id)
            .order_by(SavedRegionORM.updated_at.desc())
            .all()
        )
        return {"regions": [_serialize_region(r) for r in rows]}


@router.post("", status_code=201)
def create_saved_region(
    request: SaveRegionRequest,
    auth: tuple[UserORM, UserSessionORM] = Depends(require_csrf),
) -> dict[str, Any]:
    user, _ = auth
    cfg = get_settings()
    try:
        norm_geom, metrics = validate_aoi_geometry(
            request.aoi,
            min_area_km2=cfg.aoi_min_area_km2,
            max_area_km2=cfg.inference_max_area_km2,
            max_vertices=cfg.aoi_max_vertices,
        )
    except AOIValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    now = datetime.now(timezone.utc)
    row = SavedRegionORM(
        region_id=f"reg_{uuid.uuid4().hex[:12]}",
        user_id=user.user_id,
        name=request.name.strip(),
        objective=request.objective.strip() or "vegetation",
        aoi_geojson_json=json.dumps(norm_geom),
        area_km2=metrics.area_km2,
        centroid_json=json.dumps(metrics.centroid),
        notes=request.notes.strip(),
        created_at=now,
        updated_at=now,
    )
    with db_session() as s:
        s.add(row)
        return _serialize_region(row)


@router.patch("/{region_id}")
def update_saved_region(
    region_id: str,
    request: UpdateRegionRequest,
    auth: tuple[UserORM, UserSessionORM] = Depends(require_csrf),
) -> dict[str, Any]:
    user, _ = auth
    with db_session() as s:
        row = (
            s.query(SavedRegionORM)
            .filter(
                SavedRegionORM.region_id == region_id,
                SavedRegionORM.user_id == user.user_id,
            )
            .first()
        )
        if row is None:
            raise HTTPException(status_code=404, detail="Saved region not found.")
        if request.name is not None:
            row.name = request.name.strip()
        if request.objective is not None:
            row.objective = request.objective.strip()
        if request.notes is not None:
            row.notes = request.notes.strip()
        row.updated_at = datetime.now(timezone.utc)
        return _serialize_region(row)


@router.delete("/{region_id}")
def delete_saved_region(
    region_id: str,
    auth: tuple[UserORM, UserSessionORM] = Depends(require_csrf),
) -> dict[str, Any]:
    user, _ = auth
    with db_session() as s:
        deleted = (
            s.query(SavedRegionORM)
            .filter(
                SavedRegionORM.region_id == region_id,
                SavedRegionORM.user_id == user.user_id,
            )
            .delete()
        )
        if deleted == 0:
            raise HTTPException(status_code=404, detail="Saved region not found.")
        return {"deleted": True, "region_id": region_id}


class RecordMonitorCheckRequest(BaseModel):
    latest_scene_id: str | None = Field(default=None, max_length=128)


@router.post("/{region_id}/monitoring/toggle")
def toggle_region_monitoring(
    region_id: str,
    auth: tuple[UserORM, UserSessionORM] = Depends(require_csrf),
) -> dict[str, Any]:
    """Pause or resume manual monitoring status for an owned saved region."""
    user, _ = auth
    with db_session() as s:
        row = (
            s.query(SavedRegionORM)
            .filter(
                SavedRegionORM.region_id == region_id,
                SavedRegionORM.user_id == user.user_id,
            )
            .first()
        )
        if row is None:
            raise HTTPException(status_code=404, detail="Saved region not found.")
        row.monitoring_paused = not bool(row.monitoring_paused)
        row.updated_at = datetime.now(timezone.utc)
        return _serialize_region(row)


@router.post("/{region_id}/monitoring/record-check")
def record_region_monitor_check(
    region_id: str,
    body: RecordMonitorCheckRequest,
    auth: tuple[UserORM, UserSessionORM] = Depends(require_csrf),
) -> dict[str, Any]:
    """Persist manual STAC check timestamp and deduplicate latest seen scene_id."""
    user, _ = auth
    with db_session() as s:
        row = (
            s.query(SavedRegionORM)
            .filter(
                SavedRegionORM.region_id == region_id,
                SavedRegionORM.user_id == user.user_id,
            )
            .first()
        )
        if row is None:
            raise HTTPException(status_code=404, detail="Saved region not found.")
        prev_scene = row.last_scene_id
        is_new = bool(body.latest_scene_id and body.latest_scene_id != prev_scene)
        row.last_checked_at = datetime.now(timezone.utc)
        if body.latest_scene_id:
            row.last_scene_id = body.latest_scene_id
        row.updated_at = datetime.now(timezone.utc)
        payload = _serialize_region(row)
        payload["is_new_observation"] = is_new
        return payload
