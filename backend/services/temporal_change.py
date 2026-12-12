"""Scientifically reliable two-date temporal land-cover change detection on a common 10m UTM grid.

Separates three distinct epistemic tiers:
1. Raw predicted class transitions (model argmax differences, including low-confidence boundary flips)
2. Evidence-corroborated candidate changes (high uncalibrated confidence >= 0.60 on both dates AND
   directional spectral corroboration via ΔNDVI, ΔNDWI, and ΔNDBI from real Sentinel-2 bands)
3. Independently verified real-world change (always marked unverified — requires visual/field ground truth)
"""

from __future__ import annotations

from datetime import date
import logging
from pathlib import Path
import uuid

import numpy as np
import rasterio
from rasterio.warp import Resampling, reproject

from backend.core.config import Settings, get_settings
from backend.schemas.analysis import AnalysisRunRequest
from backend.schemas.intelligence import (
    ClassDeltaStat,
    TemporalCompareRequest,
    TemporalCompareResponse,
    TransitionEntry,
)
from backend.services.aoi_validation import validate_aoi_geometry
from backend.services.geospatial_output import (
    validate_metric_georeferencing,
    write_change_mask_overlay_png,
    write_wgs84_overlay_png,
)
from backend.services.inference_service import BackendInferenceService
from backend.services.raster_preprocessing import acquire_band_subset_reflectance
from backend.services.repository import (
    find_matching_temporal_comparison,
    save_temporal_comparison,
)
from backend.services.stac_client import STACClient
from ml.datasets.dfc2020_spec import (
    CLASS_COLORS_HEX,
    CLASS_NAMES,
    IGNORE_INDEX,
    NUM_CLASSES,
)

logger = logging.getLogger("satquery.tools.temporal")

VEGETATION_CLASS_IDS = (0, 1, 2, 4)
URBAN_CLASS_ID = 5
BARREN_CLASS_ID = 6
WATER_CLASS_ID = 7
CONFIDENCE_THRESHOLD = 0.60


def _read_aligned_float(
    tif_path: Path,
    common_crs,
    common_tf,
    h: int,
    w: int,
) -> np.ndarray | None:
    if not tif_path.is_file():
        return None
    with rasterio.open(tif_path) as src:
        raw = src.read(1).astype(np.float32)
        if src.nodata is not None:
            raw = np.where(raw == float(src.nodata), np.nan, raw)
        if src.crs == common_crs and src.transform == common_tf and src.height == h and src.width == w:
            return raw
        dst = np.full((h, w), np.nan, dtype=np.float32)
        reproject(
            source=raw,
            destination=dst,
            src_transform=src.transform,
            src_crs=src.crs,
            dst_transform=common_tf,
            dst_crs=common_crs,
            resampling=Resampling.bilinear,
            src_nodata=np.nan,
            dst_nodata=np.nan,
        )
        return dst


def _compute_aligned_indices(
    scene,
    aoi: dict,
    common_crs,
    common_tf,
    h: int,
    w: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Compute NDVI, NDWI, NDBI on the exact common 10m grid (reuses cached bands)."""
    sub = acquire_band_subset_reflectance(scene, aoi, ["B03", "B04", "B08", "B11"])
    aligned: dict[str, np.ndarray] = {}
    for b in ("B03", "B04", "B08", "B11"):
        arr = sub.reflectance_bands[b]
        if sub.crs == common_crs and sub.transform == common_tf and arr.shape == (h, w):
            aligned[b] = arr
        else:
            dst = np.full((h, w), np.nan, dtype=np.float32)
            reproject(
                source=arr,
                destination=dst,
                src_transform=sub.transform,
                src_crs=sub.crs,
                dst_transform=common_tf,
                dst_crs=common_crs,
                resampling=Resampling.bilinear,
                src_nodata=np.nan,
                dst_nodata=np.nan,
            )
            aligned[b] = dst
    b03, b04, b08, b11 = aligned["B03"], aligned["B04"], aligned["B08"], aligned["B11"]
    ndvi = np.where((b08 + b04) > 1e-6, (b08 - b04) / (b08 + b04 + 1e-6), np.nan).astype(np.float32)
    ndwi = np.where((b03 + b08) > 1e-6, (b03 - b08) / (b03 + b08 + 1e-6), np.nan).astype(np.float32)
    ndbi = np.where((b11 + b08) > 1e-6, (b11 - b08) / (b11 + b08 + 1e-6), np.nan).astype(np.float32)
    return ndvi, ndwi, ndbi


def _seasonal_compatibility(d1: date, d2: date) -> tuple[str, list[str]]:
    days_apart = abs((d2 - d1).days)
    # Circular day-of-year difference captures seasonal phase shift even across years
    doy1, doy2 = d1.timetuple().tm_yday, d2.timetuple().tm_yday
    doy_diff = min(abs(doy2 - doy1), 365 - abs(doy2 - doy1))
    notes: list[str] = []

    if doy_diff <= 25:
        compat = f"high (same seasonal window, {doy_diff}d phenological phase shift)"
    elif doy_diff <= 55:
        compat = f"moderate ({doy_diff}d seasonal phase shift across {d1.strftime('%b')} -> {d2.strftime('%b')})"
        notes.append(
            f"Moderate seasonal phase shift ({d1.isoformat()} -> {d2.isoformat()}, {days_apart} days): "
            "leaf senescence, crop harvest, and lower solar elevation can trigger false Forest/Cropland/Wetlands flips."
        )
    else:
        compat = f"low (cross-season comparison, {doy_diff}d seasonal phase shift)"
        notes.append(
            f"Cross-season warning ({d1.isoformat()} -> {d2.isoformat()}): large solar-angle and phenological "
            "differences strongly inflate raw predicted vegetation/wetlands/barren transitions."
        )

    if d1.month in (10, 11, 12, 1, 2) or d2.month in (10, 11, 12, 1, 2):
        notes.append(
            "One or both observations fall in low-sun autumn/winter months, increasing shadow-induced model uncertainty."
        )
    return compat, notes


class TemporalChangeService:
    """Computes aligned two-date predicted land-cover differences with confidence & spectral corroboration."""

    def __init__(
        self,
        inference_service: BackendInferenceService,
        settings: Settings | None = None,
    ) -> None:
        self.inference_service = inference_service
        self.settings = settings or get_settings()

    @property
    def output_root(self) -> Path:
        out = self.settings.output_dir
        return out if out.is_absolute() else (self.settings.repo_root / out)

    def compare_dates(
        self,
        request: TemporalCompareRequest,
        stac_client: STACClient,
        *,
        progress_callback=None,
    ) -> TemporalCompareResponse:
        def _progress(pct: int, msg: str) -> None:
            if progress_callback:
                progress_callback(pct, msg)

        if request.before_scene_id == request.after_scene_id:
            raise ValueError(
                "Temporal comparison requires two distinct satellite observations (before and after scenes cannot be identical)."
            )

        _progress(5, "Validating AOI bounds for temporal comparison")
        normalized_aoi, _ = validate_aoi_geometry(
            request.aoi,
            min_area_km2=self.settings.aoi_min_area_km2,
            max_area_km2=self.settings.inference_max_area_km2,
            max_vertices=self.settings.aoi_max_vertices,
        )

        s1 = stac_client.get_scene(request.collection, request.before_scene_id)
        s2 = stac_client.get_scene(request.collection, request.after_scene_id)
        if s1.acquisition_date > s2.acquisition_date:
            s1, s2 = s2, s1

        if not request.force_recompute:
            cached = find_matching_temporal_comparison(
                s1.scene_id, s2.scene_id, normalized_aoi
            )
            if (
                cached is not None
                and cached.corroborated_change_area_km2 is not None
                and (self.output_root / cached.comparison_id / "corroborated_overlay.png").is_file()
            ):
                _progress(100, "Reused persisted corroborated temporal comparison")
                return cached

        _progress(15, f"Running/reusing segmentation for before scene ({s1.acquisition_date})")
        before_res = self.inference_service.run_live_l1c_analysis(
            AnalysisRunRequest(
                scene_id=s1.scene_id,
                collection=request.collection,
                aoi=request.aoi,
                force_recompute=request.force_recompute,
            ),
            stac_client,
        )
        # Ensure confidence.tif exists for older Phase III cached records
        if not (self.output_root / before_res.analysis_id / "confidence.tif").is_file():
            before_res = self.inference_service.run_live_l1c_analysis(
                AnalysisRunRequest(
                    scene_id=s1.scene_id,
                    collection=request.collection,
                    aoi=request.aoi,
                    force_recompute=True,
                ),
                stac_client,
            )

        _progress(45, f"Running/reusing segmentation for after scene ({s2.acquisition_date})")
        after_res = self.inference_service.run_live_l1c_analysis(
            AnalysisRunRequest(
                scene_id=s2.scene_id,
                collection=request.collection,
                aoi=request.aoi,
                force_recompute=request.force_recompute,
            ),
            stac_client,
        )
        if not (self.output_root / after_res.analysis_id / "confidence.tif").is_file():
            after_res = self.inference_service.run_live_l1c_analysis(
                AnalysisRunRequest(
                    scene_id=s2.scene_id,
                    collection=request.collection,
                    aoi=request.aoi,
                    force_recompute=True,
                ),
                stac_client,
            )

        _progress(68, "Aligning rasters, confidence maps, and spectral bands to common 10 m UTM grid")
        before_tif = self.output_root / before_res.analysis_id / "segmentation.tif"
        after_tif = self.output_root / after_res.analysis_id / "segmentation.tif"

        with rasterio.open(before_tif) as src_b, rasterio.open(after_tif) as src_a:
            common_crs = src_b.crs
            common_tf = src_b.transform
            pixel_area_m2 = validate_metric_georeferencing(common_crs, common_tf)
            h, w = src_b.height, src_b.width
            before_mask = src_b.read(1)

            if (
                src_a.crs == common_crs
                and src_a.transform == common_tf
                and src_a.height == h
                and src_a.width == w
            ):
                after_mask = src_a.read(1)
            else:
                after_mask = np.full((h, w), IGNORE_INDEX, dtype=np.uint8)
                reproject(
                    source=src_a.read(1),
                    destination=after_mask,
                    src_transform=src_a.transform,
                    src_crs=src_a.crs,
                    dst_transform=common_tf,
                    dst_crs=common_crs,
                    resampling=Resampling.nearest,
                    src_nodata=IGNORE_INDEX,
                    dst_nodata=IGNORE_INDEX,
                )

        valid_both = (before_mask != IGNORE_INDEX) & (after_mask != IGNORE_INDEX)
        valid_px = int(valid_both.sum())
        if valid_px == 0:
            raise ValueError(
                "Zero overlapping valid cloud-free pixels exist between the two observations."
            )

        excluded_px = int((~valid_both).sum())
        valid_area_km2 = round((valid_px * pixel_area_m2) / 1_000_000.0, 6)

        # Load aligned per-pixel uncalibrated max-softmax confidence maps
        conf_b = _read_aligned_float(
            self.output_root / before_res.analysis_id / "confidence.tif",
            common_crs, common_tf, h, w,
        )
        conf_a = _read_aligned_float(
            self.output_root / after_res.analysis_id / "confidence.tif",
            common_crs, common_tf, h, w,
        )
        if conf_b is not None and conf_a is not None:
            min_conf = np.minimum(conf_b, conf_a)
            high_conf_mask = valid_both & np.isfinite(min_conf) & (min_conf >= CONFIDENCE_THRESHOLD)
        else:
            high_conf_mask = valid_both.copy()

        # Compute real spectral deltas (ΔNDVI, ΔNDWI, ΔNDBI) from cached optical bands
        _progress(78, "Computing ΔNDVI, ΔNDWI, and ΔNDBI spectral corroboration")
        ndvi_b, ndwi_b, ndbi_b = _compute_aligned_indices(s1, normalized_aoi, common_crs, common_tf, h, w)
        ndvi_a, ndwi_a, ndbi_a = _compute_aligned_indices(s2, normalized_aoi, common_crs, common_tf, h, w)
        d_ndvi = ndvi_a - ndvi_b
        d_ndwi = ndwi_a - ndwi_b
        d_ndbi = ndbi_a - ndbi_b

        b_vals = before_mask[valid_both]
        a_vals = after_mask[valid_both]
        flat_idx = b_vals.astype(np.int64) * NUM_CLASSES + a_vals.astype(np.int64)
        tm = np.bincount(flat_idx, minlength=NUM_CLASSES * NUM_CLASSES).reshape(
            NUM_CLASSES, NUM_CLASSES
        )

        changed_bool = valid_both & (before_mask != after_mask)
        changed_px = int(changed_bool.sum())
        changed_area_km2 = round((changed_px * pixel_area_m2) / 1_000_000.0, 6)
        changed_pct = round(100.0 * changed_px / valid_px, 2)

        # Tier 1b: Confidence-separated transitions
        high_conf_changed = changed_bool & high_conf_mask
        low_conf_changed = changed_bool & (~high_conf_mask)

        # Directional spectral corroboration mask
        veg_loss_mask = changed_bool & np.isin(before_mask, VEGETATION_CLASS_IDS) & np.isin(
            after_mask, (URBAN_CLASS_ID, BARREN_CLASS_ID)
        )
        veg_gain_mask = changed_bool & np.isin(before_mask, (URBAN_CLASS_ID, BARREN_CLASS_ID)) & np.isin(
            after_mask, VEGETATION_CLASS_IDS
        )
        water_change_mask = changed_bool & ((before_mask == WATER_CLASS_ID) | (after_mask == WATER_CLASS_ID))
        other_change_mask = changed_bool & (~veg_loss_mask) & (~veg_gain_mask) & (~water_change_mask)

        spec_corroborated = (
            (veg_loss_mask & ((d_ndvi <= -0.10) | (d_ndbi >= 0.08)))
            | (veg_gain_mask & (d_ndvi >= 0.10))
            | (water_change_mask & (np.abs(d_ndwi) >= 0.12))
            | (other_change_mask & ((np.abs(d_ndvi) >= 0.12) | (np.abs(d_ndwi) >= 0.12) | (np.abs(d_ndbi) >= 0.12)))
        )

        # Tier 2: Evidence-corroborated candidate change (high confidence AND directional spectral corroboration)
        corroborated_mask = high_conf_changed & spec_corroborated

        def _km2(cnt: int) -> float:
            return round((cnt * pixel_area_m2) / 1_000_000.0, 5)

        hc_px = int(high_conf_changed.sum())
        lc_px = int(low_conf_changed.sum())
        corr_px = int(corroborated_mask.sum())

        class_deltas: list[ClassDeltaStat] = []
        for cid, (cname, chex) in enumerate(zip(CLASS_NAMES, CLASS_COLORS_HEX)):
            b_cnt = int(tm[cid, :].sum())
            a_cnt = int(tm[:, cid].sum())
            b_km2 = (b_cnt * pixel_area_m2) / 1_000_000.0
            a_km2 = (a_cnt * pixel_area_m2) / 1_000_000.0
            b_pct = 100.0 * b_cnt / valid_px
            a_pct = 100.0 * a_cnt / valid_px
            class_deltas.append(
                ClassDeltaStat(
                    class_id=cid,
                    class_name=cname,
                    color_hex=chex,
                    before_area_km2=round(b_km2, 5),
                    after_area_km2=round(a_km2, 5),
                    delta_area_km2=round(a_km2 - b_km2, 5),
                    before_pct=round(b_pct, 2),
                    after_pct=round(a_pct, 2),
                    delta_pct=round(a_pct - b_pct, 2),
                )
            )

        transitions: list[TransitionEntry] = []
        for r in range(NUM_CLASSES):
            for c in range(NUM_CLASSES):
                if r == c or tm[r, c] == 0:
                    continue
                cnt = int(tm[r, c])
                transitions.append(
                    TransitionEntry(
                        from_class_id=r,
                        from_class=CLASS_NAMES[r],
                        to_class_id=c,
                        to_class=CLASS_NAMES[c],
                        pixels=cnt,
                        area_km2=round((cnt * pixel_area_m2) / 1_000_000.0, 5),
                        percentage_of_valid=round(100.0 * cnt / valid_px, 2),
                    )
                )
        transitions.sort(key=lambda t: t.pixels, reverse=True)

        veg_to_urban_mask = (
            valid_both
            & np.isin(before_mask, VEGETATION_CLASS_IDS)
            & (after_mask == URBAN_CLASS_ID)
        )
        v2u_px = int(veg_to_urban_mask.sum())
        v2u_area_km2 = _km2(v2u_px)
        v2u_pct = round(100.0 * v2u_px / valid_px, 2)

        corrob_v2u_mask = veg_to_urban_mask & corroborated_mask
        cv2u_px = int(corrob_v2u_mask.sum())

        mean_d_ndvi = round(float(np.nanmean(d_ndvi[changed_bool])), 4) if changed_px > 0 else 0.0
        mean_d_ndwi = round(float(np.nanmean(d_ndwi[changed_bool])), 4) if changed_px > 0 else 0.0
        mean_d_ndbi = round(float(np.nanmean(d_ndbi[changed_bool])), 4) if changed_px > 0 else 0.0

        _progress(90, "Generating georeferenced change, before/after, and corroborated candidate overlays")
        comp_id = f"cmp_{uuid.uuid4().hex[:12]}"
        comp_dir = self.output_root / comp_id

        before_common = np.where(valid_both, before_mask, IGNORE_INDEX).astype(np.uint8)
        after_common = np.where(valid_both, after_mask, IGNORE_INDEX).astype(np.uint8)
        _, corners = write_wgs84_overlay_png(
            before_common,
            output_path=comp_dir / "before_overlay.png",
            crs=common_crs,
            transform=common_tf,
        )
        write_wgs84_overlay_png(
            after_common,
            output_path=comp_dir / "after_overlay.png",
            crs=common_crs,
            transform=common_tf,
        )

        change_code = np.full((h, w), IGNORE_INDEX, dtype=np.uint8)
        change_code[valid_both] = 0
        change_code[changed_bool] = 1
        change_code[veg_to_urban_mask] = 2
        write_change_mask_overlay_png(
            change_code,
            output_path=comp_dir / "change_overlay.png",
            crs=common_crs,
            transform=common_tf,
            palette={
                0: (30, 41, 59, 95),
                1: (245, 158, 11, 225),
                2: (244, 63, 94, 245),
            },
        )

        v2u_code = np.full((h, w), IGNORE_INDEX, dtype=np.uint8)
        v2u_code[valid_both] = 0
        v2u_code[veg_to_urban_mask] = 1
        write_change_mask_overlay_png(
            v2u_code,
            output_path=comp_dir / "veg_to_urban_overlay.png",
            crs=common_crs,
            transform=common_tf,
            palette={
                0: (15, 23, 42, 80),
                1: (244, 63, 94, 245),
            },
        )

        # Tiered corroboration overlay:
        # 0 = unchanged, 1 = low-conf (<0.60) instability, 2 = high-conf uncorroborated, 3 = corroborated candidate change
        corr_code = np.full((h, w), IGNORE_INDEX, dtype=np.uint8)
        corr_code[valid_both] = 0
        corr_code[low_conf_changed] = 1
        corr_code[high_conf_changed & (~spec_corroborated)] = 2
        corr_code[corroborated_mask] = 3
        write_change_mask_overlay_png(
            corr_code,
            output_path=comp_dir / "corroborated_overlay.png",
            crs=common_crs,
            transform=common_tf,
            palette={
                0: (15, 23, 42, 65),      # unchanged
                1: (148, 163, 184, 130),  # low-confidence (<0.60) model boundary instability
                2: (245, 158, 11, 195),   # high-confidence, not spectrally corroborated
                3: (239, 68, 68, 248),    # high-confidence + spectrally corroborated candidate change
            },
        )

        days_apart = 0
        seasonal_compat = "unknown"
        warnings: list[str] = []
        try:
            d1 = date.fromisoformat(s1.acquisition_date[:10])
            d2 = date.fromisoformat(s2.acquisition_date[:10])
            days_apart = abs((d2 - d1).days)
            seasonal_compat, s_notes = _seasonal_compatibility(d1, d2)
            warnings.extend(s_notes)
        except ValueError:
            pass

        if changed_px > 0 and lc_px / changed_px >= 0.50:
            warnings.append(
                f"{round(100.0 * lc_px / changed_px, 1)}% of raw predicted transitions ({round(100.0 * lc_px / valid_px, 2)}% of AOI) "
                f"occurred where uncalibrated per-pixel confidence was < {CONFIDENCE_THRESHOLD:.2f} on at least one date, "
                "indicating model boundary instability rather than confirmed land-cover conversion."
            )

        warnings.append(
            "Per-pixel confidence scores are UNCALIBRATED max softmax probabilities (weighted CE + Dice training causes "
            "minority classes Wetlands/Barren to be overconfident on validation). Evidence-corroborated candidate changes "
            "narrow focus to high-confidence + spectrally supported pixels, but still require visual or field verification."
        )

        prefix = f"{self.settings.api_prefix}/intelligence/comparisons/{comp_id}"
        result = TemporalCompareResponse(
            comparison_id=comp_id,
            reused_from_cache=False,
            before_analysis_id=before_res.analysis_id,
            after_analysis_id=after_res.analysis_id,
            before_scene_id=s1.scene_id,
            after_scene_id=s2.scene_id,
            before_date=s1.acquisition_date,
            after_date=s2.acquisition_date,
            days_apart=days_apart,
            common_crs=str(common_crs),
            common_grid_shape=[h, w],
            intersection_valid_pixels=valid_px,
            intersection_valid_area_km2=valid_area_km2,
            excluded_pixels=excluded_px,
            changed_pixels=changed_px,
            changed_area_km2=changed_area_km2,
            changed_percentage=changed_pct,
            vegetation_to_builtup_area_km2=v2u_area_km2,
            vegetation_to_builtup_pct=v2u_pct,
            class_deltas=class_deltas,
            transition_matrix=tm.tolist(),
            class_names=list(CLASS_NAMES),
            top_transitions=transitions[:10],
            before_overlay_url=f"{prefix}/before.png",
            after_overlay_url=f"{prefix}/after.png",
            change_overlay_url=f"{prefix}/change.png",
            veg_to_urban_overlay_url=f"{prefix}/veg_to_urban.png",
            corroborated_overlay_url=f"{prefix}/corroborated.png",
            overlay_coordinates_wgs84=corners,
            confidence_threshold=CONFIDENCE_THRESHOLD,
            confidence_calibrated=False,
            high_confidence_changed_area_km2=_km2(hc_px),
            high_confidence_changed_pct=round(100.0 * hc_px / valid_px, 2),
            low_confidence_changed_area_km2=_km2(lc_px),
            low_confidence_changed_pct=round(100.0 * lc_px / valid_px, 2),
            corroborated_change_area_km2=_km2(corr_px),
            corroborated_change_pct=round(100.0 * corr_px / valid_px, 2),
            corroborated_veg_to_urban_area_km2=_km2(cv2u_px),
            corroborated_veg_to_urban_pct=round(100.0 * cv2u_px / valid_px, 2),
            mean_delta_ndvi_changed=mean_d_ndvi,
            mean_delta_ndwi_changed=mean_d_ndwi,
            mean_delta_ndbi_changed=mean_d_ndbi,
            seasonal_compatibility=seasonal_compat,
            scientific_disclaimer=(
                "Three-tier reporting: (1) Raw predicted transitions reflect model argmax differences; "
                "(2) Corroborated candidate changes require uncalibrated confidence >= 0.60 on both dates "
                "AND directional ΔNDVI/ΔNDWI/ΔNDBI corroboration; (3) Real-world land-cover change is NOT "
                "confirmed without visual or field ground truth."
            ),
            warnings=warnings,
        )
        persisted = save_temporal_comparison(result, normalized_aoi)
        _progress(100, "Corroborated temporal comparison complete")
        return persisted
