"""Evidence-grounded Natural Language Query (NLQ) orchestrator for SatQuery AI.

Every quantitative statement is strictly traceable to deterministic geospatial tools
and persisted analysis records. Supports an environment-configurable LLM provider
without hardcoding credentials and cleanly degrades/reports when unavailable.
"""

from __future__ import annotations

from datetime import date
import json
import logging
import os
import re
import time
from typing import Any

import httpx

from backend.core.config import Settings, get_settings
from backend.schemas.analysis import AnalysisRunResponse
from backend.schemas.intelligence import (
    EvidenceCard,
    MapActionDirective,
    NLQueryRequest,
    NLQueryResponse,
    SpectralIndexType,
    ToolTraceStep,
)
from backend.services.aoi_validation import AOIValidationError
from backend.services.raster_preprocessing import (
    LiveAcquisitionError,
    PreprocessingCompatibilityError,
)
from backend.services.repository import get_analysis_record
from backend.services.stac_client import STACClient, STACNotFoundError, STACServiceError
from backend.services.tool_registry import (
    GeospatialToolRegistry,
    resolve_class_id_from_text,
)
from ml.datasets.dfc2020_spec import CLASS_NAMES

logger = logging.getLogger("satquery.nlq")

_UNSUPPORTED_KEYWORDS = (
    "population",
    "gdp",
    "property owner",
    "who owns",
    "real estate",
    "stock price",
    "weather forecast",
    "next year's rainfall",
    "predict rainfall",
    "temperature tomorrow",
    "traffic",
    "crime rate",
    "soil nitrogen",
    "underground",
    "subsurface",
)

_ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")


def _detect_llm_config(settings: Settings) -> tuple[str | None, str | None, str | None]:
    """Detect optional environment-configured LLM provider without hardcoding keys."""
    provider = (settings.llm_provider or os.environ.get("SATQUERY_LLM_PROVIDER") or "").strip().lower()
    api_key = settings.llm_api_key
    model = settings.llm_model

    if not api_key:
        if provider == "openai" or (not provider and os.environ.get("OPENAI_API_KEY")):
            provider = "openai"
            api_key = os.environ.get("OPENAI_API_KEY")
            model = model or "gpt-4o-mini"
        elif provider == "gemini" or (
            not provider
            and (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
        ):
            provider = "gemini"
            api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
            model = model or "gemini-2.0-flash"
        elif provider == "anthropic" or (not provider and os.environ.get("ANTHROPIC_API_KEY")):
            provider = "anthropic"
            api_key = os.environ.get("ANTHROPIC_API_KEY")
            model = model or "claude-3-5-haiku-latest"

    if provider and api_key:
        return provider, api_key, model
    return None, None, None


def _synthesize_with_llm(
    *,
    provider: str,
    api_key: str,
    model: str,
    query: str,
    evidence_payload: dict[str, Any],
    base_url: str | None = None,
    timeout: float = 20.0,
) -> str | None:
    """Optionally phrase a strictly grounded narrative over verified tool JSON."""
    system_prompt = (
        "You are SatQuery AI's scientific geospatial analyst. Summarize ONLY the verified "
        "JSON evidence provided below to answer the user's question concisely (2-4 sentences). "
        "STRICT RULES: Never invent numbers, scenes, dates, confidence scores, or ground-truth claims. "
        "Always clearly distinguish model predictions from independently verified ground truth, "
        "cite the exact scene ID(s) and date(s), and mention key limitations when relevant."
    )
    user_content = f"User question: {query}\n\nVerified tool evidence JSON:\n{json.dumps(evidence_payload, indent=2)}"

    try:
        with httpx.Client(timeout=timeout) as client:
            if provider == "openai":
                url = (base_url or "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
                resp = client.post(
                    url,
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": model,
                        "temperature": 0.0,
                        "max_tokens": 300,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_content},
                        ],
                    },
                )
                if resp.status_code == 200:
                    return resp.json()["choices"][0]["message"]["content"].strip()
            elif provider == "gemini":
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
                resp = client.post(
                    url,
                    json={
                        "contents": [
                            {"parts": [{"text": f"{system_prompt}\n\n{user_content}"}]}
                        ],
                        "generationConfig": {"temperature": 0.0, "maxOutputTokens": 300},
                    },
                )
                if resp.status_code == 200:
                    return resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception as exc:
        logger.warning("Configured LLM synthesis failed (%s); falling back to deterministic synthesis: %s", provider, exc)
    return None


def _classify_intent(query: str) -> tuple[str, dict[str, Any]]:
    """Deterministically classify user analytical intent and extract parameters."""
    q = query.lower().strip()

    # Check unsupported domain queries first
    if any(kw in q for kw in _UNSUPPORTED_KEYWORDS):
        return "unsupported", {}

    # Extract any explicit ISO dates from the query
    dates = _ISO_DATE_RE.findall(q)

    # 1. Limitations / uncertainty / accuracy / provenance
    if any(
        kw in q
        for kw in (
            "limitation",
            "limitations",
            "uncertain",
            "accuracy",
            "reliable",
            "caveat",
            "ground truth",
            "miou",
            "model info",
        )
    ):
        return "limitations", {"dates": dates}

    # 2. Cloud exclusion / data quality
    if any(
        kw in q
        for kw in (
            "cloud",
            "clouds",
            "excluded",
            "masked",
            "nodata",
            "quality",
            "valid pixel",
            "contamination",
        )
    ):
        return "cloud_quality", {"dates": dates}

    # 3. Vegetation to built-up / urbanization change
    if (
        ("change" in q or "changed" in q or "convert" in q or "transition" in q or "loss" in q)
        and any(v in q for v in ("vegetation", "forest", "green", "cropland", "tree"))
        and any(u in q for u in ("built-up", "built up", "urban", "city", "impervious"))
    ):
        return "veg_to_builtup_change", {"dates": dates}

    # 4. General temporal comparison / change between dates
    if any(
        kw in q
        for kw in (
            "compare",
            "comparison",
            "between two",
            "two dates",
            "two observation",
            "over time",
            "temporal",
            "changed",
            "change detection",
            "difference between",
        )
    ):
        return "temporal_compare", {"dates": dates}

    # 5. Spectral indices (NDVI / NDWI / NDBI)
    if (
        "ndvi" in q
        or "vegetation index" in q
        or "greenness" in q
        or "how green" in q
        or "greenery" in q
        or "green cover" in q
    ):
        return "spectral_index", {"index_type": "NDVI", "dates": dates}
    if "ndwi" in q or "water index" in q:
        return "spectral_index", {"index_type": "NDWI", "dates": dates}
    if "ndbi" in q or "built-up index" in q or "built up index" in q or "urban index" in q:
        return "spectral_index", {"index_type": "NDBI", "dates": dates}

    # 6. Highlight specific predicted class
    cid = resolve_class_id_from_text(q)
    if cid is None and any(w in q for w in ("lake", "lakes", "river", "rivers", "pond", "ponds")):
        cid = 7  # Water
    if any(kw in q for kw in ("highlight", "show me", "show ", "locate", "where is", "where are", "display")):
        if cid is not None:
            return "highlight_class", {"class_id": cid, "dates": dates}

    # 7. Percentage / area of a specific class
    if cid is not None and any(
        kw in q
        for kw in (
            "percent",
            "percentage",
            "%",
            "how much",
            "area",
            "coverage",
            "proportion",
            "share",
            "km",
            "hectare",
        )
    ):
        return "class_area", {"class_id": cid, "dates": dates}

    # 8. General land-cover summary / segmentation
    if any(
        kw in q
        for kw in (
            "land cover",
            "land-cover",
            "segment",
            "classify",
            "breakdown",
            "composition",
            "analyze this",
            "analyse this",
        )
    ):
        return "landcover_summary", {"dates": dates}

    # 9. Scene discovery
    if any(kw in q for kw in ("find scene", "search scene", "available scene", "available image", "observations")):
        return "discover_scenes", {"dates": dates}

    if cid is not None:
        return "class_area", {"class_id": cid, "dates": dates}

    return "unsupported", {"dates": dates}


class NLQOrchestrator:
    """Orchestrates deterministic geospatial tool calls to answer natural language queries."""

    def __init__(
        self,
        registry: GeospatialToolRegistry | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.registry = registry or GeospatialToolRegistry()

    def _validate_inline_dates(self, dates: list[str]) -> str | None:
        if len(dates) >= 2:
            try:
                d1 = date.fromisoformat(dates[0])
                d2 = date.fromisoformat(dates[1])
                if d1 > d2:
                    return (
                        f"Invalid date range in query: start date ({dates[0]}) is after end date ({dates[1]})."
                    )
            except ValueError as exc:
                return f"Invalid calendar date in query: {exc}"
        for ds in dates:
            try:
                d = date.fromisoformat(ds)
                if d > date.today():
                    return f"Invalid future date ({ds}): Sentinel-2 cannot observe future dates."
                if d < date(2015, 6, 23):
                    return f"Invalid date ({ds}): Sentinel-2A launched on 2015-06-23."
            except ValueError as exc:
                return f"Invalid calendar date '{ds}': {exc}"
        return None

    def _ensure_segmentation(
        self,
        request: NLQueryRequest,
        trace: list[ToolTraceStep],
    ) -> AnalysisRunResponse:
        """Reuse active persisted analysis or acquire/run live L1C segmentation."""
        if request.active_analysis_id:
            existing = get_analysis_record(request.active_analysis_id)
            if existing is not None:
                # Only reuse if user didn't explicitly switch to a different scene
                if not request.selected_scene_id or existing.scene_id == request.selected_scene_id:
                    trace.append(
                        ToolTraceStep(
                            step=len(trace) + 1,
                            tool_name="get_analysis_record",
                            status="reused",
                            duration_ms=1.0,
                            summary=f"Reused persisted analysis {existing.analysis_id} ({existing.scene_id}, {existing.acquisition_date}).",
                            inputs={"analysis_id": existing.analysis_id},
                        )
                    )
                    return existing

        if request.aoi is None:
            raise ValueError("NEEDS_AOI")

        collection = request.selected_collection or "sentinel-2-l1c"
        scene_id = request.selected_scene_id

        # If no scene selected yet, discover best compatible L1C scene automatically
        if not scene_id:
            t0 = time.perf_counter()
            search = self.registry.discover_scenes(
                aoi=request.aoi,
                start_date=request.start_date,
                end_date=request.end_date,
                max_cloud_cover=request.max_cloud_cover,
                collection=collection,
                limit=10,
            )
            ms = round((time.perf_counter() - t0) * 1000.0, 1)
            if not search.scenes:
                trace.append(
                    ToolTraceStep(
                        step=len(trace) + 1,
                        tool_name="discover_scenes",
                        status="failed",
                        duration_ms=ms,
                        summary=f"No {collection} scenes found for AOI and filters.",
                        inputs={"collection": collection, "max_cloud_cover": request.max_cloud_cover},
                    )
                )
                raise LookupError(
                    f"No {collection} satellite observations matched your AOI, date range, and cloud cover limit."
                )
            scene_id = search.scenes[0].scene_id
            trace.append(
                ToolTraceStep(
                    step=len(trace) + 1,
                    tool_name="discover_scenes",
                    status="completed",
                    duration_ms=ms,
                    summary=f"Found {search.returned_count} live {collection} scenes; selected {scene_id} ({search.scenes[0].acquisition_date}, {search.scenes[0].cloud_cover}% cloud).",
                    inputs={"collection": collection, "max_cloud_cover": request.max_cloud_cover},
                )
            )

        t1 = time.perf_counter()
        result = self.registry.run_landcover_segmentation(
            scene_id=scene_id,
            collection=collection,
            aoi=request.aoi,
        )
        ms_seg = round((time.perf_counter() - t1) * 1000.0, 1)
        trace.append(
            ToolTraceStep(
                step=len(trace) + 1,
                tool_name="run_landcover_segmentation",
                status="reused" if result.reused_from_cache else "completed",
                duration_ms=ms_seg,
                summary=(
                    f"{'Reused persisted' if result.reused_from_cache else 'Executed live 13-band CUDA'} "
                    f"segmentation {result.analysis_id} on {result.scene_id} ({result.acquisition_date}, {result.valid_area_km2:.3f} km² valid)."
                ),
                inputs={"scene_id": scene_id, "collection": collection},
            )
        )
        return result

    def _resolve_two_scenes_for_compare(
        self,
        request: NLQueryRequest,
        trace: list[ToolTraceStep],
    ) -> tuple[str, str, str]:
        """Resolve two distinct observation scene IDs for temporal comparison."""
        collection = request.selected_collection or "sentinel-2-l1c"
        if "l2a" in collection.lower():
            raise PreprocessingCompatibilityError(
                "Temporal land-cover comparison requires compatible 13-band Sentinel-2 L1C scenes "
                "(B10 Cirrus is absent in L2A collections). Switch collection to 'sentinel-2-l1c'."
            )

        if request.selected_scene_id and request.compare_scene_id:
            if request.selected_scene_id != request.compare_scene_id:
                return request.selected_scene_id, request.compare_scene_id, collection

        # Pick two distinct dates from available_scene_ids if supplied
        unique_avail = list(dict.fromkeys(request.available_scene_ids))
        if request.selected_scene_id and request.selected_scene_id not in unique_avail:
            unique_avail.insert(0, request.selected_scene_id)

        if len(unique_avail) >= 2:
            # Prefer earliest and latest scenes to maximize temporal span
            return unique_avail[-1], unique_avail[0], collection

        if request.aoi is None:
            raise ValueError("NEEDS_AOI")

        t0 = time.perf_counter()
        search = self.registry.discover_scenes(
            aoi=request.aoi,
            start_date=request.start_date,
            end_date=request.end_date,
            max_cloud_cover=max(request.max_cloud_cover, 20.0),
            collection=collection,
            limit=20,
        )
        ms = round((time.perf_counter() - t0) * 1000.0, 1)

        # Deduplicate by acquisition_date so we compare two distinct dates
        by_date: dict[str, str] = {}
        for s in search.scenes:
            if s.acquisition_date not in by_date:
                by_date[s.acquisition_date] = s.scene_id

        sorted_dates = sorted(by_date.keys())
        if len(sorted_dates) < 2:
            trace.append(
                ToolTraceStep(
                    step=len(trace) + 1,
                    tool_name="discover_scenes",
                    status="failed",
                    duration_ms=ms,
                    summary=f"Only {len(sorted_dates)} distinct observation date(s) found for temporal comparison.",
                    inputs={"collection": collection},
                )
            )
            raise LookupError(
                f"Temporal comparison requires at least two distinct observation dates, but only "
                f"{len(sorted_dates)} matching scene date was found. Expand the observation window or cloud threshold."
            )

        before_id = by_date[sorted_dates[0]]
        after_id = by_date[sorted_dates[-1]]
        trace.append(
            ToolTraceStep(
                step=len(trace) + 1,
                tool_name="discover_scenes",
                status="completed",
                duration_ms=ms,
                summary=f"Selected earliest ({sorted_dates[0]}: {before_id}) and latest ({sorted_dates[-1]}: {after_id}) compatible L1C scenes.",
                inputs={"collection": collection, "dates_found": len(sorted_dates)},
            )
        )
        return before_id, after_id, collection

    def answer_query(self, request: NLQueryRequest) -> NLQueryResponse:
        provider, api_key, model = _detect_llm_config(self.settings)
        llm_status = (
            f"{provider}:{model}"
            if (provider and api_key)
            else "unavailable (deterministic tool-grounded mode active)"
        )

        if request.require_llm and not (provider and api_key):
            return NLQueryResponse(
                query=request.query,
                intent="llm_check",
                status="llm_unavailable",
                answer=(
                    "External LLM synthesis was explicitly requested, but no LLM API credentials "
                    "(SATQUERY_LLM_API_KEY, OPENAI_API_KEY, GEMINI_API_KEY, or ANTHROPIC_API_KEY) "
                    "are configured in the backend environment. Configure credentials or run in "
                    "deterministic evidence-grounded mode."
                ),
                llm_provider_status="unavailable",
                grounded_in_evidence=True,
                limitations=[
                    "No external LLM credentials configured; zero responses are fabricated."
                ],
            )

        intent, params = _classify_intent(request.query)
        trace: list[ToolTraceStep] = []
        cards: list[EvidenceCard] = []
        limitations: list[str] = []

        # Validate explicit dates if user typed dates in query
        date_err = self._validate_inline_dates(params.get("dates", []))
        if date_err:
            return NLQueryResponse(
                query=request.query,
                intent=intent,
                status="rejected",
                answer=date_err,
                llm_provider_status=llm_status,
                grounded_in_evidence=True,
                limitations=["Date validation failed prior to STAC catalog query."],
            )

        # Reject out-of-scope / unsupported questions honestly
        if intent == "unsupported":
            return NLQueryResponse(
                query=request.query,
                intent="unsupported",
                status="rejected",
                answer=(
                    "This question cannot be answered from Sentinel-2 optical imagery and SatQuery AI's "
                    "8-class land-cover segmentation model. SatQuery AI does not fabricate socioeconomic "
                    "statistics, ownership records, weather forecasts, or unsupported measurements. "
                    "Ask about predicted land-cover percentages, water/urban/forest highlighting, "
                    "NDVI/NDWI/NDBI spectral indices, cloud exclusion, temporal land-cover comparison, "
                    "or model limitations."
                ),
                llm_provider_status=llm_status,
                grounded_in_evidence=True,
                limitations=[
                    "Supported analytical scope: Sentinel-2 STAC discovery, 8-class DFC2020 land-cover predictions, NDVI/NDWI/NDBI indices, cloud/quality auditing, and two-date change comparisons."
                ],
                suggested_followups=[
                    "What percentage of this region is built-up?",
                    "Calculate the vegetation index for this region.",
                    "What are the limitations of this analysis?",
                ],
            )

        try:
            # ------------------------------------------------------------------
            # Intent: Limitations & Model Provenance
            # ------------------------------------------------------------------
            if intent == "limitations":
                t0 = time.perf_counter()
                if request.selected_scene_id and request.selected_collection:
                    qa = self.registry.assess_scene_quality(
                        scene_id=request.selected_scene_id,
                        collection=request.selected_collection,
                        analysis_id=request.active_analysis_id,
                    )
                else:
                    baseline = self.registry.inference_service.get_baseline_info()
                    qa = {
                        "scene_id": None,
                        "model_validation_miou_pct": round((baseline.validation_miou or 0.5801) * 100, 2),
                        "model_limitations": [
                            "Locked MS13 U-Net achieves 58.01% mIoU (70.33% macro F1, 82.65% OA) on 986 DFC2020 validation patches.",
                            "All DFC2020 reprocessed splits originate from the original DFC2020 test partition; independent global geographic generalization is not claimed.",
                            "Minority-class validation precision is lower for Wetlands (39.8%), Barren (47.2%), and Shrubland (47.7%) than for Water (99.4%), Forest (91.4%), and Urban/Built-up (86.0%).",
                            "Locked checkpoint requires 13 Sentinel-2 L1C TOA bands (including B10 Cirrus); 12-band L2A BOA scenes are explicitly rejected.",
                            "Outputs represent statistical model predictions, not independently verified field ground truth.",
                        ],
                    }
                ms = round((time.perf_counter() - t0) * 1000.0, 1)
                trace.append(
                    ToolTraceStep(
                        step=1,
                        tool_name="assess_scene_quality",
                        status="completed",
                        duration_ms=ms,
                        summary="Compiled locked model validation metrics, per-class precision bounds, and active scene/analysis caveats.",
                        inputs={"scene_id": request.selected_scene_id, "analysis_id": request.active_analysis_id},
                    )
                )
                lims = list(qa.get("model_limitations", [])) + list(qa.get("quality_warnings", []))
                cards.append(
                    EvidenceCard(
                        title="Locked Model Validation Benchmark",
                        kind="limitation",
                        primary_value="58.01% mIoU",
                        subtitle="Macro F1 70.33% · OA 82.65% (DFC2020 val split; test untouched)",
                        provenance="checkpoints/unet_ms13_wce_dice_e10/best.pt",
                        details={"wetlands_precision_pct": 39.8, "barren_precision_pct": 47.2, "water_precision_pct": 99.4},
                    )
                )
                if qa.get("scene_id"):
                    cards.append(
                        EvidenceCard(
                            title="Scene Data Quality",
                            kind="quality",
                            primary_value=f"{qa.get('scene_wide_cloud_cover_pct', 'N/A')}% scene cloud",
                            subtitle=f"{qa['scene_id']} ({qa['acquisition_date']}) · PB {qa.get('processing_baseline')}",
                            provenance="Element84 Earth Search STAC",
                        )
                    )
                answer = (
                    "Key limitations of this analysis: (1) Predictions come from the locked DFC2020-trained "
                    "13-band MS13 U-Net (58.01% validation mIoU, 82.65% overall accuracy) and are NOT independently "
                    "verified ground truth; (2) per-class precision is high for Water (99.4%), Forest (91.4%), and "
                    "Urban/Built-up (86.0%), but substantially lower for Wetlands (39.8%) and Barren (47.2%); "
                    "(3) Sentinel-2 L1C is Top-of-Atmosphere reflectance sensitive to seasonal sun angle and haze; "
                    "and (4) DFC2020 splits sample a single benchmark partition without guaranteed global generalization."
                )
                if qa.get("aoi_cloud_masked_pixels"):
                    answer += f" For the active AOI, {qa['aoi_cloud_masked_pixels']:,} pixels ({qa['aoi_cloud_masked_pct']}%) were excluded for clouds/cirrus/snow."

                return NLQueryResponse(
                    query=request.query,
                    intent=intent,
                    status="answered",
                    answer=self._maybe_llm_phrase(provider, api_key, model, request.query, qa, answer),
                    llm_provider_status=llm_status,
                    tool_trace=trace,
                    evidence_cards=cards,
                    limitations=lims,
                    suggested_followups=[
                        "How much of the AOI was excluded because of clouds?",
                        "What percentage of this region is built-up?",
                    ],
                )

            # ------------------------------------------------------------------
            # Intent: Cloud Exclusion & Scene Quality
            # ------------------------------------------------------------------
            if intent == "cloud_quality":
                if not request.selected_scene_id and request.aoi is None:
                    return self._clarify(
                        request.query,
                        intent,
                        "Please draw an Area of Interest (AOI) and select a Sentinel-2 scene so I can measure exact AOI cloud exclusion.",
                        llm_status,
                    )
                analysis_rec: AnalysisRunResponse | None = None
                if request.active_analysis_id:
                    analysis_rec = get_analysis_record(request.active_analysis_id)
                elif (
                    request.aoi is not None
                    and request.selected_scene_id
                    and (request.selected_collection or "sentinel-2-l1c") == "sentinel-2-l1c"
                ):
                    analysis_rec = self._ensure_segmentation(request, trace)

                scene_id = (
                    analysis_rec.scene_id
                    if analysis_rec
                    else request.selected_scene_id
                )
                collection = (
                    analysis_rec.collection
                    if analysis_rec
                    else (request.selected_collection or "sentinel-2-l1c")
                )
                if not scene_id:
                    return self._clarify(
                        request.query,
                        intent,
                        "Please select a Sentinel-2 scene from the search results to inspect cloud exclusion.",
                        llm_status,
                    )

                t0 = time.perf_counter()
                qa = self.registry.assess_scene_quality(
                    scene_id=scene_id,
                    collection=collection,
                    analysis_id=analysis_rec.analysis_id if analysis_rec else None,
                )
                ms = round((time.perf_counter() - t0) * 1000.0, 1)
                trace.append(
                    ToolTraceStep(
                        step=len(trace) + 1,
                        tool_name="assess_scene_quality",
                        status="completed",
                        duration_ms=ms,
                        summary=f"Audited cloud masking and scene quality for {scene_id} ({qa['acquisition_date']}).",
                        inputs={"scene_id": scene_id, "collection": collection},
                    )
                )
                if analysis_rec:
                    cloud_px = qa["aoi_cloud_masked_pixels"]
                    cloud_km2 = qa["aoi_cloud_masked_area_km2"]
                    cloud_pct = qa["aoi_cloud_masked_pct"]
                    cards.append(
                        EvidenceCard(
                            title="AOI Cloud Exclusion",
                            kind="quality",
                            primary_value=f"{cloud_pct:.2f}% ({cloud_km2:.4f} km²)",
                            subtitle=f"{cloud_px:,} cloud/cirrus/snow pixels masked · {qa['aoi_valid_area_km2']:.3f} km² valid",
                            provenance=f"{scene_id} ({qa['cloud_mask_source']})",
                        )
                    )
                    answer = (
                        f"For scene {scene_id} ({qa['acquisition_date']}), {cloud_pct:.2f}% of the AOI "
                        f"({cloud_km2:.4f} km², {cloud_px:,} pixels at 10 m resolution) was excluded due to "
                        f"cloud/cirrus/snow masking ({qa['cloud_mask_source']}), leaving {qa['aoi_valid_area_km2']:.3f} km² "
                        f"({qa['aoi_valid_pixels']:,} pixels) of valid cloud-free observations. Scene-wide STAC cloud "
                        f"cover across the full 100×100 km tile is {qa.get('scene_wide_cloud_cover_pct', 'N/A')}%."
                    )
                else:
                    cards.append(
                        EvidenceCard(
                            title="Scene-Wide Cloud Cover",
                            kind="quality",
                            primary_value=f"{qa.get('scene_wide_cloud_cover_pct', 'N/A')}%",
                            subtitle=f"{scene_id} ({qa['acquisition_date']}) — run AOI analysis for pixel-level AOI cloud area",
                            provenance="Element84 Earth Search STAC",
                        )
                    )
                    answer = (
                        f"Scene {scene_id} ({qa['acquisition_date']}) reports {qa.get('scene_wide_cloud_cover_pct', 'N/A')}% "
                        f"tile-wide cloud cover in STAC metadata. Run segmentation or a spectral index on a compatible "
                        f"scene to compute exact pixel-level cloud exclusion inside your drawn AOI."
                    )

                return NLQueryResponse(
                    query=request.query,
                    intent=intent,
                    status="answered",
                    answer=self._maybe_llm_phrase(provider, api_key, model, request.query, qa, answer),
                    llm_provider_status=llm_status,
                    tool_trace=trace,
                    evidence_cards=cards,
                    analysis_result=analysis_rec.model_dump() if analysis_rec else None,
                    limitations=qa.get("quality_warnings", qa.get("model_limitations", []))[:3],
                )

            # ------------------------------------------------------------------
            # Intent: Spectral Index (NDVI / NDWI / NDBI)
            # ------------------------------------------------------------------
            if intent == "spectral_index":
                if request.aoi is None:
                    return self._clarify(
                        request.query,
                        intent,
                        "Please draw an Area of Interest (AOI) polygon on the map before computing a spectral index.",
                        llm_status,
                    )
                idx_type: SpectralIndexType = params["index_type"]
                collection = request.selected_collection or "sentinel-2-l1c"
                scene_id = request.selected_scene_id
                if not scene_id:
                    t0 = time.perf_counter()
                    sr = self.registry.discover_scenes(
                        aoi=request.aoi,
                        start_date=request.start_date,
                        end_date=request.end_date,
                        max_cloud_cover=request.max_cloud_cover,
                        collection=collection,
                        limit=10,
                    )
                    if not sr.scenes:
                        raise LookupError("No matching Sentinel-2 scenes found for the selected AOI and filters.")
                    scene_id = sr.scenes[0].scene_id
                    trace.append(
                        ToolTraceStep(
                            step=len(trace) + 1,
                            tool_name="discover_scenes",
                            status="completed",
                            duration_ms=round((time.perf_counter() - t0) * 1000.0, 1),
                            summary=f"Selected {scene_id} ({sr.scenes[0].acquisition_date}) for {idx_type}.",
                            inputs={"collection": collection},
                        )
                    )

                t1 = time.perf_counter()
                idx_res = self.registry.compute_spectral_index(
                    index_type=idx_type,
                    scene_id=scene_id,
                    collection=collection,
                    aoi=request.aoi,
                )
                trace.append(
                    ToolTraceStep(
                        step=len(trace) + 1,
                        tool_name="compute_spectral_index",
                        status="reused" if idx_res.reused_from_cache else "completed",
                        duration_ms=round((time.perf_counter() - t1) * 1000.0, 1),
                        summary=f"Computed {idx_type} on {idx_res.scene_id} ({idx_res.acquisition_date}): mean={idx_res.mean:.3f}, median={idx_res.median:.3f}.",
                        inputs={"index_type": idx_type, "scene_id": scene_id, "bands": idx_res.bands_used},
                    )
                )

                top_cat = max(idx_res.category_breakdown, key=lambda c: c.pixels)
                cards.append(
                    EvidenceCard(
                        title=f"{idx_type} Mean / Median",
                        kind="spectral_index",
                        primary_value=f"{idx_res.mean:.3f} / {idx_res.median:.3f}",
                        subtitle=f"P10–P90: [{idx_res.p10:.3f}, {idx_res.p90:.3f}] · {idx_res.valid_area_km2:.3f} km² valid",
                        provenance=f"{idx_res.scene_id} ({idx_res.acquisition_date}) · {idx_res.formula}",
                    )
                )
                cards.append(
                    EvidenceCard(
                        title=f"Dominant {idx_type} Band",
                        kind="metric",
                        primary_value=f"{top_cat.percentage_valid:.1f}% ({top_cat.area_km2:.3f} km²)",
                        subtitle=f"{top_cat.label} ({top_cat.range_label})",
                        provenance=f"{idx_res.crs} · {idx_res.pixel_resolution_m} m",
                    )
                )

                answer = (
                    f"{idx_type} computed from real Sentinel-2 bands ({idx_res.formula}) on scene "
                    f"{idx_res.scene_id} ({idx_res.acquisition_date}) over {idx_res.valid_area_km2:.3f} km² "
                    f"of valid cloud-free AOI ({idx_res.crs}): mean {idx_type} = {idx_res.mean:.3f}, "
                    f"median = {idx_res.median:.3f} (std = {idx_res.std:.3f}, 10th–90th percentile = "
                    f"[{idx_res.p10:.3f}, {idx_res.p90:.3f}]). The largest share ({top_cat.percentage_valid:.1f}%, "
                    f"{top_cat.area_km2:.3f} km²) falls in '{top_cat.label}' ({top_cat.range_label}). "
                    f"Note: {idx_res.interpretation_disclaimer}"
                )

                return NLQueryResponse(
                    query=request.query,
                    intent=intent,
                    status="answered",
                    answer=self._maybe_llm_phrase(provider, api_key, model, request.query, idx_res.model_dump(), answer),
                    llm_provider_status=llm_status,
                    tool_trace=trace,
                    evidence_cards=cards,
                    map_action=MapActionDirective(
                        action="show_spectral_index",
                        overlay_url=idx_res.overlay_url,
                        overlay_coordinates_wgs84=idx_res.overlay_coordinates_wgs84,
                        legend_title=f"{idx_type} ({idx_res.acquisition_date})",
                    ),
                    spectral_index_result=idx_res,
                    limitations=[idx_res.interpretation_disclaimer] + idx_res.warnings,
                    suggested_followups=[
                        "What percentage of this region is built-up?",
                        "Highlight the predicted water bodies.",
                        "How much of the AOI was excluded because of clouds?",
                    ],
                )

            # ------------------------------------------------------------------
            # Intent: Temporal Comparison / Vegetation -> Built-up Change
            # ------------------------------------------------------------------
            if intent in ("temporal_compare", "veg_to_builtup_change"):
                if request.aoi is None:
                    return self._clarify(
                        request.query,
                        intent,
                        "Please draw an Area of Interest (AOI) on the map before running a two-date temporal comparison.",
                        llm_status,
                    )
                before_id, after_id, collection = self._resolve_two_scenes_for_compare(
                    request, trace
                )
                t1 = time.perf_counter()
                cmp_res = self.registry.compare_temporal_landcover(
                    before_scene_id=before_id,
                    after_scene_id=after_id,
                    collection=collection,
                    aoi=request.aoi,
                )
                trace.append(
                    ToolTraceStep(
                        step=len(trace) + 1,
                        tool_name="compare_temporal_landcover",
                        status="reused" if cmp_res.reused_from_cache else "completed",
                        duration_ms=round((time.perf_counter() - t1) * 1000.0, 1),
                        summary=(
                            f"Compared {cmp_res.before_date} vs {cmp_res.after_date} on common {cmp_res.common_crs} "
                            f"grid ({cmp_res.intersection_valid_area_km2:.3f} km² valid intersection; "
                            f"{cmp_res.changed_percentage:.1f}% predicted class difference)."
                        ),
                        inputs={"before_scene_id": before_id, "after_scene_id": after_id},
                    )
                )

                cards.append(
                    EvidenceCard(
                        title="Predicted Total Class Difference",
                        kind="temporal_change",
                        primary_value=f"{cmp_res.changed_area_km2:.4f} km² ({cmp_res.changed_percentage:.1f}%)",
                        subtitle=f"{cmp_res.before_date} → {cmp_res.after_date} ({cmp_res.days_apart} days) · {cmp_res.intersection_valid_area_km2:.3f} km² common valid",
                        provenance=f"{cmp_res.before_scene_id} vs {cmp_res.after_scene_id}",
                    )
                )
                cards.append(
                    EvidenceCard(
                        title="Predicted Vegetation → Built-up",
                        kind="temporal_change",
                        primary_value=f"{cmp_res.vegetation_to_builtup_area_km2:.4f} km² ({cmp_res.vegetation_to_builtup_pct:.2f}%)",
                        subtitle="Forest/Shrub/Grass/Crop → Urban/Built-up (candidate model transition, not confirmed construction)",
                        provenance=f"{cmp_res.common_crs} · valid-mask intersection",
                    )
                )

                top_t = cmp_res.top_transitions[0] if cmp_res.top_transitions else None
                if intent == "veg_to_builtup_change":
                    answer = (
                        f"Between {cmp_res.before_date} ({cmp_res.before_scene_id}) and {cmp_res.after_date} "
                        f"({cmp_res.after_scene_id}) over {cmp_res.intersection_valid_area_km2:.3f} km² of common "
                        f"cloud-free AOI ({cmp_res.common_crs}), the model predicts {cmp_res.vegetation_to_builtup_area_km2:.4f} km² "
                        f"({cmp_res.vegetation_to_builtup_pct:.2f}% of valid intersection) transitioned from vegetation "
                        f"(Forest/Shrubland/Grassland/Croplands) to Urban/Built-up. These candidate pixels are highlighted "
                        f"in coral-red on the map. Important: predicted transitions reflect model classifications and "
                        f"seasonal/illumination differences — they are NOT confirmed construction or deforestation."
                    )
                    map_action = MapActionDirective(
                        action="show_veg_to_builtup",
                        overlay_url=cmp_res.veg_to_urban_overlay_url,
                        overlay_coordinates_wgs84=cmp_res.overlay_coordinates_wgs84,
                        legend_title=f"Predicted Veg → Built-up ({cmp_res.before_date} → {cmp_res.after_date})",
                    )
                else:
                    top_str = (
                        f" The largest predicted transition was {top_t.from_class} → {top_t.to_class} "
                        f"({top_t.area_km2:.4f} km², {top_t.percentage_of_valid:.2f}%)."
                        if top_t
                        else ""
                    )
                    answer = (
                        f"Comparing predicted land cover between {cmp_res.before_date} ({cmp_res.before_scene_id}) "
                        f"and {cmp_res.after_date} ({cmp_res.after_scene_id}, {cmp_res.days_apart} days apart) "
                        f"on a common 10 m {cmp_res.common_crs} grid ({cmp_res.intersection_valid_area_km2:.3f} km² "
                        f"cloud-free valid intersection; {cmp_res.excluded_pixels:,} pixels excluded): "
                        f"{cmp_res.changed_area_km2:.4f} km² ({cmp_res.changed_percentage:.1f}%) showed a predicted "
                        f"class difference, including {cmp_res.vegetation_to_builtup_area_km2:.4f} km² "
                        f"({cmp_res.vegetation_to_builtup_pct:.2f}%) from vegetation to Urban/Built-up.{top_str} "
                        f"Note: predicted changes include seasonal phenology and model uncertainty and are not confirmed real-world conversion."
                    )
                    map_action = MapActionDirective(
                        action="show_temporal_change",
                        overlay_url=cmp_res.change_overlay_url,
                        overlay_coordinates_wgs84=cmp_res.overlay_coordinates_wgs84,
                        legend_title=f"Predicted Change ({cmp_res.before_date} → {cmp_res.after_date})",
                    )

                return NLQueryResponse(
                    query=request.query,
                    intent=intent,
                    status="answered",
                    answer=self._maybe_llm_phrase(provider, api_key, model, request.query, cmp_res.model_dump(), answer),
                    llm_provider_status=llm_status,
                    tool_trace=trace,
                    evidence_cards=cards,
                    map_action=map_action,
                    temporal_comparison_result=cmp_res,
                    limitations=[cmp_res.scientific_disclaimer] + cmp_res.warnings,
                    suggested_followups=[
                        "Which areas changed from vegetation to built-up?",
                        "What are the limitations of this analysis?",
                    ],
                )

            # ------------------------------------------------------------------
            # Intent: Class Area / Highlight Class / Land-Cover Summary
            # ------------------------------------------------------------------
            if intent in ("class_area", "highlight_class", "landcover_summary"):
                analysis = self._ensure_segmentation(request, trace)

                if intent in ("class_area", "highlight_class"):
                    cid = int(params["class_id"])
                    t2 = time.perf_counter()
                    cls_stat = self.registry.get_class_area_statistics(
                        analysis_id=analysis.analysis_id, class_id=cid
                    )
                    trace.append(
                        ToolTraceStep(
                            step=len(trace) + 1,
                            tool_name="get_class_area_statistics",
                            status="completed",
                            duration_ms=round((time.perf_counter() - t2) * 1000.0, 1),
                            summary=f"Extracted {cls_stat['class_name']}: {cls_stat['area_km2']:.4f} km² ({cls_stat['percentage_valid']:.2f}%) and generated highlight overlay.",
                            inputs={"analysis_id": analysis.analysis_id, "class_id": cid},
                        )
                    )
                    cards.append(
                        EvidenceCard(
                            title=f"Predicted {cls_stat['class_name']}",
                            kind="metric",
                            primary_value=f"{cls_stat['percentage_valid']:.2f}% ({cls_stat['area_km2']:.4f} km²)",
                            subtitle=f"{cls_stat['area_hectares']:.2f} ha · {cls_stat['pixels']:,} pixels @ 10 m ({analysis.crs})",
                            provenance=f"{analysis.scene_id} ({analysis.acquisition_date}) · {analysis.model_run_name}",
                        )
                    )
                    if intent == "highlight_class":
                        answer = (
                            f"Highlighted predicted {cls_stat['class_name']} on the map for scene "
                            f"{analysis.scene_id} ({analysis.acquisition_date}): the locked MS13 U-Net predicts "
                            f"{cls_stat['area_km2']:.4f} km² ({cls_stat['area_hectares']:.2f} ha, "
                            f"{cls_stat['percentage_valid']:.2f}% of the {analysis.valid_area_km2:.3f} km² valid "
                            f"cloud-free AOI in {analysis.crs}). Note: this is a model prediction (not ground truth)."
                        )
                    else:
                        answer = (
                            f"Based on locked MS13 U-Net inference over Sentinel-2 L1C scene {analysis.scene_id} "
                            f"({analysis.acquisition_date}), predicted {cls_stat['class_name']} covers "
                            f"{cls_stat['percentage_valid']:.2f}% of the valid cloud-free AOI "
                            f"({cls_stat['area_km2']:.4f} km² / {cls_stat['area_hectares']:.2f} ha out of "
                            f"{analysis.valid_area_km2:.3f} km² in {analysis.crs}). "
                            f"This figure is a model prediction (validation mIoU 58.01%), not verified ground truth."
                        )
                    return NLQueryResponse(
                        query=request.query,
                        intent=intent,
                        status="answered",
                        answer=self._maybe_llm_phrase(provider, api_key, model, request.query, cls_stat, answer),
                        llm_provider_status=llm_status,
                        tool_trace=trace,
                        evidence_cards=cards,
                        map_action=MapActionDirective(
                            action="highlight_class",
                            highlight_class_id=cid,
                            highlight_class_name=cls_stat["class_name"],
                            overlay_url=cls_stat["highlight_overlay_url"],
                            overlay_coordinates_wgs84=cls_stat["overlay_coordinates_wgs84"],
                            legend_title=f"Highlighted: Predicted {cls_stat['class_name']}",
                        ),
                        analysis_result=analysis.model_dump(),
                        limitations=analysis.quality_warnings[:3],
                        suggested_followups=[
                            "Highlight the predicted water bodies.",
                            "Calculate the vegetation index for this region.",
                            "Compare land cover between two available observation dates.",
                        ],
                    )

                # Full land-cover summary
                sorted_cls = sorted(
                    analysis.class_statistics, key=lambda c: c.pixels, reverse=True
                )
                top3 = ", ".join(
                    f"{c.class_name} {c.percentage_valid:.1f}% ({c.area_km2:.3f} km²)"
                    for c in sorted_cls[:3]
                )
                cards.append(
                    EvidenceCard(
                        title="Dominant Predicted Cover",
                        kind="metric",
                        primary_value=f"{sorted_cls[0].class_name} ({sorted_cls[0].percentage_valid:.1f}%)",
                        subtitle=f"Valid AOI: {analysis.valid_area_km2:.3f} km² · {analysis.crs}",
                        provenance=f"{analysis.scene_id} ({analysis.acquisition_date})",
                    )
                )
                answer = (
                    f"Predicted land-cover composition for {analysis.scene_id} ({analysis.acquisition_date}) "
                    f"across {analysis.valid_area_km2:.3f} km² of valid AOI ({analysis.crs}): top classes are "
                    f"{top3}. These are locked MS13 U-Net predictions (58.01% val mIoU), not verified ground truth."
                )
                return NLQueryResponse(
                    query=request.query,
                    intent=intent,
                    status="answered",
                    answer=self._maybe_llm_phrase(provider, api_key, model, request.query, analysis.model_dump(), answer),
                    llm_provider_status=llm_status,
                    tool_trace=trace,
                    evidence_cards=cards,
                    map_action=MapActionDirective(
                        action="show_segmentation",
                        overlay_url=analysis.overlay_url,
                        overlay_coordinates_wgs84=analysis.overlay_coordinates_wgs84,
                        legend_title=f"Predicted Land Cover ({analysis.acquisition_date})",
                    ),
                    analysis_result=analysis.model_dump(),
                    limitations=analysis.quality_warnings[:3],
                )

            # ------------------------------------------------------------------
            # Intent: Discover Scenes
            # ------------------------------------------------------------------
            if intent == "discover_scenes":
                if request.aoi is None:
                    return self._clarify(
                        request.query,
                        intent,
                        "Please draw an Area of Interest (AOI) on the map so I can search live Sentinel-2 observations.",
                        llm_status,
                    )
                col = request.selected_collection or "sentinel-2-l1c"
                t0 = time.perf_counter()
                sr = self.registry.discover_scenes(
                    aoi=request.aoi,
                    start_date=request.start_date,
                    end_date=request.end_date,
                    max_cloud_cover=request.max_cloud_cover,
                    collection=col,
                    limit=15,
                )
                trace.append(
                    ToolTraceStep(
                        step=1,
                        tool_name="discover_scenes",
                        status="completed",
                        duration_ms=round((time.perf_counter() - t0) * 1000.0, 1),
                        summary=f"Found {sr.returned_count} live {col} scenes.",
                        inputs={"collection": col, "max_cloud_cover": request.max_cloud_cover},
                    )
                )
                if not sr.scenes:
                    return NLQueryResponse(
                        query=request.query,
                        intent=intent,
                        status="rejected",
                        answer=f"No {col} observations matched your AOI, date range, and ≤{request.max_cloud_cover}% cloud threshold.",
                        llm_provider_status=llm_status,
                        tool_trace=trace,
                    )
                best = sr.scenes[0]
                cards.append(
                    EvidenceCard(
                        title="Clearest Matching Scene",
                        kind="scene",
                        primary_value=best.scene_id,
                        subtitle=f"{best.acquisition_date} · {best.cloud_cover}% cloud · {len(best.available_spectral_bands)}/13 bands",
                        provenance=sr.provider,
                    )
                )
                return NLQueryResponse(
                    query=request.query,
                    intent=intent,
                    status="answered",
                    answer=(
                        f"Found {sr.returned_count} live {col} observations via {sr.provider}. "
                        f"The clearest scene is {best.scene_id} acquired on {best.acquisition_date} "
                        f"({best.cloud_cover}% cloud cover)."
                    ),
                    llm_provider_status=llm_status,
                    tool_trace=trace,
                    evidence_cards=cards,
                )

        except ValueError as exc:
            if str(exc) == "NEEDS_AOI":
                return self._clarify(
                    request.query,
                    intent,
                    "Please draw an Area of Interest (AOI) polygon on the map first so I can run deterministic geospatial analysis.",
                    llm_status,
                )
            return NLQueryResponse(
                query=request.query,
                intent=intent,
                status="rejected",
                answer=str(exc),
                llm_provider_status=llm_status,
                tool_trace=trace,
            )
        except (AOIValidationError, PreprocessingCompatibilityError) as exc:
            trace.append(
                ToolTraceStep(
                    step=len(trace) + 1,
                    tool_name="compatibility_gate",
                    status="rejected",
                    duration_ms=0.5,
                    summary=str(exc),
                )
            )
            return NLQueryResponse(
                query=request.query,
                intent=intent,
                status="rejected",
                answer=str(exc),
                llm_provider_status=llm_status,
                tool_trace=trace,
                limitations=[
                    "Incompatible inputs are explicitly rejected rather than fabricating missing spectral bands."
                ],
            )
        except (LookupError, STACNotFoundError) as exc:
            return NLQueryResponse(
                query=request.query,
                intent=intent,
                status="rejected",
                answer=str(exc),
                llm_provider_status=llm_status,
                tool_trace=trace,
            )
        except (LiveAcquisitionError, STACServiceError) as exc:
            return NLQueryResponse(
                query=request.query,
                intent=intent,
                status="error",
                answer=f"Satellite data acquisition failed: {exc}",
                llm_provider_status=llm_status,
                tool_trace=trace,
            )

        return NLQueryResponse(
            query=request.query,
            intent=intent,
            status="rejected",
            answer="Unable to resolve analytical request.",
            llm_provider_status=llm_status,
            tool_trace=trace,
        )

    def _clarify(
        self, query: str, intent: str, prompt: str, llm_status: str
    ) -> NLQueryResponse:
        return NLQueryResponse(
            query=query,
            intent=intent,
            status="needs_clarification",
            answer=prompt,
            clarification_prompt=prompt,
            llm_provider_status=llm_status,
            grounded_in_evidence=True,
        )

    def _maybe_llm_phrase(
        self,
        provider: str | None,
        api_key: str | None,
        model: str | None,
        query: str,
        evidence: dict[str, Any],
        deterministic_fallback: str,
    ) -> str:
        if provider and api_key and model:
            phrased = _synthesize_with_llm(
                provider=provider,
                api_key=api_key,
                model=model,
                query=query,
                evidence_payload=evidence,
                base_url=self.settings.llm_base_url,
                timeout=self.settings.llm_timeout_seconds,
            )
            if phrased:
                return phrased
        return deterministic_fallback
