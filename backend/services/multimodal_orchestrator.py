"""Phase IV Conversational, Multimodal & LLM/VLM-Assisted Geospatial Intelligence Orchestrator.

Extends the verified Phase III NLQOrchestrator with:
1. Genuine environment-configurable LLM structured tool calling (OpenAI/Gemini/Anthropic)
   with schema validation and numeric-grounding checks, plus transparent deterministic fallback.
2. Genuine VLM Visual Question Answering (attaching real PNG imagery/overlays when configured;
   explicitly reporting VQA blocked when no VLM credentials exist — never faking VQA).
3. Multi-turn conversational memory (persisted in SQLAlchemy) & follow-up reference resolution.
4. Compound analytical queries executing multiple deterministic geospatial tools in one turn.
5. Sentinel-1 SAR discovery, calibrated backscatter analysis, Optical-SAR evidence-level fusion,
   and corroborated candidate change highlighting with explicit evidence provenance tags.
"""

from __future__ import annotations

import logging
from pathlib import Path
import re
import time
from typing import Any
import uuid

from backend.core.config import Settings, get_settings
from backend.schemas.intelligence import (
    ConversationTurn,
    EvidenceCard,
    MapActionDirective,
    NLQueryRequest,
    NLQueryResponse,
    ToolTraceStep,
)
from backend.services.llm_provider import (
    GeospatialLLMClient,
    resolve_llm_config,
    resolve_vlm_config,
)
from backend.services.nlq_orchestrator import NLQOrchestrator
from backend.services.repository import (
    append_conversation_turn,
    get_analysis_record,
    get_conversation_turns,
    get_multimodal_fusion,
    get_sar_analysis,
    get_temporal_comparison_record,
)
from backend.services.tool_registry import (
    GeospatialToolRegistry,
    resolve_class_id_from_text,
)
from ml.datasets.dfc2020_spec import CLASS_NAMES

logger = logging.getLogger("satquery.multimodal.orchestrator")


def _is_vqa_request(query: str) -> bool:
    q = query.lower()
    patterns = (
        r"\bvisual(?:ly)?\b",
        r"\bwhat do you see\b",
        r"\bdescribe the (?:image|imagery|overlay|map|sar|pattern|scene)\b",
        r"\blook at the (?:image|overlay|sar|map)\b",
        r"\binspect the (?:image|overlay|sar)\b",
        r"\bvqa\b",
        r"\bspatial pattern",
    )
    return any(re.search(p, q) for p in patterns)


def _is_sar_query(query: str) -> bool:
    q = query.lower()
    return any(
        k in q
        for k in (
            "sar",
            "radar",
            "sentinel-1",
            "sentinel 1",
            "backscatter",
            "vv/vh",
            "vv vh",
            "polarization",
            "polarisation",
            "gamma0",
            "double-bounce",
            "double bounce",
        )
    )


def _is_fusion_query(query: str) -> bool:
    q = query.lower()
    has_sar = _is_sar_query(q)
    has_optical_or_both = any(
        k in q
        for k in (
            "both sensor",
            "optical and sar",
            "optical-sar",
            "optical vs sar",
            "sar and optical",
            "cross-sensor",
            "cross sensor",
            "multimodal",
            "fusion",
            "compare with sar",
            "compare that with sar",
            "sentinel-2 and sentinel-1",
            "sentinel 2 and sentinel 1",
        )
    )
    return has_optical_or_both or (has_sar and any(w in q for w in ("optical", "ndvi", "ndwi", "compare", "combine", "fuse")))


def _detect_compound_subtasks(query: str) -> list[str]:
    """Identify when a user asks a compound analytical question combining multiple tools."""
    q = query.lower()
    tasks: list[str] = []
    if _is_fusion_query(q):
        tasks.append("optical_sar_fusion")
    elif _is_sar_query(q):
        tasks.append("sar_analysis")

    if any(k in q for k in ("corroborat", "high-confidence change", "high confidence change", "low-confidence transition", "filter out low")):
        tasks.append("corroborated_change")
    elif any(k in q for k in ("compare", "change", "transition", "between two")) and not _is_fusion_query(q):
        tasks.append("temporal_compare")

    if "ndvi" in q or "vegetation index" in q:
        tasks.append("ndvi")
    if "ndwi" in q or "water index" in q:
        tasks.append("ndwi")
    if "ndbi" in q or "built-up index" in q:
        tasks.append("ndbi")

    if any(k in q for k in ("cloud", "excluded", "quality")):
        tasks.append("quality")

    cid = resolve_class_id_from_text(q)
    if cid is not None and not _is_fusion_query(q) and any(
        k in q for k in ("percent", "%", "area", "how much", "built-up", "urban", "water", "forest", "cropland", "highlight")
    ):
        tasks.append(f"class:{cid}")

    # De-duplicate while preserving order
    seen: set[str] = set()
    uniq: list[str] = []
    for t in tasks:
        if t not in seen:
            seen.add(t)
            uniq.append(t)
    return uniq


class MultimodalOrchestrator:
    """Conversational, multimodal, LLM/VLM-capable geospatial intelligence orchestrator."""

    def __init__(
        self,
        registry: GeospatialToolRegistry | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.registry = registry or GeospatialToolRegistry()
        self.base_nlq = NLQOrchestrator(registry=self.registry, settings=self.settings)
        self.llm_client = GeospatialLLMClient(settings=self.settings)

    @property
    def output_root(self) -> Path:
        out = self.settings.output_dir
        return out if out.is_absolute() else (self.settings.repo_root / out)

    def _resolve_conversational_context(
        self, request: NLQueryRequest
    ) -> tuple[str, list[ConversationTurn], NLQueryRequest]:
        """Load persisted conversation turns and resolve implicit follow-up references."""
        conv_id = request.conversation_id or f"conv_{uuid.uuid4().hex[:10]}"
        persisted = get_conversation_turns(conv_id, limit=10) if request.conversation_id else []
        history = persisted or list(request.conversation_history)

        # Inherit scene/analysis/comparison/fusion references from recent turns when omitted
        updates: dict[str, Any] = {"conversation_id": conv_id}
        for turn in reversed(history):
            if not request.selected_scene_id and turn.scene_id:
                updates.setdefault("selected_scene_id", turn.scene_id)
            if not request.selected_sar_scene_id and turn.sar_scene_id:
                updates.setdefault("selected_sar_scene_id", turn.sar_scene_id)
            if not request.active_analysis_id and turn.analysis_id:
                updates.setdefault("active_analysis_id", turn.analysis_id)
            if not request.active_comparison_id and turn.comparison_id:
                updates.setdefault("active_comparison_id", turn.comparison_id)
            if not request.active_fusion_id and turn.fusion_id:
                updates.setdefault("active_fusion_id", turn.fusion_id)

        # Rewrite terse follow-ups ("what about water?", "and NDVI?", "now compare with SAR")
        q_low = request.query.strip().lower()
        if history and len(q_low.split()) <= 8:
            last_user = next((t for t in reversed(history) if t.role == "user"), None)
            if re.match(r"^(?:what about|how about|and what about|and|now show|also check)\b", q_low):
                cid = resolve_class_id_from_text(q_low)
                if cid is not None and not _is_sar_query(q_low):
                    updates["query"] = (
                        f"What percentage of this region is {CLASS_NAMES[cid]} and highlight predicted {CLASS_NAMES[cid]}?"
                    )
                elif "ndvi" in q_low:
                    updates["query"] = "Calculate the NDVI vegetation index for this region."
                elif "ndwi" in q_low:
                    updates["query"] = "Calculate the NDWI water index for this region."
                elif "ndbi" in q_low:
                    updates["query"] = "Calculate the NDBI built-up index for this region."
                elif "cloud" in q_low:
                    updates["query"] = "How much of the AOI was excluded because of clouds?"
                elif "sar" in q_low or "radar" in q_low:
                    updates["query"] = "Compare this region using both Sentinel-2 optical and Sentinel-1 SAR."
                elif "limitation" in q_low:
                    updates["query"] = "What are the limitations of this analysis?"
                elif last_user and "compare" in last_user.content.lower() and "corroborat" in q_low:
                    updates["query"] = "Show only corroborated candidate changes from the temporal comparison."

        enriched = request.model_copy(update=updates)
        return conv_id, history, enriched

    def _resolve_sar_scene_id(
        self,
        request: NLQueryRequest,
        trace: list[ToolTraceStep],
    ) -> str | None:
        """Return selected SAR scene or discover the nearest live Sentinel-1 RTC scene for the AOI."""
        if request.selected_sar_scene_id:
            return request.selected_sar_scene_id
        if request.available_sar_scene_ids:
            return request.available_sar_scene_ids[0]
        if request.aoi is None:
            return None

        t0 = time.perf_counter()
        s_res = self.registry.discover_sar_scenes(
            aoi=request.aoi,
            start_date=request.start_date,
            end_date=request.end_date,
            limit=8,
        )
        compat = [s for s in s_res.scenes if s.compatible_for_rtc_analysis]
        chosen = compat[0].scene_id if compat else None
        trace.append(
            ToolTraceStep(
                step=len(trace) + 1,
                tool_name="discover_sar_scenes",
                status="completed" if chosen else "failed",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 1),
                summary=(
                    f"Found {s_res.matched_count} live Sentinel-1 RTC scenes; selected {chosen} "
                    f"({compat[0].acquisition_date}, {compat[0].orbit_direction})."
                    if chosen
                    else "No compatible Sentinel-1 RTC scenes found for this AOI and date window."
                ),
                inputs={"collection": "sentinel-1-rtc", "start_date": request.start_date, "end_date": request.end_date},
            )
        )
        return chosen

    def _resolve_optical_scene_id(
        self,
        request: NLQueryRequest,
        trace: list[ToolTraceStep],
    ) -> str | None:
        if request.selected_scene_id and (request.selected_collection or "sentinel-2-l1c") == "sentinel-2-l1c":
            return request.selected_scene_id
        if request.active_analysis_id:
            rec = get_analysis_record(request.active_analysis_id)
            if rec:
                return rec.scene_id
        if request.available_scene_ids:
            for sid in request.available_scene_ids:
                if "L1C" in sid.upper():
                    return sid
        if request.aoi is None:
            return None
        t0 = time.perf_counter()
        res = self.registry.discover_scenes(
            aoi=request.aoi,
            start_date=request.start_date,
            end_date=request.end_date,
            max_cloud_cover=request.max_cloud_cover,
            collection="sentinel-2-l1c",
            limit=10,
        )
        compat = [s for s in res.scenes if s.compatibility.ready_for_real_inference]
        chosen = compat[0].scene_id if compat else None
        trace.append(
            ToolTraceStep(
                step=len(trace) + 1,
                tool_name="discover_scenes",
                status="completed" if chosen else "failed",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 1),
                summary=(
                    f"Found {res.matched_count} Sentinel-2 L1C scenes; selected {chosen} ({compat[0].acquisition_date})."
                    if chosen
                    else "No compatible 13-band Sentinel-2 L1C scenes found."
                ),
                inputs={"collection": "sentinel-2-l1c"},
            )
        )
        return chosen

    def _collect_vqa_artifacts(self, request: NLQueryRequest) -> list[tuple[str, Path]]:
        images: list[tuple[str, Path]] = []
        if request.active_analysis_id:
            p = self.output_root / request.active_analysis_id / "overlay.png"
            if p.is_file():
                images.append((f"Optical segmentation overlay ({request.active_analysis_id})", p))
        if request.active_sar_analysis_id:
            p = self.output_root / request.active_sar_analysis_id / "overlay.png"
            if p.is_file():
                images.append((f"Sentinel-1 SAR dual-pol overlay ({request.active_sar_analysis_id})", p))
        if request.active_fusion_id:
            for name, lbl in (
                ("optical_overlay.png", "Optical-SAR aligned optical overlay"),
                ("sar_overlay.png", "Optical-SAR aligned SAR overlay"),
                ("agreement_overlay.png", "Cross-sensor agreement overlay"),
            ):
                p = self.output_root / request.active_fusion_id / name
                if p.is_file():
                    images.append((lbl, p))
        if request.active_comparison_id:
            for name, lbl in (
                ("corroborated_overlay.png", "Corroborated candidate change overlay"),
                ("change_overlay.png", "Temporal change overlay"),
            ):
                p = self.output_root / request.active_comparison_id / name
                if p.is_file():
                    images.append((lbl, p))
        return images[:3]

    def _save_turn(self, conv_id: str, user_query: str, resp: NLQueryResponse, req: NLQueryRequest) -> None:
        try:
            append_conversation_turn(conv_id, "user", user_query)
            meta = {
                "intent": resp.intent,
                "scene_id": (resp.analysis_result or {}).get("scene_id") or req.selected_scene_id,
                "sar_scene_id": (resp.sar_analysis_result or {}).get("scene_id")
                or (resp.multimodal_fusion_result or {}).get("sar_scene_id")
                or req.selected_sar_scene_id,
                "analysis_id": (resp.analysis_result or {}).get("analysis_id") or req.active_analysis_id,
                "comparison_id": (
                    resp.temporal_comparison_result.comparison_id
                    if resp.temporal_comparison_result
                    else req.active_comparison_id
                ),
                "fusion_id": (resp.multimodal_fusion_result or {}).get("fusion_id") or req.active_fusion_id,
            }
            append_conversation_turn(conv_id, "assistant", resp.answer, metadata=meta)
        except Exception as exc:
            logger.debug("Conversation turn persistence skipped: %s", exc)

    def answer_query(self, request: NLQueryRequest) -> NLQueryResponse:
        llm_cfg = resolve_llm_config(self.settings)
        vlm_cfg = resolve_vlm_config(self.settings)
        conv_id, history, req = self._resolve_conversational_context(request)

        # 1. Explicit strict gates when caller demands live LLM or live VLM credentials
        if req.require_llm and not llm_cfg.available:
            return NLQueryResponse(
                query=request.query,
                conversation_id=conv_id,
                intent="llm_required",
                status="llm_unavailable",
                answer=(
                    "External LLM tool-calling execution was explicitly requested (require_llm=true), "
                    "but no LLM credentials are configured. Set SATQUERY_LLM_PROVIDER + "
                    "SATQUERY_LLM_API_KEY (or OPENAI_API_KEY / GEMINI_API_KEY / ANTHROPIC_API_KEY) "
                    "to enable live LLM orchestration, or omit require_llm to use deterministic tool-grounded mode."
                ),
                llm_provider_status="unavailable",
                orchestration_mode="deterministic_fallback",
                vqa_status=vlm_cfg.status_label,
                grounded_in_evidence=True,
                limitations=["LLM provider credentials are not configured in this environment."],
            )

        if req.require_vlm or _is_vqa_request(req.query):
            if not vlm_cfg.available:
                resp = NLQueryResponse(
                    query=request.query,
                    conversation_id=conv_id,
                    intent="visual_question_answering",
                    status="vlm_unavailable",
                    answer=(
                        "Visual Question Answering (VQA) is currently blocked because no vision-language "
                        "model (VLM) credentials are configured in this environment. SatQuery AI does NOT "
                        "substitute text-only JSON summaries as visual inspection. Configure "
                        "SATQUERY_VLM_PROVIDER + SATQUERY_VLM_API_KEY (or OPENAI_API_KEY / GEMINI_API_KEY / "
                        "ANTHROPIC_API_KEY) to enable genuine image-grounded VQA over rendered optical, "
                        "SAR, segmentation, and change overlays."
                    ),
                    llm_provider_status=llm_cfg.status_label,
                    orchestration_mode="deterministic_fallback",
                    vqa_status=vlm_cfg.status_label,
                    grounded_in_evidence=True,
                    evidence_sources=["satellite_metadata"],
                    limitations=[
                        "Genuine VQA requires a multimodal Vision-Language Model capable of inspecting PNG imagery/overlays.",
                        "Quantitative geographical measurements still originate strictly from deterministic geospatial tools.",
                    ],
                )
                self._save_turn(conv_id, request.query, resp, req)
                return resp

            # Genuine VLM execution when configured
            images = self._collect_vqa_artifacts(req)
            det_summary: dict[str, Any] = {
                "selected_scene_id": req.selected_scene_id,
                "selected_sar_scene_id": req.selected_sar_scene_id,
                "active_analysis_id": req.active_analysis_id,
            }
            if req.active_analysis_id:
                rec = get_analysis_record(req.active_analysis_id)
                if rec:
                    det_summary["optical_classes"] = [
                        {"class": c.class_name, "pct": c.percentage_valid, "km2": c.area_km2}
                        for c in rec.class_statistics
                    ]
            t0 = time.perf_counter()
            vqa = self.llm_client.run_visual_question_answering(
                user_query=req.query,
                image_paths=images,
                deterministic_summary=det_summary,
            )
            trace = [
                ToolTraceStep(
                    step=1,
                    tool_name="vlm_visual_inspection",
                    status="completed" if vqa.available else "failed",
                    duration_ms=round((time.perf_counter() - t0) * 1000.0, 1),
                    summary=vqa.status_message,
                    inputs={"images": vqa.images_inspected, "provider": vqa.provider_used},
                )
            ]
            if not vqa.available or not vqa.answer:
                resp = NLQueryResponse(
                    query=request.query,
                    conversation_id=conv_id,
                    intent="visual_question_answering",
                    status="vlm_unavailable",
                    answer=f"Visual Question Answering could not complete: {vqa.status_message}",
                    llm_provider_status=llm_cfg.status_label,
                    orchestration_mode="deterministic_fallback",
                    vqa_status=vqa.status_message,
                    tool_trace=trace,
                    grounded_in_evidence=True,
                )
                self._save_turn(conv_id, request.query, resp, req)
                return resp

            resp = NLQueryResponse(
                query=request.query,
                conversation_id=conv_id,
                intent="visual_question_answering",
                status="answered",
                answer=vqa.answer,
                llm_provider_status=llm_cfg.status_label,
                orchestration_mode="vlm_visual_grounded",
                vqa_status=vqa.status_message,
                grounded_in_evidence=True,
                evidence_sources=["visual_model_interpretation", "segmentation_prediction"],
                tool_trace=trace,
                evidence_cards=[
                    EvidenceCard(
                        title="Visual Model Interpretation (Qualitative)",
                        kind="vqa",
                        primary_value=f"{len(vqa.images_inspected)} layer(s) inspected",
                        subtitle=", ".join(vqa.images_inspected),
                        provenance=f"VLM {vqa.provider_used} — qualitative visual observation only",
                        source_type="visual_model_interpretation",
                    )
                ],
                limitations=[
                    "Visual observations originate from a Vision-Language Model inspecting rendered PNG overlays and are strictly qualitative; quantitative area metrics come from deterministic tools."
                ],
            )
            self._save_turn(conv_id, request.query, resp, req)
            return resp

        # 2. Genuine LLM structured tool calling when credentials ARE configured
        if llm_cfg.available:
            try:
                plan = self.llm_client.plan_tool_calls(
                    user_query=req.query,
                    workspace_context={
                        "has_aoi": req.aoi is not None,
                        "observation_mode": req.observation_mode,
                        "selected_scene_id": req.selected_scene_id,
                        "selected_sar_scene_id": req.selected_sar_scene_id,
                        "active_analysis_id": req.active_analysis_id,
                        "active_sar_analysis_id": req.active_sar_analysis_id,
                        "active_comparison_id": req.active_comparison_id,
                        "active_fusion_id": req.active_fusion_id,
                    },
                    conversation_history=[{"role": t.role, "content": t.content} for t in history[-6:]],
                    tool_schemas=self.registry.get_llm_tool_schemas(),
                )
                if plan.needs_clarification and plan.clarification_prompt:
                    resp = NLQueryResponse(
                        query=request.query,
                        conversation_id=conv_id,
                        intent="llm_clarification",
                        status="needs_clarification",
                        answer=plan.clarification_prompt,
                        clarification_prompt=plan.clarification_prompt,
                        llm_provider_status=llm_cfg.status_label,
                        orchestration_mode="llm_tool_calling",
                        vqa_status=vlm_cfg.status_label,
                        grounded_in_evidence=True,
                    )
                    self._save_turn(conv_id, request.query, resp, req)
                    return resp
                if plan.tool_calls:
                    resp = self._execute_planned_tools(
                        request=req,
                        original_query=request.query,
                        conv_id=conv_id,
                        planned_calls=[(c.tool_name, c.arguments) for c in plan.tool_calls],
                        orchestration_mode="llm_tool_calling",
                        llm_status=llm_cfg.status_label,
                        vlm_status=vlm_cfg.status_label,
                    )
                    self._save_turn(conv_id, request.query, resp, req)
                    return resp
            except Exception as exc:
                logger.warning("LLM planning failed (%s); falling back to deterministic geospatial routing.", exc)

        # 3. Deterministic Multimodal / Compound / Corroborated Change Orchestration
        subtasks = _detect_compound_subtasks(req.query)

        # Optical-SAR Fusion or Sentinel-1 SAR queries
        if "optical_sar_fusion" in subtasks or "sar_analysis" in subtasks or "corroborated_change" in subtasks or len(subtasks) >= 2:
            planned: list[tuple[str, dict[str, Any]]] = []
            for st in subtasks:
                if st == "optical_sar_fusion":
                    focus = "water" if "water" in req.query.lower() else (
                        "vegetation" if "veg" in req.query.lower() else (
                            "built_up" if any(w in req.query.lower() for w in ("built", "urban")) else "all"
                        )
                    )
                    planned.append(("run_optical_sar_fusion", {"focus_domain": focus}))
                elif st == "sar_analysis":
                    if any(w in req.query.lower() for w in ("find", "search", "discover", "list", "available")):
                        planned.append(("discover_sar_scenes", {}))
                    else:
                        planned.append(("run_sar_backscatter_analysis", {}))
                elif st == "corroborated_change":
                    planned.append(("compare_temporal_landcover", {"focus": "corroborated"}))
                elif st == "temporal_compare":
                    focus = "veg_to_builtup" if ("veg" in req.query.lower() and any(w in req.query.lower() for w in ("built", "urban"))) else "general"
                    planned.append(("compare_temporal_landcover", {"focus": focus}))
                elif st in ("ndvi", "ndwi", "ndbi"):
                    planned.append(("compute_spectral_index", {"index_type": st.upper()}))
                elif st == "quality":
                    planned.append(("assess_scene_quality", {}))
                elif st.startswith("class:"):
                    planned.append(("get_class_area_statistics", {"class_id": int(st.split(":")[1])}))

            if planned:
                resp = self._execute_planned_tools(
                    request=req,
                    original_query=request.query,
                    conv_id=conv_id,
                    planned_calls=planned,
                    orchestration_mode="deterministic_fallback",
                    llm_status=llm_cfg.status_label,
                    vlm_status=vlm_cfg.status_label,
                )
                self._save_turn(conv_id, request.query, resp, req)
                return resp

        # 4. Delegate single-task optical queries to verified Phase III NLQOrchestrator
        base_resp = self.base_nlq.answer_query(req)
        sources = self._infer_sources_from_cards(base_resp.evidence_cards)
        upgraded = base_resp.model_copy(
            update={
                "query": request.query,
                "conversation_id": conv_id,
                "orchestration_mode": "deterministic_fallback",
                "vqa_status": vlm_cfg.status_label,
                "evidence_sources": sources,
            }
        )
        self._save_turn(conv_id, request.query, upgraded, req)
        return upgraded

    @staticmethod
    def _infer_sources_from_cards(cards: list[EvidenceCard]) -> list[str]:
        srcs: list[str] = []
        mapping = {
            "metric": "segmentation_prediction",
            "scene": "satellite_metadata",
            "spectral_index": "spectral_measurement",
            "temporal_change": "segmentation_prediction",
            "sar": "sar_measurement",
            "multimodal_fusion": "sar_measurement",
            "vqa": "visual_model_interpretation",
            "quality": "satellite_metadata",
            "limitation": "satellite_metadata",
        }
        for c in cards:
            s = mapping.get(c.kind, c.source_type)
            if s not in srcs:
                srcs.append(s)
        return srcs

    def _execute_planned_tools(
        self,
        *,
        request: NLQueryRequest,
        original_query: str,
        conv_id: str,
        planned_calls: list[tuple[str, dict[str, Any]]],
        orchestration_mode: str,
        llm_status: str,
        vlm_status: str,
    ) -> NLQueryResponse:
        """Execute a validated sequence of deterministic geospatial tools and assemble grounded evidence."""
        if request.aoi is None:
            return NLQueryResponse(
                query=original_query,
                conversation_id=conv_id,
                intent="clarification",
                status="needs_clarification",
                answer="Please draw or select an Area of Interest (AOI) polygon on the map before running geospatial tools.",
                clarification_prompt="Draw an AOI polygon on the map and submit your query again.",
                llm_provider_status=llm_status,
                orchestration_mode=orchestration_mode,  # type: ignore[arg-type]
                vqa_status=vlm_status,
                grounded_in_evidence=True,
            )

        trace: list[ToolTraceStep] = []
        cards: list[EvidenceCard] = []
        sources: list[str] = []
        answer_parts: list[str] = []
        limitations: list[str] = []
        raw_outputs: list[dict[str, Any]] = []
        map_action = MapActionDirective()

        analysis_dict: dict[str, Any] | None = None
        spectral_res = None
        temporal_res = None
        sar_dict: dict[str, Any] | None = None
        fusion_dict: dict[str, Any] | None = None

        def _add_source(s: str) -> None:
            if s not in sources:
                sources.append(s)

        active_analysis_id = request.active_analysis_id
        opt_scene_id = request.selected_scene_id

        try:
            for tool_name, args in planned_calls:
                t0 = time.perf_counter()

                if tool_name == "discover_sar_scenes":
                    s_res = self.registry.discover_sar_scenes(
                        aoi=request.aoi,
                        start_date=args.get("start_date") or request.start_date,
                        end_date=args.get("end_date") or request.end_date,
                        orbit_direction=args.get("orbit_direction") or "any",
                    )
                    trace.append(
                        ToolTraceStep(
                            step=len(trace) + 1,
                            tool_name="discover_sar_scenes",
                            status="completed",
                            duration_ms=round((time.perf_counter() - t0) * 1000.0, 1),
                            summary=f"Found {s_res.matched_count} live Sentinel-1 RTC scenes over AOI ({s_res.aoi_area_km2:.2f} km²).",
                            inputs={"collection": s_res.collection},
                        )
                    )
                    _add_source("satellite_metadata")
                    raw_outputs.append({"tool": tool_name, "matched": s_res.matched_count, "top_scenes": [s.scene_id for s in s_res.scenes[:5]]})
                    if s_res.scenes:
                        top = s_res.scenes[0]
                        cards.append(
                            EvidenceCard(
                                title="Sentinel-1 SAR Discovery",
                                kind="sar",
                                primary_value=f"{s_res.matched_count} scenes",
                                subtitle=f"Latest: {top.acquisition_date} ({top.orbit_direction}, {'/'.join(top.polarizations)})",
                                provenance=s_res.provider,
                                source_type="satellite_metadata",
                            )
                        )
                        answer_parts.append(
                            f"Discovered {s_res.matched_count} live Sentinel-1 RTC scenes over this {s_res.aoi_area_km2:.2f} km² AOI. "
                            f"Most recent compatible acquisition: {top.scene_id} ({top.acquisition_date}, {top.orbit_direction} orbit, polarizations {'/'.join(top.polarizations)}, CRS {top.crs})."
                        )
                    else:
                        answer_parts.append("No Sentinel-1 RTC scenes were found for this AOI and date range.")

                elif tool_name == "run_sar_backscatter_analysis":
                    sar_sid = args.get("sar_scene_id") or self._resolve_sar_scene_id(request, trace)
                    if not sar_sid:
                        answer_parts.append("No compatible Sentinel-1 RTC scene was available for this AOI and date window.")
                        continue
                    sar_out = self.registry.run_sar_backscatter_analysis(
                        scene_id=sar_sid,
                        aoi=request.aoi,
                        collection=request.selected_sar_collection or "sentinel-1-rtc",
                        visualization_mode=args.get("visualization_mode") or "dual_pol_rgb",
                    )
                    sar_dict = sar_out.model_dump()
                    trace.append(
                        ToolTraceStep(
                            step=len(trace) + 1,
                            tool_name="run_sar_backscatter_analysis",
                            status="completed",
                            duration_ms=round((time.perf_counter() - t0) * 1000.0, 1),
                            summary=f"Calibrated Sentinel-1 RTC VV/VH backscatter on {sar_out.crs} ({sar_out.valid_area_km2:.2f} km²).",
                            inputs={"scene_id": sar_out.scene_id, "polarizations": sar_out.polarizations_used},
                        )
                    )
                    _add_source("sar_measurement")
                    raw_outputs.append({"tool": tool_name, "sar": sar_dict})
                    vv_m = sar_out.vv_stats.mean_db if sar_out.vv_stats else None
                    vh_m = sar_out.vh_stats.mean_db if sar_out.vh_stats else None
                    rat_m = sar_out.vv_vh_ratio_stats.mean_db if sar_out.vv_vh_ratio_stats else None
                    cards.append(
                        EvidenceCard(
                            title="Sentinel-1 RTC Backscatter",
                            kind="sar",
                            primary_value=f"VV {vv_m:.2f} dB" if vv_m is not None else "SAR Ready",
                            subtitle=(
                                f"VH {vh_m:.2f} dB | VV/VH {rat_m:.2f} dB"
                                if (vh_m is not None and rat_m is not None)
                                else f"Polarizations: {', '.join(sar_out.polarizations_used)}"
                            ),
                            provenance=f"{sar_out.scene_id} ({sar_out.acquisition_date}, {sar_out.orbit_direction})",
                            source_type="sar_measurement",
                        )
                    )
                    answer_parts.append(
                        f"Sentinel-1 RTC SAR analysis ({sar_out.scene_id}, {sar_out.acquisition_date}, {sar_out.orbit_direction} orbit) "
                        f"over {sar_out.valid_area_km2:.2f} km² ({sar_out.crs}): mean VV = {vv_m:.2f} dB, mean VH = {vh_m:.2f} dB, "
                        f"mean VV/VH ratio = {rat_m:.2f} dB. Specular low-backscatter water-like pixels cover "
                        f"{sar_out.low_backscatter_water_like_pct:.2f}% ({sar_out.low_backscatter_water_like_area_km2:.3f} km²) and "
                        f"high-backscatter double-bounce urban-like pixels cover {sar_out.high_backscatter_urban_like_pct:.2f}% "
                        f"({sar_out.high_backscatter_urban_like_area_km2:.3f} km²)."
                    )
                    limitations.append(sar_out.scientific_disclaimer)
                    map_action = MapActionDirective(
                        action="show_sar_overlay",
                        overlay_url=sar_out.overlay_url,
                        overlay_coordinates_wgs84=sar_out.overlay_corners,
                        legend_title=f"Sentinel-1 RTC Dual-Pol RGB ({sar_out.acquisition_date})",
                    )

                elif tool_name == "run_optical_sar_fusion":
                    opt_sid = args.get("optical_scene_id") or self._resolve_optical_scene_id(request, trace)
                    sar_sid = args.get("sar_scene_id") or self._resolve_sar_scene_id(request, trace)
                    if not opt_sid or not sar_sid:
                        answer_parts.append(
                            "Optical-SAR multimodal fusion requires both a compatible 13-band Sentinel-2 L1C scene and a Sentinel-1 RTC scene intersecting the AOI."
                        )
                        continue
                    fus = self.registry.run_optical_sar_fusion(
                        optical_scene_id=opt_sid,
                        sar_scene_id=sar_sid,
                        aoi=request.aoi,
                    )
                    fusion_dict = fus.model_dump()
                    trace.append(
                        ToolTraceStep(
                            step=len(trace) + 1,
                            tool_name="run_optical_sar_fusion",
                            status="completed",
                            duration_ms=round((time.perf_counter() - t0) * 1000.0, 1),
                            summary=(
                                f"Co-registered S2 ({fus.optical_acquisition_date}) & S1 ({fus.sar_acquisition_date}, "
                                f"gap {fus.temporal_gap_days}d) on {fus.crs} ({fus.joint_valid_area_km2:.2f} km²)."
                            ),
                            inputs={"optical_scene_id": opt_sid, "sar_scene_id": sar_sid},
                        )
                    )
                    _add_source("segmentation_prediction")
                    _add_source("spectral_measurement")
                    _add_source("sar_measurement")
                    raw_outputs.append({"tool": tool_name, "fusion": fusion_dict})

                    focus_dom = args.get("focus_domain", "all")
                    by_dom = {d.domain: d for d in fus.domain_comparisons}
                    for dom_key in ("water", "vegetation", "built_up"):
                        d = by_dom[dom_key]
                        if focus_dom in ("all", dom_key):
                            cards.append(
                                EvidenceCard(
                                    title=f"Optical + SAR {dom_key.replace('_', ' ').title()}",
                                    kind="multimodal_fusion",
                                    primary_value=f"IoU {d.agreement_iou:.2f}",
                                    subtitle=f"Joint {d.joint_agreement_area_km2:.3f} km² (Opt {d.optical_pct:.1f}% vs SAR {d.sar_pct:.1f}%)",
                                    provenance=f"Evidence-level fusion ({fus.temporal_gap_days}d gap, {fus.crs})",
                                    source_type="sar_measurement",
                                )
                            )
                    dom_lines = []
                    for dom_key in ("water", "vegetation", "built_up"):
                        if focus_dom in ("all", dom_key):
                            d = by_dom[dom_key]
                            dom_lines.append(
                                f"{dom_key.replace('_', ' ').title()}: optical {d.optical_pct:.2f}% ({d.optical_area_km2:.3f} km²) vs "
                                f"SAR {d.sar_pct:.2f}% ({d.sar_area_km2:.3f} km²), joint agreement {d.joint_agreement_pct:.2f}% "
                                f"({d.joint_agreement_area_km2:.3f} km², IoU={d.agreement_iou:.2f})"
                            )
                    answer_parts.append(
                        f"Evidence-level Optical–SAR comparison on shared {fus.crs} 10 m grid ({fus.joint_valid_area_km2:.2f} km² joint valid area; "
                        f"Sentinel-2 {fus.optical_acquisition_date} vs Sentinel-1 RTC {fus.sar_acquisition_date}, {fus.temporal_gap_days} days apart, "
                        f"temporal compatibility: {fus.temporal_compatibility}): " + "; ".join(dom_lines) + ". "
                        "Note: this is evidence-level fusion of independently computed optical and SAR products, NOT a trained multimodal neural network."
                    )
                    limitations.extend(fus.warnings)
                    map_action = MapActionDirective(
                        action="show_multimodal_agreement",
                        overlay_url=fus.agreement_overlay_url,
                        overlay_coordinates_wgs84=fus.overlay_corners,
                        legend_title=f"Optical+SAR Agreement ({fus.optical_acquisition_date} / {fus.sar_acquisition_date})",
                    )

                elif tool_name in ("run_landcover_segmentation", "get_class_area_statistics"):
                    if not active_analysis_id:
                        opt_sid = args.get("scene_id") or self._resolve_optical_scene_id(request, trace)
                        if not opt_sid:
                            answer_parts.append("No compatible 13-band Sentinel-2 L1C scene was available for land-cover segmentation.")
                            continue
                        seg = self.registry.run_landcover_segmentation(
                            scene_id=opt_sid,
                            collection="sentinel-2-l1c",
                            aoi=request.aoi,
                        )
                        active_analysis_id = seg.analysis_id
                        analysis_dict = seg.model_dump()
                        trace.append(
                            ToolTraceStep(
                                step=len(trace) + 1,
                                tool_name="run_landcover_segmentation",
                                status="reused" if seg.reused_from_cache else "completed",
                                duration_ms=round((time.perf_counter() - t0) * 1000.0, 1),
                                summary=f"MS13 U-Net segmentation over {seg.valid_area_km2:.2f} km² ({seg.scene_id}).",
                                inputs={"scene_id": seg.scene_id},
                            )
                        )
                    if tool_name == "get_class_area_statistics":
                        cid = int(args["class_id"])
                        t1 = time.perf_counter()
                        cstat = self.registry.get_class_area_statistics(
                            analysis_id=active_analysis_id,
                            class_id=cid,
                        )
                        trace.append(
                            ToolTraceStep(
                                step=len(trace) + 1,
                                tool_name="get_class_area_statistics",
                                status="completed",
                                duration_ms=round((time.perf_counter() - t1) * 1000.0, 1),
                                summary=f"{cstat['class_name']}: {cstat['percentage_valid']:.2f}% ({cstat['area_km2']:.3f} km²).",
                                inputs={"analysis_id": active_analysis_id, "class_id": cid},
                            )
                        )
                        _add_source("segmentation_prediction")
                        raw_outputs.append({"tool": tool_name, "class_stat": cstat})
                        cards.append(
                            EvidenceCard(
                                title=f"Predicted {cstat['class_name']}",
                                kind="metric",
                                primary_value=f"{cstat['percentage_valid']:.2f}%",
                                subtitle=f"{cstat['area_km2']:.3f} km² of {cstat['valid_area_km2']:.2f} km² valid AOI",
                                provenance=f"{cstat['scene_id']} ({cstat['acquisition_date']}, MS13 U-Net)",
                                source_type="segmentation_prediction",
                            )
                        )
                        answer_parts.append(
                            f"Predicted {cstat['class_name']} covers {cstat['percentage_valid']:.2f}% "
                            f"({cstat['area_km2']:.3f} km² of {cstat['valid_area_km2']:.2f} km² valid cloud-free AOI) "
                            f"in scene {cstat['scene_id']} ({cstat['acquisition_date']})."
                        )
                        map_action = MapActionDirective(
                            action="highlight_class",
                            highlight_class_id=cid,
                            highlight_class_name=cstat["class_name"],
                            overlay_url=cstat["highlight_overlay_url"],
                            overlay_coordinates_wgs84=cstat["overlay_coordinates_wgs84"],
                            legend_title=f"Predicted {cstat['class_name']} ({cstat['percentage_valid']:.1f}%)",
                        )

                elif tool_name == "compute_spectral_index":
                    idx_type = str(args.get("index_type") or "NDVI").upper()
                    opt_sid = args.get("scene_id") or opt_scene_id or self._resolve_optical_scene_id(request, trace)
                    if not opt_sid:
                        answer_parts.append(f"No Sentinel-2 scene was available to compute {idx_type}.")
                        continue
                    sp = self.registry.compute_spectral_index(
                        index_type=idx_type,  # type: ignore[arg-type]
                        scene_id=opt_sid,
                        collection=request.selected_collection or "sentinel-2-l1c",
                        aoi=request.aoi,
                    )
                    spectral_res = sp
                    trace.append(
                        ToolTraceStep(
                            step=len(trace) + 1,
                            tool_name="compute_spectral_index",
                            status="reused" if sp.reused_from_cache else "completed",
                            duration_ms=round((time.perf_counter() - t0) * 1000.0, 1),
                            summary=f"{sp.index_type}: mean={sp.mean:.3f}, median={sp.median:.3f} ({sp.scene_id}).",
                            inputs={"index_type": sp.index_type, "scene_id": sp.scene_id},
                        )
                    )
                    _add_source("spectral_measurement")
                    raw_outputs.append({"tool": tool_name, "spectral_index": sp.model_dump()})
                    cards.append(
                        EvidenceCard(
                            title=f"{sp.index_type} Spectral Index",
                            kind="spectral_index",
                            primary_value=f"Mean {sp.mean:.3f}",
                            subtitle=f"Median {sp.median:.3f} (p10 {sp.p10:.2f} .. p90 {sp.p90:.2f})",
                            provenance=f"{sp.formula} on {sp.scene_id} ({sp.acquisition_date})",
                            source_type="spectral_measurement",
                        )
                    )
                    answer_parts.append(
                        f"Deterministic {sp.index_type} ({sp.formula}) for {sp.scene_id} ({sp.acquisition_date}) "
                        f"has mean {sp.mean:.3f}, median {sp.median:.3f} (p10={sp.p10:.3f}, p90={sp.p90:.3f}) across {sp.valid_area_km2:.2f} km²."
                    )
                    if map_action.action == "none":
                        map_action = MapActionDirective(
                            action="show_spectral_index",
                            overlay_url=sp.overlay_url,
                            overlay_coordinates_wgs84=sp.overlay_coordinates_wgs84,
                            legend_title=f"{sp.index_type} ({sp.acquisition_date})",
                        )

                elif tool_name == "assess_scene_quality":
                    opt_sid = opt_scene_id or self._resolve_optical_scene_id(request, trace)
                    if not opt_sid:
                        continue
                    q_res = self.registry.assess_scene_quality(
                        scene_id=opt_sid,
                        collection=request.selected_collection or "sentinel-2-l1c",
                        analysis_id=active_analysis_id,
                    )
                    trace.append(
                        ToolTraceStep(
                            step=len(trace) + 1,
                            tool_name="assess_scene_quality",
                            status="completed",
                            duration_ms=round((time.perf_counter() - t0) * 1000.0, 1),
                            summary=f"Scene cloud cover {q_res['scene_wide_cloud_cover_pct']}%, AOI cloud-masked {q_res.get('aoi_cloud_masked_pct', 0.0)}%.",
                            inputs={"scene_id": opt_sid},
                        )
                    )
                    _add_source("satellite_metadata")
                    raw_outputs.append({"tool": tool_name, "quality": q_res})
                    cards.append(
                        EvidenceCard(
                            title="Cloud & Quality Audit",
                            kind="quality",
                            primary_value=f"{q_res.get('aoi_cloud_masked_pct', 0.0):.2f}% AOI masked",
                            subtitle=f"Scene cloud cover: {q_res['scene_wide_cloud_cover_pct']}% | PB {q_res.get('processing_baseline')}",
                            provenance=f"{opt_sid} ({q_res.get('cloud_mask_source', 'STAC metadata')})",
                            source_type="satellite_metadata",
                        )
                    )
                    answer_parts.append(
                        f"Quality audit for {opt_sid}: scene-wide cloud cover is {q_res['scene_wide_cloud_cover_pct']}% "
                        f"and {q_res.get('aoi_cloud_masked_pct', 0.0):.2f}% ({q_res.get('aoi_cloud_masked_area_km2', 0.0):.4f} km²) "
                        "of the AOI was excluded due to cloud/cirrus/snow masking."
                    )

                elif tool_name == "compare_temporal_landcover":
                    b_sid = args.get("before_scene_id")
                    a_sid = args.get("after_scene_id")
                    if not (b_sid and a_sid):
                        if request.active_comparison_id:
                            existing_cmp = get_temporal_comparison_record(request.active_comparison_id)
                            if existing_cmp and existing_cmp.corroborated_change_area_km2 is not None:
                                temporal_res = existing_cmp
                        if temporal_res is None:
                            pair = self.base_nlq._resolve_two_scenes_for_compare(request, trace)
                            if not pair:
                                answer_parts.append(
                                    "Two distinct compatible Sentinel-2 L1C observations over this AOI are required for temporal comparison."
                                )
                                continue
                            b_sid, a_sid, _cmp_col = pair
                    if temporal_res is None:
                        temporal_res = self.registry.compare_temporal_landcover(
                            before_scene_id=b_sid,
                            after_scene_id=a_sid,
                            collection="sentinel-2-l1c",
                            aoi=request.aoi,
                        )
                    trace.append(
                        ToolTraceStep(
                            step=len(trace) + 1,
                            tool_name="compare_temporal_landcover",
                            status="reused" if temporal_res.reused_from_cache else "completed",
                            duration_ms=round((time.perf_counter() - t0) * 1000.0, 1),
                            summary=(
                                f"Raw change {temporal_res.changed_percentage:.2f}% vs corroborated candidate change "
                                f"{temporal_res.corroborated_change_pct or 0.0:.2f}% ({temporal_res.before_date} -> {temporal_res.after_date})."
                            ),
                            inputs={"before": temporal_res.before_scene_id, "after": temporal_res.after_scene_id},
                        )
                    )
                    _add_source("segmentation_prediction")
                    _add_source("spectral_measurement")
                    raw_outputs.append({"tool": tool_name, "temporal": temporal_res.model_dump()})
                    cards.extend(
                        [
                            EvidenceCard(
                                title="Raw Predicted Transitions",
                                kind="temporal_change",
                                primary_value=f"{temporal_res.changed_percentage:.2f}%",
                                subtitle=f"{temporal_res.changed_area_km2:.3f} km² ({temporal_res.low_confidence_changed_pct or 0.0:.2f}% low-confidence <0.60)",
                                provenance=f"{temporal_res.before_date} -> {temporal_res.after_date} ({temporal_res.days_apart}d)",
                                source_type="segmentation_prediction",
                            ),
                            EvidenceCard(
                                title="Corroborated Candidate Change",
                                kind="temporal_change",
                                primary_value=f"{temporal_res.corroborated_change_pct or 0.0:.2f}%",
                                subtitle=f"{temporal_res.corroborated_change_area_km2 or 0.0:.3f} km² (conf>=0.60 & ΔNDVI/ΔNDWI/ΔNDBI)",
                                provenance="Uncalibrated softmax >=0.60 + directional spectral corroboration",
                                source_type="spectral_measurement",
                            ),
                        ]
                    )
                    answer_parts.append(
                        f"Corroborated temporal comparison ({temporal_res.before_date} -> {temporal_res.after_date}, {temporal_res.days_apart} days apart, "
                        f"seasonal compatibility: {temporal_res.seasonal_compatibility}): raw model argmax differences cover "
                        f"{temporal_res.changed_percentage:.2f}% ({temporal_res.changed_area_km2:.3f} km²), of which "
                        f"{temporal_res.low_confidence_changed_pct or 0.0:.2f}% ({temporal_res.low_confidence_changed_area_km2 or 0.0:.3f} km²) "
                        f"had uncalibrated confidence < {temporal_res.confidence_threshold:.2f}. Restricting to high-confidence transitions "
                        f"corroborated by real ΔNDVI/ΔNDWI/ΔNDBI reduces candidate change to {temporal_res.corroborated_change_pct or 0.0:.2f}% "
                        f"({temporal_res.corroborated_change_area_km2 or 0.0:.3f} km²; corroborated vegetation->built-up: "
                        f"{temporal_res.corroborated_veg_to_urban_pct or 0.0:.2f}% / {temporal_res.corroborated_veg_to_urban_area_km2 or 0.0:.3f} km²). "
                        "Real-world change remains unverified without ground truth."
                    )
                    limitations.extend(temporal_res.warnings)
                    focus = args.get("focus", "corroborated")
                    if focus == "corroborated" and temporal_res.corroborated_overlay_url:
                        map_action = MapActionDirective(
                            action="show_corroborated_change",
                            overlay_url=temporal_res.corroborated_overlay_url,
                            overlay_coordinates_wgs84=temporal_res.overlay_coordinates_wgs84,
                            legend_title=f"Corroborated Candidate Change ({temporal_res.before_date} -> {temporal_res.after_date})",
                        )
                    elif focus == "veg_to_builtup":
                        map_action = MapActionDirective(
                            action="show_veg_to_builtup",
                            overlay_url=temporal_res.veg_to_urban_overlay_url,
                            overlay_coordinates_wgs84=temporal_res.overlay_coordinates_wgs84,
                            legend_title=f"Candidate Veg -> Built-up ({temporal_res.before_date} -> {temporal_res.after_date})",
                        )
                    else:
                        map_action = MapActionDirective(
                            action="show_temporal_change",
                            overlay_url=temporal_res.change_overlay_url,
                            overlay_coordinates_wgs84=temporal_res.overlay_coordinates_wgs84,
                            legend_title=f"Predicted Change ({temporal_res.before_date} -> {temporal_res.after_date})",
                        )

            deterministic_answer = " ".join(answer_parts) if answer_parts else "Completed requested geospatial tools."
            if orchestration_mode == "llm_tool_calling":
                final_answer, _ = self.llm_client.synthesize_grounded_answer(
                    user_query=original_query,
                    tool_results=raw_outputs,
                    fallback_answer=deterministic_answer,
                )
            else:
                final_answer = deterministic_answer

            return NLQueryResponse(
                query=original_query,
                conversation_id=conv_id,
                intent="compound_multimodal" if len(planned_calls) > 1 else planned_calls[0][0],
                status="answered",
                answer=final_answer,
                llm_provider_status=llm_status,
                orchestration_mode=orchestration_mode,  # type: ignore[arg-type]
                vqa_status=vlm_status,
                grounded_in_evidence=True,
                evidence_sources=sources or ["satellite_metadata"],
                tool_trace=trace,
                evidence_cards=cards,
                map_action=map_action,
                analysis_result=analysis_dict,
                spectral_index_result=spectral_res,
                temporal_comparison_result=temporal_res,
                sar_analysis_result=sar_dict,
                multimodal_fusion_result=fusion_dict,
                limitations=limitations[:6],
                suggested_followups=[
                    "Compare water bodies using both optical and SAR sensors.",
                    "Show corroborated candidate changes only.",
                    "What about NDVI for the same scene?",
                    "What are the limitations of this analysis?",
                ],
            )
        except Exception as exc:
            logger.exception("Multimodal tool execution error: %s", exc)
            return NLQueryResponse(
                query=original_query,
                conversation_id=conv_id,
                intent="tool_execution_error",
                status="error",
                answer=f"Geospatial tool execution failed: {exc}",
                llm_provider_status=llm_status,
                orchestration_mode=orchestration_mode,  # type: ignore[arg-type]
                vqa_status=vlm_status,
                grounded_in_evidence=True,
                tool_trace=trace,
            )
