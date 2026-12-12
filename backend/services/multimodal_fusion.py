"""Evidence-level Optical (Sentinel-2 L1C) + SAR (Sentinel-1 RTC) multimodal fusion.

Scientifically explicit design:
- Independently acquires Sentinel-2 optical segmentation & spectral indices and Sentinel-1
  RTC C-band backscatter, aligning Sentinel-1 linear power onto the exact Sentinel-2 10 m
  UTM grid via bilinear resampling BEFORE decibel conversion.
- Tracks independent sensor validity masks, joint valid intersection, and cloud-penetrating
  SAR observations over optical cloud-masked pixels.
- Explicitly distinguishes this **evidence-level fusion** from a trained feature-level
  multimodal neural network (no multimodal neural checkpoint exists yet).
"""

from __future__ import annotations

from datetime import date
import logging
from pathlib import Path
import time
import uuid

import numpy as np
from pyproj import Transformer
import rasterio
from rasterio.features import geometry_mask
from shapely.geometry import shape
from shapely.ops import transform as shapely_transform

from backend.core.config import Settings, get_settings
from backend.schemas.analysis import AnalysisRunRequest
from backend.schemas.multimodal import (
    CrossSensorDomainComparison,
    MultimodalFusionRequest,
    MultimodalFusionResponse,
    SARAnalysisRequest,
)
from backend.services.aoi_validation import validate_aoi_geometry
from backend.services.geospatial_output import (
    validate_metric_georeferencing,
    write_wgs84_overlay_png,
)
from backend.services.inference_service import BackendInferenceService
from backend.services.raster_preprocessing import acquire_band_subset_reflectance
from backend.services.sar_analysis import (
    SARAnalysisService,
    _build_sar_rgba,
    _write_sar_wgs84_png,
    acquire_s1_rtc_aoi_stack,
)
from backend.services.sar_client import Sentinel1STACClient
from backend.services.stac_client import STACClient
from ml.datasets.dfc2020_spec import IGNORE_INDEX

logger = logging.getLogger("satquery.multimodal.fusion")

VEGETATION_IDS = (0, 1, 2, 4)
URBAN_ID = 5
WATER_ID = 7


def _domain_comparison(
    *,
    domain: str,
    optical_criterion: str,
    sar_criterion: str,
    opt_mask: np.ndarray,
    sar_mask: np.ndarray,
    joint_valid: np.ndarray,
    pixel_area_m2: float,
) -> CrossSensorDomainComparison:
    valid_px = int(joint_valid.sum())
    o = opt_mask & joint_valid
    s = sar_mask & joint_valid
    both = o & s
    union = o | s
    o_only = o & (~s)
    s_only = s & (~o)

    def _km2(cnt: int) -> float:
        return round((cnt * pixel_area_m2) / 1_000_000.0, 5)

    o_cnt = int(o.sum())
    s_cnt = int(s.sum())
    b_cnt = int(both.sum())
    u_cnt = int(union.sum())
    iou = round(b_cnt / u_cnt, 4) if u_cnt > 0 else 0.0

    if domain == "water":
        interp = (
            f"Strong optical-SAR water concordance (IoU {iou:.2f}, {_km2(b_cnt):.3f} km² jointly supported)."
            if iou >= 0.45
            else f"Partial optical-SAR water overlap (IoU {iou:.2f}); wind-roughened water surfaces, narrow streams, or urban shadows can cause cross-sensor divergence."
        )
    elif domain == "vegetation":
        interp = (
            f"Optical NDVI/vegetation classes and SAR VH volume scattering align over {_km2(b_cnt):.3f} km² (IoU {iou:.2f}); short turf or senescent crops show weaker C-band volume scattering."
        )
    else:
        interp = (
            f"Optical urban predictions and SAR VV double-bounce (> -5 dB) jointly corroborate {_km2(b_cnt):.3f} km² (IoU {iou:.2f}); building orientation relative to radar look direction modulates SAR double-bounce strength."
        )

    return CrossSensorDomainComparison(
        domain=domain,  # type: ignore[arg-type]
        optical_criterion=optical_criterion,
        sar_criterion=sar_criterion,
        optical_area_km2=_km2(o_cnt),
        optical_pct=round(100.0 * o_cnt / valid_px, 2),
        sar_area_km2=_km2(s_cnt),
        sar_pct=round(100.0 * s_cnt / valid_px, 2),
        joint_agreement_area_km2=_km2(b_cnt),
        joint_agreement_pct=round(100.0 * b_cnt / valid_px, 2),
        optical_only_area_km2=_km2(int(o_only.sum())),
        sar_only_area_km2=_km2(int(s_only.sum())),
        agreement_iou=iou,
        interpretation=interp,
    )


class MultimodalFusionService:
    """Aligns Sentinel-2 optical and Sentinel-1 RTC SAR observations for evidence-level fusion."""

    def __init__(
        self,
        inference_service: BackendInferenceService,
        sar_service: SARAnalysisService,
        settings: Settings | None = None,
    ) -> None:
        self.inference_service = inference_service
        self.sar_service = sar_service
        self.settings = settings or get_settings()

    @property
    def output_root(self) -> Path:
        out = self.settings.output_dir
        return out if out.is_absolute() else (self.settings.repo_root / out)

    def run_optical_sar_fusion(
        self,
        request: MultimodalFusionRequest,
        stac_client: STACClient,
        sar_client: Sentinel1STACClient,
        *,
        progress_callback=None,
    ) -> MultimodalFusionResponse:
        t_start = time.perf_counter()

        def _progress(pct: int, msg: str) -> None:
            if progress_callback:
                progress_callback(pct, msg)

        _progress(5, "Validating AOI bounds for optical-SAR multimodal fusion")
        normalized_aoi, _ = validate_aoi_geometry(
            request.aoi,
            min_area_km2=self.settings.aoi_min_area_km2,
            max_area_km2=self.settings.inference_max_area_km2,
            max_vertices=self.settings.aoi_max_vertices,
        )

        _progress(15, f"Running/reusing Sentinel-2 optical segmentation ({request.optical_scene_id})")
        opt_res = self.inference_service.run_live_l1c_analysis(
            AnalysisRunRequest(
                scene_id=request.optical_scene_id,
                collection=request.optical_collection,
                aoi=request.aoi,
                force_recompute=request.force_recompute,
            ),
            stac_client,
        )

        _progress(40, f"Acquiring Sentinel-1 SAR summary ({request.sar_scene_id})")
        sar_res = self.sar_service.run_sar_analysis(
            SARAnalysisRequest(
                scene_id=request.sar_scene_id,
                collection=request.sar_collection,
                aoi=request.aoi,
                visualization_mode="dual_pol_rgb",
                force_recompute=request.force_recompute,
            ),
            sar_client,
        )

        _progress(58, "Loading optical segmentation & cached optical reflectance bands (B03/B04/B08/B11)")
        opt_tif = self.output_root / opt_res.analysis_id / "segmentation.tif"
        with rasterio.open(opt_tif) as src_opt:
            opt_crs = src_opt.crs
            opt_tf = src_opt.transform
            h, w = src_opt.height, src_opt.width
            opt_mask_cls = src_opt.read(1)
            pixel_area_m2 = validate_metric_georeferencing(opt_crs, opt_tf)

        opt_scene = stac_client.get_scene(request.optical_collection, request.optical_scene_id)
        opt_bands = acquire_band_subset_reflectance(
            opt_scene, normalized_aoi, ["B03", "B04", "B08", "B11"]
        )
        b03 = opt_bands.reflectance_bands["B03"]
        b04 = opt_bands.reflectance_bands["B04"]
        b08 = opt_bands.reflectance_bands["B08"]
        b11 = opt_bands.reflectance_bands["B11"]

        ndvi = np.where((b08 + b04) > 1e-6, (b08 - b04) / (b08 + b04 + 1e-6), np.nan)
        ndwi = np.where((b03 + b08) > 1e-6, (b03 - b08) / (b03 + b08 + 1e-6), np.nan)
        ndbi = np.where((b11 + b08) > 1e-6, (b11 - b08) / (b11 + b08 + 1e-6), np.nan)

        _progress(72, "Aligning Sentinel-1 RTC linear power onto exact Sentinel-2 10 m UTM grid")
        sar_scene = sar_client.get_scene(request.sar_collection, request.sar_scene_id)
        sar_aligned = acquire_s1_rtc_aoi_stack(
            sar_scene,
            normalized_aoi,
            sar_client,
            target_crs=opt_crs,
            target_transform=opt_tf,
            target_height=h,
            target_width=w,
            bypass_cache=request.force_recompute,
        )

        # Independent sensor validity masks & joint intersection
        tr_aoi = Transformer.from_crs("EPSG:4326", opt_crs, always_xy=True)
        aoi_utm = shapely_transform(tr_aoi.transform, shape(normalized_aoi))
        inside_aoi = geometry_mask(
            [aoi_utm], out_shape=(h, w), transform=opt_tf, invert=True, all_touched=False
        )

        optical_valid = inside_aoi & (opt_mask_cls != IGNORE_INDEX) & opt_bands.valid_mask_hw
        sar_valid = inside_aoi & sar_aligned.valid_mask
        joint_valid = optical_valid & sar_valid
        joint_px = int(joint_valid.sum())
        if joint_px == 0:
            raise ValueError(
                "Zero overlapping valid pixels exist between the Sentinel-2 optical and Sentinel-1 SAR scenes."
            )

        cloud_sar_only = inside_aoi & (~optical_valid) & sar_valid
        cloud_sar_px = int(cloud_sar_only.sum())

        # Cross-sensor domain comparisons
        vv_db = sar_aligned.vv_db
        vh_db = sar_aligned.vh_db
        ratio_db = sar_aligned.vv_vh_ratio_db

        opt_water = (opt_mask_cls == WATER_ID) | (ndwi > 0.10)
        if vv_db is not None and vh_db is not None:
            sar_water = (vv_db < -16.0) & (vh_db < -22.0)
            sar_water_desc = "Sentinel-1 specular low backscatter (VV < -16 dB & VH < -22 dB)"
        elif vv_db is not None:
            sar_water = vv_db < -16.0
            sar_water_desc = "Sentinel-1 specular low backscatter (VV < -16 dB)"
        else:
            sar_water = np.zeros((h, w), dtype=bool)
            sar_water_desc = "VV unavailable"

        opt_veg = np.isin(opt_mask_cls, VEGETATION_IDS) & (ndvi > 0.30)
        if vh_db is not None and ratio_db is not None:
            sar_veg = (vh_db > -16.0) & (ratio_db < 8.5)
            sar_veg_desc = "Sentinel-1 cross-pol volume scattering (VH > -16 dB & VV/VH < 8.5 dB)"
        elif vh_db is not None:
            sar_veg = vh_db > -16.0
            sar_veg_desc = "Sentinel-1 cross-pol scattering (VH > -16 dB)"
        else:
            sar_veg = np.zeros((h, w), dtype=bool)
            sar_veg_desc = "VH unavailable"

        opt_urban = opt_mask_cls == URBAN_ID
        if vv_db is not None:
            sar_urban = vv_db > -5.0
            sar_urban_desc = "Sentinel-1 double-bounce high backscatter (VV > -5 dB)"
        else:
            sar_urban = np.zeros((h, w), dtype=bool)
            sar_urban_desc = "VV unavailable"

        comparisons = [
            _domain_comparison(
                domain="water",
                optical_criterion="Sentinel-2 Water prediction OR NDWI > 0.10",
                sar_criterion=sar_water_desc,
                opt_mask=opt_water,
                sar_mask=sar_water,
                joint_valid=joint_valid,
                pixel_area_m2=pixel_area_m2,
            ),
            _domain_comparison(
                domain="vegetation",
                optical_criterion="Sentinel-2 Vegetation classes AND NDVI > 0.30",
                sar_criterion=sar_veg_desc,
                opt_mask=opt_veg,
                sar_mask=sar_veg,
                joint_valid=joint_valid,
                pixel_area_m2=pixel_area_m2,
            ),
            _domain_comparison(
                domain="built_up",
                optical_criterion="Sentinel-2 Urban/Built-up prediction",
                sar_criterion=sar_urban_desc,
                opt_mask=opt_urban,
                sar_mask=sar_urban,
                joint_valid=joint_valid,
                pixel_area_m2=pixel_area_m2,
            ),
        ]

        _progress(86, "Rendering aligned Optical, SAR, and Cross-Sensor Agreement overlays")
        fusion_id = f"fus_{uuid.uuid4().hex[:12]}"
        out_dir = self.output_root / fusion_id
        out_dir.mkdir(parents=True, exist_ok=True)

        # 1. Optical segmentation overlay on exact shared grid
        _, corners = write_wgs84_overlay_png(
            np.where(optical_valid, opt_mask_cls, IGNORE_INDEX).astype(np.uint8),
            output_path=out_dir / "optical_overlay.png",
            crs=opt_crs,
            transform=opt_tf,
        )

        # 2. SAR dual-pol false-color RGB on exact shared grid
        sar_rgba = _build_sar_rgba(
            vv_db=vv_db,
            vh_db=vh_db,
            ratio_db=ratio_db,
            valid_mask=sar_valid,
            mode="dual_pol_rgb",
        )
        _write_sar_wgs84_png(
            sar_rgba, output_path=out_dir / "sar_overlay.png", crs=opt_crs, transform=opt_tf
        )

        # 3. Cross-sensor evidence agreement overlay
        agr_rgba = np.zeros((4, h, w), dtype=np.uint8)
        # Base slate for joint valid pixels without high-confidence cross-sensor match
        agr_rgba[0, joint_valid] = 51
        agr_rgba[1, joint_valid] = 65
        agr_rgba[2, joint_valid] = 85
        agr_rgba[3, joint_valid] = 150
        # Vegetation agreement -> emerald (#10b981)
        veg_both = joint_valid & opt_veg & sar_veg
        agr_rgba[0, veg_both], agr_rgba[1, veg_both], agr_rgba[2, veg_both], agr_rgba[3, veg_both] = 16, 185, 129, 220
        # Built-up agreement -> amber (#f59e0b)
        urb_both = joint_valid & opt_urban & sar_urban
        agr_rgba[0, urb_both], agr_rgba[1, urb_both], agr_rgba[2, urb_both], agr_rgba[3, urb_both] = 245, 158, 11, 225
        # Water agreement -> bright cyan (#06b6d4)
        wat_both = joint_valid & opt_water & sar_water
        agr_rgba[0, wat_both], agr_rgba[1, wat_both], agr_rgba[2, wat_both], agr_rgba[3, wat_both] = 6, 182, 212, 235
        # Optical cloud-masked pixels observed by SAR -> violet (#a855f7)
        agr_rgba[0, cloud_sar_only], agr_rgba[1, cloud_sar_only], agr_rgba[2, cloud_sar_only], agr_rgba[3, cloud_sar_only] = 168, 85, 247, 210

        _write_sar_wgs84_png(
            agr_rgba, output_path=out_dir / "agreement_overlay.png", crs=opt_crs, transform=opt_tf
        )

        # Temporal compatibility check
        d_opt = date.fromisoformat(opt_res.acquisition_date[:10])
        d_sar = date.fromisoformat(sar_res.acquisition_date[:10])
        gap_days = abs((d_opt - d_sar).days)
        if gap_days <= 7:
            t_compat = "high (<=7 days)"
        elif gap_days <= 21:
            t_compat = "moderate (8-21 days)"
        else:
            t_compat = "low (>21 days)"

        warnings: list[str] = [
            "This output represents evidence-level fusion (independent optical and SAR metrics co-registered on a common 10 m UTM grid), NOT a trained multimodal neural network.",
        ]
        if gap_days > 21:
            warnings.append(
                f"Large temporal separation ({gap_days} days) between optical ({opt_res.acquisition_date}) and SAR ({sar_res.acquisition_date}) acquisitions; weather, crop harvest, or soil moisture changes may cause cross-sensor disagreement."
            )
        elif gap_days > 7:
            warnings.append(
                f"Moderate temporal separation ({gap_days} days) between optical and SAR acquisitions; transient surface moisture or wind differences may affect radar backscatter."
            )
        if cloud_sar_px > 0:
            warnings.append(
                f"{round((cloud_sar_px * pixel_area_m2) / 1_000_000.0, 4)} km² ({cloud_sar_px:,} px) were cloud-masked in Sentinel-2 optical imagery but validly observed by cloud-penetrating Sentinel-1 SAR."
            )

        _progress(100, "Optical-SAR evidence-level fusion complete")
        response = MultimodalFusionResponse(
            fusion_id=fusion_id,
            optical_analysis_id=opt_res.analysis_id,
            sar_analysis_id=sar_res.sar_analysis_id,
            optical_scene_id=opt_res.scene_id,
            optical_acquisition_date=opt_res.acquisition_date,
            sar_scene_id=sar_res.scene_id,
            sar_acquisition_date=sar_res.acquisition_date,
            sar_orbit_direction=sar_res.orbit_direction,
            temporal_gap_days=gap_days,
            temporal_compatibility=t_compat,  # type: ignore[arg-type]
            crs=opt_crs.to_string(),
            pixel_size_m=round(abs(opt_tf.a), 2),
            raster_width=w,
            raster_height=h,
            joint_valid_pixels=joint_px,
            joint_valid_area_km2=round((joint_px * pixel_area_m2) / 1_000_000.0, 5),
            optical_cloud_masked_sar_valid_pixels=cloud_sar_px,
            optical_cloud_masked_sar_valid_area_km2=round(
                (cloud_sar_px * pixel_area_m2) / 1_000_000.0, 5
            ),
            optical_overlay_url=f"/api/v1/multimodal/fusion/{fusion_id}/optical_overlay.png",
            sar_overlay_url=f"/api/v1/multimodal/fusion/{fusion_id}/sar_overlay.png",
            agreement_overlay_url=f"/api/v1/multimodal/fusion/{fusion_id}/agreement_overlay.png",
            overlay_corners=corners,
            domain_comparisons=comparisons,
            optical_ndvi_mean=round(float(np.nanmean(ndvi[joint_valid])), 4),
            optical_ndwi_mean=round(float(np.nanmean(ndwi[joint_valid])), 4),
            optical_ndbi_mean=round(float(np.nanmean(ndbi[joint_valid])), 4),
            sar_vv_mean_db=round(float(np.nanmean(vv_db[joint_valid])), 3) if vv_db is not None else None,
            sar_vh_mean_db=round(float(np.nanmean(vh_db[joint_valid])), 3) if vh_db is not None else None,
            sar_vv_vh_ratio_mean_db=round(float(np.nanmean(ratio_db[joint_valid])), 3) if ratio_db is not None else None,
            warnings=warnings,
            total_time_sec=round(time.perf_counter() - t_start, 2),
        )
        from backend.services.repository import save_multimodal_fusion

        return save_multimodal_fusion(response, normalized_aoi)
