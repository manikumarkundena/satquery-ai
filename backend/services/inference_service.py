"""Backend adapter for the locked ML baseline inference-service, persistence, and class highlights."""

from __future__ import annotations

from datetime import datetime
from functools import lru_cache
import hashlib
import logging
from pathlib import Path
import time
import uuid

import rasterio

from backend.core.config import Settings, get_settings
from backend.schemas.analysis import (
    AnalysisRunRequest,
    AnalysisRunResponse,
    ClassAreaStat,
    TensorDiagnostics,
)
from backend.schemas.model import (
    BandCompatibilityRequest,
    BandCompatibilitySchema,
    ClassDefinitionSchema,
    LockedModelBaselineSchema,
)
from backend.services.aoi_validation import validate_aoi_geometry
from backend.services.geospatial_output import (
    compute_georeferenced_class_areas,
    write_class_highlight_png,
    write_confidence_geotiff,
    write_segmentation_geotiff,
    write_wgs84_overlay_png,
)
from backend.services.raster_preprocessing import (
    PreprocessingCompatibilityError,
    acquire_l1c_aoi_stack,
)
from backend.services.repository import (
    find_matching_analysis,
    get_analysis_record,
    save_analysis_record,
)
from backend.services.stac_client import STACClient
from ml.datasets.dfc2020_spec import CLASS_NAMES, NUM_CLASSES
from ml.inference.service import SegmentationInferenceService

logger = logging.getLogger("satquery.backend.inference")


def _build_quality_warnings(
    *,
    acquisition_date: str,
    cloud_masked_pixels: int,
    valid_pixels: int,
    class_stats: list[ClassAreaStat],
    pb04_offset_applied: bool,
    radiometric_offset_source: str,
) -> list[str]:
    """Generate honest, scientifically grounded data-quality & model-limitation warnings."""
    warnings: list[str] = []

    total_aoi_px = valid_pixels + cloud_masked_pixels
    if total_aoi_px > 0 and cloud_masked_pixels > 0:
        cloud_pct = 100.0 * cloud_masked_pixels / total_aoi_px
        if cloud_pct >= 5.0:
            warnings.append(
                f"{cloud_pct:.1f}% of AOI pixels ({cloud_masked_pixels:,} px) were excluded due to "
                "cloud/cirrus/snow contamination and omitted from land-cover percentages."
            )

    # Check seasonal solar elevation risk (late autumn/winter in mid/high latitudes)
    try:
        month = datetime.fromisoformat(acquisition_date[:10]).month
        if month in (10, 11, 12, 1, 2):
            warnings.append(
                f"Acquisition date ({acquisition_date}) falls in low-sun autumn/winter months; "
                "longer shadows and senescent vegetation can increase misclassification toward Wetlands or Water."
            )
    except ValueError:
        pass

    by_name = {c.class_name: c.percentage_valid for c in class_stats}
    if by_name.get("Wetlands", 0.0) >= 10.0:
        warnings.append(
            f"Predicted Wetlands coverage ({by_name['Wetlands']:.1f}%) should be interpreted cautiously: "
            "the locked MS13 U-Net has 39.8% validation precision for Wetlands (due to minority-class weighting "
            "w=1.921), and shadowed urban parkland or moist canopy can be over-predicted as Wetlands."
        )
    if by_name.get("Barren", 0.0) >= 10.0:
        warnings.append(
            f"Predicted Barren coverage ({by_name['Barren']:.1f}%) reflects model output with 47.2% "
            "validation precision; bright rooftops, quarries, or dry bare soil can overlap spectrally."
        )

    if radiometric_offset_source != "stac_raster_bands_metadata":
        warnings.append(
            "Per-band STAC raster:bands offset metadata was incomplete; fell back to ESA processing baseline heuristic."
        )
    elif pb04_offset_applied:
        warnings.append(
            "ESA PB04.00+ radiometric offset (-0.1 / +1000 DN) was read from authoritative STAC raster:bands "
            "metadata and harmonized to the pre-PB04.00 DFC2020 training scale."
        )

    warnings.append(
        "Model predictions are derived from the locked DFC2020-trained MS13 U-Net (58.01% validation mIoU) "
        "and have not been independently ground-truthed for this region."
    )
    return warnings


class BackendInferenceService:
    """Exposes locked model metadata, compatibility audits, persistence, and real L1C segmentation."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._ml_service = SegmentationInferenceService(
            repo_root=self.settings.repo_root,
            checkpoint_path=self.settings.checkpoint_path,
            stats_path=self.settings.stats_path,
            summary_path=self.settings.summary_path,
            config_path=self.settings.config_path,
        )
        self._cached_sha256: str | None = None

    @property
    def output_root(self) -> Path:
        out = self.settings.output_dir
        return out if out.is_absolute() else (self.settings.repo_root / out)

    def get_checkpoint_sha256(self) -> str:
        if self._cached_sha256 is None and self._ml_service.checkpoint_path.is_file():
            self._cached_sha256 = hashlib.sha256(
                self._ml_service.checkpoint_path.read_bytes()
            ).hexdigest()
        return self._cached_sha256 or ""

    def get_baseline_info(self) -> LockedModelBaselineSchema:
        meta = self._ml_service.get_metadata()
        classes = [
            ClassDefinitionSchema(id=idx, name=name, color_hex=color)
            for idx, (name, color) in enumerate(
                zip(meta.class_names, meta.class_colors_hex)
            )
        ]
        return LockedModelBaselineSchema(
            run_name=meta.run_name,
            checkpoint_path=meta.checkpoint_path,
            checkpoint_exists=meta.checkpoint_exists,
            architecture=meta.architecture,
            in_channels=meta.in_channels,
            num_classes=meta.num_classes,
            expected_bands=list(meta.expected_bands),
            classes=classes,
            expected_patch_size=meta.expected_patch_size,
            normalization_mode=meta.normalization_mode,
            training_domain=meta.training_domain,
            validation_miou=meta.validation_miou,
            validation_macro_f1=meta.validation_macro_f1,
            validation_overall_accuracy=meta.validation_overall_accuracy,
            best_epoch=meta.best_epoch,
            stats_path=meta.stats_path,
            stats_loaded=meta.stats_loaded,
            test_split_untouched=True,
            real_scene_inference_enabled=True,
            inference_gate_reason=(
                "Live inference is enabled strictly for compatible 13-band Sentinel-2 "
                "Level-1C (TOA) scenes containing B01..B12 including B10 (Cirrus), with "
                "authoritative STAC radiometric offset harmonization. 12-band Level-2A "
                "(BOA) scenes remain explicitly rejected — B10 is never fabricated."
            ),
        )

    def check_compatibility(
        self, req: BandCompatibilityRequest
    ) -> BandCompatibilitySchema:
        report = self._ml_service.check_scene_compatibility(
            available_bands=req.available_bands,
            processing_level=req.processing_level,
            processing_baseline=req.processing_baseline,
            asset_protocols=req.asset_protocols,
        )
        return BandCompatibilitySchema(
            compatible=report.compatible,
            ready_for_real_inference=report.ready_for_real_inference,
            processing_level=report.processing_level,
            processing_baseline=report.processing_baseline,
            expected_bands=list(report.expected_bands),
            available_bands=list(report.available_bands),
            missing_bands=list(report.missing_bands),
            has_radiometric_offset=report.has_radiometric_offset,
            blockers=list(report.blockers),
            warnings=list(report.warnings),
            recommended_action=report.recommended_action,
        )

    def run_live_l1c_analysis(
        self,
        request: AnalysisRunRequest,
        stac_client: STACClient,
        *,
        progress_callback=None,
        owner_user_id: str | None = None,
        anon_session_hash: str | None = None,
    ) -> AnalysisRunResponse:
        """Execute (or reuse persisted) end-to-end 13-band L1C segmentation and persist results."""
        t_start = time.perf_counter()

        def _progress(pct: int, msg: str) -> None:
            if progress_callback:
                progress_callback(pct, msg)

        _progress(5, "Validating AOI geometry and geodesic area bounds")
        normalized_aoi, aoi_metrics = validate_aoi_geometry(
            request.aoi,
            min_area_km2=self.settings.aoi_min_area_km2,
            max_area_km2=self.settings.inference_max_area_km2,
            max_vertices=self.settings.aoi_max_vertices,
        )

        # Reuse persisted analysis when exact scene + AOI already exists on disk
        if not request.force_recompute:
            cached = find_matching_analysis(request.scene_id, normalized_aoi)
            if cached is not None:
                tif_path = self.output_root / cached.analysis_id / "segmentation.tif"
                ov_path = self.output_root / cached.analysis_id / "overlay.png"
                if tif_path.is_file() and ov_path.is_file():
                    logger.info(
                        "Reused persisted analysis %s for scene=%s",
                        cached.analysis_id,
                        request.scene_id,
                    )
                    _progress(100, "Reused persisted analysis record")
                    return cached

        _progress(15, f"Fetching STAC metadata and verifying 13-band compatibility ({request.scene_id})")
        scene = stac_client.get_scene(request.collection, request.scene_id)
        if not scene.compatibility.ready_for_real_inference:
            raise PreprocessingCompatibilityError(
                "Incompatible scene rejected before acquisition: "
                + " | ".join(scene.compatibility.blockers)
            )

        _progress(28, "Acquiring 13 Sentinel-2 L1C bands via windowed reads and aligning to 10 m UTM")
        acquired = acquire_l1c_aoi_stack(scene, normalized_aoi)

        _progress(72, "Running locked MS13 U-Net overlapping 256x256 tiled inference")
        infer = self._ml_service.predict_tiled_13band_raster(
            acquired.harmonized_stack_chw,
            acquired.valid_mask_hw,
            tile_size=256,
            tile_stride=192,
            batch_size=4,
        )

        _progress(88, "Exporting UTM GeoTIFF, WGS84 map overlay, and computing metric area stats")
        analysis_id = f"anl_{uuid.uuid4().hex[:12]}"
        out_dir = self.output_root / analysis_id
        geotiff_path = out_dir / "segmentation.tif"
        overlay_path = out_dir / "overlay.png"

        write_segmentation_geotiff(
            infer.class_mask,
            output_path=geotiff_path,
            crs=acquired.crs,
            transform=acquired.transform,
        )
        if infer.max_confidence is not None:
            write_confidence_geotiff(
                infer.max_confidence,
                output_path=out_dir / "confidence.tif",
                crs=acquired.crs,
                transform=acquired.transform,
            )
        _, overlay_corners = write_wgs84_overlay_png(
            infer.class_mask,
            output_path=overlay_path,
            crs=acquired.crs,
            transform=acquired.transform,
        )

        area_stats = compute_georeferenced_class_areas(
            infer.class_mask,
            crs=acquired.crs,
            transform=acquired.transform,
        )
        class_stat_objs = [ClassAreaStat(**c) for c in area_stats["classes"]]
        total_sec = round(time.perf_counter() - t_start, 2)
        meta = self._ml_service.get_metadata()

        quality_warnings = _build_quality_warnings(
            acquisition_date=scene.acquisition_date,
            cloud_masked_pixels=acquired.cloud_masked_pixels,
            valid_pixels=int(area_stats["valid_pixels"]),
            class_stats=class_stat_objs,
            pb04_offset_applied=acquired.pb04_offset_applied,
            radiometric_offset_source=acquired.radiometric_offset_source,
        )

        preprocessing_config = {
            "norm_mode": meta.normalization_mode,
            "stats_path": meta.stats_path,
            "clip_max_dn": 10000.0,
            "z_clip": 10.0,
            "target_gsd_m": 10.0,
            "continuous_resampling": "bilinear",
            "mask_resampling": "nearest",
            "radiometric_offset_source": acquired.radiometric_offset_source,
            "pb04_offset_applied": acquired.pb04_offset_applied,
            "cloud_mask_source": acquired.cloud_mask_source,
            "tile_size": infer.tile_size,
            "tile_stride": infer.tile_stride,
        }

        response = AnalysisRunResponse(
            analysis_id=analysis_id,
            status="completed",
            reused_from_cache=False,
            scene_id=scene.scene_id,
            collection=scene.collection,
            acquisition_date=scene.acquisition_date,
            processing_level=scene.processing_level,
            processing_baseline=scene.processing_baseline,
            model_run_name=meta.run_name,
            checkpoint_path=meta.checkpoint_path,
            checkpoint_sha256=self.get_checkpoint_sha256(),
            preprocessing_config=preprocessing_config,
            aoi_geojson=normalized_aoi,
            crs=str(acquired.crs),
            pixel_resolution_m=round(abs(float(acquired.transform.a)), 3),
            raster_shape=[int(infer.class_mask.shape[0]), int(infer.class_mask.shape[1])],
            aoi_metrics=aoi_metrics,
            valid_pixels=int(area_stats["valid_pixels"]),
            ignored_pixels=int(area_stats["ignored_pixels"]),
            cloud_masked_pixels=acquired.cloud_masked_pixels,
            valid_area_km2=float(area_stats["valid_area_km2"]),
            ignored_area_km2=float(area_stats["ignored_area_km2"]),
            overlay_url=f"{self.settings.api_prefix}/analysis/{analysis_id}/overlay.png",
            overlay_coordinates_wgs84=overlay_corners,
            geotiff_download_url=f"{self.settings.api_prefix}/analysis/{analysis_id}/geotiff",
            class_statistics=class_stat_objs,
            quality_warnings=quality_warnings,
            tensor_diagnostics=TensorDiagnostics(
                band_order=list(infer.band_order),
                tensor_shape=list(infer.tensor_shape),
                harmonized_dn_range=list(infer.harmonized_dn_range),
                normalized_z_range=list(infer.normalized_z_range),
                per_band_harmonized_mean=infer.per_band_harmonized_mean,
                pb04_offset_applied=acquired.pb04_offset_applied,
                radiometric_offset_source=acquired.radiometric_offset_source,
                cloud_mask_source=acquired.cloud_mask_source,
                asset_source_mirror=acquired.asset_source_mirror,
                device=infer.device,
                tile_size=infer.tile_size,
                tile_stride=infer.tile_stride,
                num_tiles=infer.num_tiles,
                acquisition_time_sec=acquired.acquisition_time_sec,
                inference_time_ms=infer.inference_time_ms,
                total_time_sec=total_sec,
                mean_confidence=infer.mean_confidence,
                low_confidence_pct=infer.low_confidence_pct,
                confidence_calibrated=infer.confidence_calibrated,
                cache_band_hits=acquired.cache_band_hits,
                cache_band_fetches=acquired.cache_band_fetches,
            ),
        )

        persisted = save_analysis_record(
            response,
            normalized_aoi,
            owner_user_id=owner_user_id,
            anon_session_hash=anon_session_hash,
        )
        _progress(100, "Analysis completed and persisted")
        logger.info(
            "Completed & persisted live L1C inference %s: scene=%s grid=%dx%d tiles=%d device=%s total=%.2fs",
            analysis_id,
            scene.scene_id,
            infer.class_mask.shape[0],
            infer.class_mask.shape[1],
            infer.num_tiles,
            infer.device,
            total_sec,
        )
        return persisted

    def get_or_create_class_highlight_png(
        self, analysis_id: str, class_id: int
    ) -> tuple[Path, list[list[float]], str]:
        """Generate (or reuse) a single-class RGBA highlight overlay from the saved GeoTIFF."""
        if class_id < 0 or class_id >= NUM_CLASSES:
            raise ValueError(f"Invalid class_id {class_id}; expected 0..{NUM_CLASSES - 1}.")
        record = get_analysis_record(analysis_id)
        if record is None:
            raise FileNotFoundError(f"Analysis record {analysis_id} not found.")

        out_dir = self.output_root / analysis_id
        tif_path = out_dir / "segmentation.tif"
        if not tif_path.is_file():
            raise FileNotFoundError(f"GeoTIFF artifact missing for {analysis_id}.")

        hl_path = out_dir / f"highlight_class_{class_id}.png"
        if hl_path.is_file():
            return hl_path, record.overlay_coordinates_wgs84, CLASS_NAMES[class_id]

        with rasterio.open(tif_path) as src:
            mask = src.read(1)
            _, corners = write_class_highlight_png(
                mask,
                target_class_id=class_id,
                output_path=hl_path,
                crs=src.crs,
                transform=src.transform,
            )
        return hl_path, corners, CLASS_NAMES[class_id]


@lru_cache(maxsize=1)
def get_inference_service() -> BackendInferenceService:
    return BackendInferenceService()
