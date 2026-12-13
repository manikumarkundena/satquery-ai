"""Environment-configurable LLM (structured tool calling) & VLM (multimodal VQA) provider adapters.

Zero hardcoded API keys. Supports:
- OpenAI / OpenAI-compatible Chat Completions (tools + base64 image_url vision)
- Google Gemini generateContent (functionDeclarations + inlineData vision)
- Anthropic Messages API (tools + base64 image vision)

Scientific integrity guarantees:
- Never claims LLM or VLM execution when credentials are absent.
- Never misrepresents a text-only JSON summary as Visual Question Answering (VQA).
- Validates every planned tool call against the registered geospatial tool catalog.
- Audits synthesized answers to ensure quantitative statements match deterministic tool outputs.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
import json
import logging
import os
from pathlib import Path
import re
from typing import Any

import httpx

from backend.core.config import Settings, get_settings

logger = logging.getLogger("satquery.llm")


@dataclass(frozen=True)
class ProviderConfig:
    provider: str | None
    model: str | None
    api_key: str | None
    base_url: str | None
    available: bool
    status_label: str


@dataclass(frozen=True)
class PlannedToolCall:
    tool_name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class LLMPlanResult:
    tool_calls: list[PlannedToolCall]
    direct_text: str | None = None
    needs_clarification: bool = False
    clarification_prompt: str | None = None
    provider_used: str | None = None


@dataclass(frozen=True)
class VQAResult:
    available: bool
    answer: str | None
    provider_used: str | None
    images_inspected: list[str] = field(default_factory=list)
    status_message: str = ""


def resolve_llm_config(settings: Settings | None = None) -> ProviderConfig:
    """Detect environment-configured LLM provider and credentials without hardcoding keys."""
    cfg = settings or get_settings()
    provider = (cfg.llm_provider or os.getenv("SATQUERY_LLM_PROVIDER") or "").strip().lower() or None
    api_key = cfg.llm_api_key or os.getenv("SATQUERY_LLM_API_KEY")
    model = cfg.llm_model or os.getenv("SATQUERY_LLM_MODEL")
    base_url = cfg.llm_base_url or os.getenv("SATQUERY_LLM_BASE_URL")

    if not api_key:
        if (provider in (None, "openai", "openai_compatible")) and os.getenv("OPENAI_API_KEY"):
            provider = provider or "openai"
            api_key = os.getenv("OPENAI_API_KEY")
        elif (provider in (None, "gemini")) and (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
            provider = "gemini"
            api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        elif (provider in (None, "anthropic")) and os.getenv("ANTHROPIC_API_KEY"):
            provider = "anthropic"
            api_key = os.getenv("ANTHROPIC_API_KEY")

    if not provider or not api_key:
        return ProviderConfig(
            provider=None,
            model=None,
            api_key=None,
            base_url=None,
            available=False,
            status_label="unavailable (no external LLM credentials configured — deterministic tool-grounded fallback active)",
        )

    default_models = {
        "openai": "gpt-4o-mini",
        "openai_compatible": "gpt-4o-mini",
        "gemini": "gemini-2.5-flash",
        "anthropic": "claude-3-5-sonnet-20241022",
    }
    resolved_model = model or default_models.get(provider, "gpt-4o-mini")
    return ProviderConfig(
        provider=provider,
        model=resolved_model,
        api_key=api_key,
        base_url=base_url,
        available=True,
        status_label=f"configured ({provider}:{resolved_model})",
    )


def resolve_vlm_config(settings: Settings | None = None) -> ProviderConfig:
    """Detect environment-configured Vision-Language Model (VLM) for genuine image-grounded VQA."""
    cfg = settings or get_settings()
    v_provider = (cfg.vlm_provider or os.getenv("SATQUERY_VLM_PROVIDER") or "").strip().lower() or None
    v_key = cfg.vlm_api_key or os.getenv("SATQUERY_VLM_API_KEY")
    v_model = cfg.vlm_model or os.getenv("SATQUERY_VLM_MODEL")
    v_base = cfg.vlm_base_url or os.getenv("SATQUERY_VLM_BASE_URL")

    if v_provider and v_key:
        return ProviderConfig(
            provider=v_provider,
            model=v_model or "gpt-4o-mini",
            api_key=v_key,
            base_url=v_base,
            available=True,
            status_label=f"configured ({v_provider}:{v_model or 'default'})",
        )

    # Reuse LLM config only if it is a known multimodal vision provider
    llm_cfg = resolve_llm_config(cfg)
    if llm_cfg.available and llm_cfg.provider in ("openai", "gemini", "anthropic", "openai_compatible"):
        return ProviderConfig(
            provider=llm_cfg.provider,
            model=v_model or llm_cfg.model,
            api_key=llm_cfg.api_key,
            base_url=v_base or llm_cfg.base_url,
            available=True,
            status_label=f"configured ({llm_cfg.provider}:{v_model or llm_cfg.model})",
        )

    return ProviderConfig(
        provider=None,
        model=None,
        api_key=None,
        base_url=None,
        available=False,
        status_label=(
            "blocked (no vision-language model credentials configured; set SATQUERY_VLM_PROVIDER / "
            "SATQUERY_VLM_API_KEY or OPENAI_API_KEY / GEMINI_API_KEY / ANTHROPIC_API_KEY for genuine VQA)"
        ),
    )


def verify_numeric_grounding(answer: str, evidence_payload: Any) -> tuple[bool, list[str]]:
    """Check whether quantitative area/percentage numbers in an LLM answer exist in tool evidence."""
    evidence_str = json.dumps(evidence_payload, default=str)
    evidence_nums = set(re.findall(r"-?\d+(?:\.\d+)?", evidence_str))
    # Extract numbers attached to scientific units (%, km², dB, days, px)
    claimed = re.findall(r"(-?\d+(?:\.\d+)?)\s*(?:%|km²|km2|dB|pixels|px)", answer, flags=re.IGNORECASE)
    unverified: list[str] = []
    for num in claimed:
        if num in evidence_nums:
            continue
        # Allow minor rounding (e.g. 67.01 -> 67.0)
        try:
            val = float(num)
            matched = any(abs(val - float(en)) <= 0.15 for en in evidence_nums if len(en) <= 12)
            if not matched:
                unverified.append(num)
        except ValueError:
            continue
    return len(unverified) == 0, unverified


_UNSUPPORTED_CAUSAL_PHRASES = (
    "confirmed deforestation",
    "verified ground truth",
    "100% accurate",
    "definitely flooded",
    "confirmed construction",
    "proves illegal",
)


def verify_semantic_grounding(answer: str, evidence_payload: Any) -> tuple[bool, list[str]]:
    """Audit synthesized text for ungrounded observation IDs, dates, or unsupported causal claims."""
    issues: list[str] = []
    lower = answer.lower()
    for phrase in _UNSUPPORTED_CAUSAL_PHRASES:
        if phrase in lower:
            issues.append(f"unsupported_causal_claim:{phrase}")

    evidence_str = json.dumps(evidence_payload, default=str)
    # Check any cited Sentinel scene IDs exist in evidence
    cited_scenes = re.findall(r"\bS[12][ABC]?_[A-Z0-9_]{8,}\b", answer)
    for sid in cited_scenes:
        if sid not in evidence_str:
            issues.append(f"ungrounded_scene_id:{sid}")

    # Check any ISO dates cited exist in evidence
    cited_dates = re.findall(r"\b20\d{2}-\d{2}-\d{2}\b", answer)
    for dt in cited_dates:
        if dt not in evidence_str:
            issues.append(f"ungrounded_date:{dt}")

    return len(issues) == 0, issues


class GeospatialLLMClient:
    """Executes genuine structured tool planning, grounded synthesis, and multimodal VQA."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def plan_tool_calls(
        self,
        *,
        user_query: str,
        workspace_context: dict[str, Any],
        conversation_history: list[dict[str, str]],
        tool_schemas: list[dict[str, Any]],
    ) -> LLMPlanResult:
        """Ask the configured LLM to emit validated structured tool calls for the user's question."""
        cfg = resolve_llm_config(self.settings)
        if not cfg.available or not cfg.provider or not cfg.api_key:
            raise RuntimeError(cfg.status_label)

        system_prompt = (
            "You are the SatQuery AI geospatial tool planner. You NEVER compute areas, percentages, "
            "backscatter dB, or spectral indices yourself, and you NEVER invent satellite scenes. "
            "Select one or more registered deterministic geospatial tools to answer the user's "
            "question (including compound multi-tool questions and conversational follow-ups). "
            "If an essential input like AOI or a second date is missing, do NOT call tools — instead "
            "ask a concise clarification question. "
            f"Workspace context JSON: {json.dumps(workspace_context, default=str)}"
        )

        valid_tool_names = {t["name"] for t in tool_schemas}

        if cfg.provider in ("openai", "openai_compatible"):
            base = (cfg.base_url or "https://api.openai.com/v1").rstrip("/")
            messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
            for turn in conversation_history[-6:]:
                messages.append({"role": turn["role"], "content": turn["content"]})
            messages.append({"role": "user", "content": user_query})

            tools_openai = [
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t["description"],
                        "parameters": t["parameters"],
                    },
                }
                for t in tool_schemas
            ]
            with httpx.Client(timeout=self.settings.llm_timeout_seconds) as client:
                resp = client.post(
                    f"{base}/chat/completions",
                    headers={"Authorization": f"Bearer {cfg.api_key}"},
                    json={
                        "model": cfg.model,
                        "messages": messages,
                        "tools": tools_openai,
                        "tool_choice": "auto",
                        "temperature": 0.0,
                    },
                )
                resp.raise_for_status()
                msg = resp.json()["choices"][0]["message"]

            calls: list[PlannedToolCall] = []
            for tc in msg.get("tool_calls") or []:
                fn = tc.get("function") or {}
                name = str(fn.get("name") or "")
                if name not in valid_tool_names:
                    logger.warning("Rejected unregistered LLM tool call: %s", name)
                    continue
                raw_args = fn.get("arguments") or "{}"
                args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                calls.append(PlannedToolCall(tool_name=name, arguments=args))

            content = msg.get("content")
            return LLMPlanResult(
                tool_calls=calls,
                direct_text=content if not calls else None,
                needs_clarification=bool(content and not calls and "?" in content),
                clarification_prompt=content if (content and not calls and "?" in content) else None,
                provider_used=f"{cfg.provider}:{cfg.model}",
            )

        if cfg.provider == "gemini":
            base = (cfg.base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
            url = f"{base}/models/{cfg.model}:generateContent?key={cfg.api_key}"
            decls = [
                {
                    "name": t["name"],
                    "description": t["description"],
                    "parameters": t["parameters"],
                }
                for t in tool_schemas
            ]
            contents = [
                {"role": "user" if h["role"] == "user" else "model", "parts": [{"text": h["content"]}]}
                for h in conversation_history[-6:]
            ]
            contents.append({"role": "user", "parts": [{"text": user_query}]})
            with httpx.Client(timeout=self.settings.llm_timeout_seconds) as client:
                resp = client.post(
                    url,
                    json={
                        "systemInstruction": {"parts": [{"text": system_prompt}]},
                        "contents": contents,
                        "tools": [{"functionDeclarations": decls}],
                        "generationConfig": {"temperature": 0.0},
                    },
                )
                resp.raise_for_status()
                parts = resp.json()["candidates"][0]["content"].get("parts") or []

            calls = []
            texts = []
            for p in parts:
                if "functionCall" in p:
                    fc = p["functionCall"]
                    name = str(fc.get("name") or "")
                    if name in valid_tool_names:
                        calls.append(PlannedToolCall(tool_name=name, arguments=dict(fc.get("args") or {})))
                elif "text" in p:
                    texts.append(str(p["text"]))
            txt = "\n".join(texts).strip() or None
            return LLMPlanResult(
                tool_calls=calls,
                direct_text=txt if not calls else None,
                needs_clarification=bool(txt and not calls and "?" in txt),
                clarification_prompt=txt if (txt and not calls and "?" in txt) else None,
                provider_used=f"gemini:{cfg.model}",
            )

        if cfg.provider == "anthropic":
            base = (cfg.base_url or "https://api.anthropic.com/v1").rstrip("/")
            tools_claude = [
                {
                    "name": t["name"],
                    "description": t["description"],
                    "input_schema": t["parameters"],
                }
                for t in tool_schemas
            ]
            msgs = [{"role": h["role"], "content": h["content"]} for h in conversation_history[-6:]]
            msgs.append({"role": "user", "content": user_query})
            with httpx.Client(timeout=self.settings.llm_timeout_seconds) as client:
                resp = client.post(
                    f"{base}/messages",
                    headers={
                        "x-api-key": cfg.api_key,
                        "anthropic-version": "2023-06-01",
                    },
                    json={
                        "model": cfg.model,
                        "max_tokens": 1024,
                        "temperature": 0.0,
                        "system": system_prompt,
                        "messages": msgs,
                        "tools": tools_claude,
                    },
                )
                resp.raise_for_status()
                blocks = resp.json().get("content") or []

            calls = []
            texts = []
            for b in blocks:
                if b.get("type") == "tool_use" and b.get("name") in valid_tool_names:
                    calls.append(PlannedToolCall(tool_name=b["name"], arguments=dict(b.get("input") or {})))
                elif b.get("type") == "text":
                    texts.append(str(b.get("text") or ""))
            txt = "\n".join(texts).strip() or None
            return LLMPlanResult(
                tool_calls=calls,
                direct_text=txt if not calls else None,
                needs_clarification=bool(txt and not calls and "?" in txt),
                clarification_prompt=txt if (txt and not calls and "?" in txt) else None,
                provider_used=f"anthropic:{cfg.model}",
            )

        raise RuntimeError(f"Unsupported LLM provider '{cfg.provider}'.")

    def synthesize_grounded_answer(
        self,
        *,
        user_query: str,
        tool_results: list[dict[str, Any]],
        fallback_answer: str,
    ) -> tuple[str, bool]:
        """Synthesize a concise natural language answer grounded strictly in deterministic tool JSON."""
        cfg = resolve_llm_config(self.settings)
        if not cfg.available or not cfg.provider or not cfg.api_key:
            return fallback_answer, True

        sys_prompt = (
            "You are SatQuery AI's scientific remote sensing analyst. Synthesize a concise, clear "
            "answer grounded EXCLUSIVELY in the deterministic tool outputs provided below. "
            "Strict rules: (1) Every number, percentage, area (km²), dB value, and date MUST appear "
            "verbatim in the tool outputs. (2) Clearly distinguish model predictions (58.01% val mIoU) "
            "from verified ground truth and distinguish evidence-level optical-SAR fusion from a "
            "trained multimodal neural network. (3) Never declare unverified deforestation, flooding, "
            "or construction."
        )
        user_msg = f"Question: {user_query}\n\nDeterministic Tool Outputs:\n{json.dumps(tool_results, default=str)[:12000]}"

        try:
            text = ""
            if cfg.provider in ("openai", "openai_compatible"):
                base = (cfg.base_url or "https://api.openai.com/v1").rstrip("/")
                with httpx.Client(timeout=self.settings.llm_timeout_seconds) as client:
                    resp = client.post(
                        f"{base}/chat/completions",
                        headers={"Authorization": f"Bearer {cfg.api_key}"},
                        json={
                            "model": cfg.model,
                            "messages": [
                                {"role": "system", "content": sys_prompt},
                                {"role": "user", "content": user_msg},
                            ],
                            "temperature": 0.1,
                            "max_tokens": 600,
                        },
                    )
                    resp.raise_for_status()
                    text = str(resp.json()["choices"][0]["message"].get("content") or "").strip()
            elif cfg.provider == "gemini":
                base = (cfg.base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
                url = f"{base}/models/{cfg.model}:generateContent?key={cfg.api_key}"
                with httpx.Client(timeout=self.settings.llm_timeout_seconds) as client:
                    resp = client.post(
                        url,
                        json={
                            "systemInstruction": {"parts": [{"text": sys_prompt}]},
                            "contents": [{"role": "user", "parts": [{"text": user_msg}]}],
                            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 600},
                        },
                    )
                    resp.raise_for_status()
                    parts = resp.json()["candidates"][0]["content"].get("parts") or []
                    text = "\n".join(str(p.get("text") or "") for p in parts).strip()
            elif cfg.provider == "anthropic":
                base = (cfg.base_url or "https://api.anthropic.com/v1").rstrip("/")
                with httpx.Client(timeout=self.settings.llm_timeout_seconds) as client:
                    resp = client.post(
                        f"{base}/messages",
                        headers={
                            "x-api-key": cfg.api_key,
                            "anthropic-version": "2023-06-01",
                        },
                        json={
                            "model": cfg.model,
                            "max_tokens": 600,
                            "temperature": 0.1,
                            "system": sys_prompt,
                            "messages": [{"role": "user", "content": user_msg}],
                        },
                    )
                    resp.raise_for_status()
                    text = "\n".join(
                        str(b.get("text") or "")
                        for b in (resp.json().get("content") or [])
                        if b.get("type") == "text"
                    ).strip()

            if not text:
                return fallback_answer, True

            ok, unverified = verify_numeric_grounding(text, tool_results)
            if not ok:
                logger.warning(
                    "LLM synthesis contained unverified numeric claims (%s); falling back to deterministic grounded answer.",
                    unverified,
                )
                return fallback_answer, True
            return text, True
        except Exception as exc:
            logger.warning("LLM synthesis failed (%s); using deterministic grounded answer.", exc)
            return fallback_answer, True

    def run_visual_question_answering(
        self,
        *,
        user_query: str,
        image_paths: list[tuple[str, Path]],
        deterministic_summary: dict[str, Any],
    ) -> VQAResult:
        """Run genuine multimodal Vision-Language Model (VLM) inspection over real PNG imagery/overlays.

        Returns VQAResult(available=False) when no VLM provider credentials are configured —
        NEVER substitutes a text-only JSON summary as VQA.
        """
        vcfg = resolve_vlm_config(self.settings)
        if not vcfg.available or not vcfg.provider or not vcfg.api_key:
            return VQAResult(
                available=False,
                answer=None,
                provider_used=None,
                images_inspected=[],
                status_message=vcfg.status_label,
            )

        encoded_images: list[tuple[str, str]] = []
        for label, path in image_paths:
            if path.is_file():
                b64 = base64.b64encode(path.read_bytes()).decode("ascii")
                encoded_images.append((label, b64))

        if not encoded_images:
            return VQAResult(
                available=False,
                answer=None,
                provider_used=f"{vcfg.provider}:{vcfg.model}",
                images_inspected=[],
                status_message="No rendered PNG satellite/overlay artifacts were available to inspect visually.",
            )

        sys_prompt = (
            "You are a remote sensing visual analyst inspecting real satellite imagery, SAR radar "
            "composites, or land-cover segmentation overlays. Provide ONLY qualitative visual "
            "observations of spatial patterns visible in the attached image(s) (shapes, clusters, "
            "corridors, edge artifacts). Do NOT invent area measurements, percentages, or dB values — "
            "all quantitative measurements are supplied separately by deterministic geospatial tools. "
            "Explicitly note that visual interpretation is qualitative and not verified ground truth."
        )
        context_text = (
            f"User question: {user_query}\n"
            f"Attached visual layers: {', '.join(lbl for lbl, _ in encoded_images)}\n"
            f"Deterministic tool metadata (reference only, do not invent new metrics): "
            f"{json.dumps(deterministic_summary, default=str)[:4000]}"
        )

        try:
            answer = ""
            if vcfg.provider in ("openai", "openai_compatible"):
                base = (vcfg.base_url or "https://api.openai.com/v1").rstrip("/")
                content: list[dict[str, Any]] = [{"type": "text", "text": context_text}]
                for _, b64 in encoded_images:
                    content.append(
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}}
                    )
                with httpx.Client(timeout=self.settings.llm_timeout_seconds) as client:
                    resp = client.post(
                        f"{base}/chat/completions",
                        headers={"Authorization": f"Bearer {vcfg.api_key}"},
                        json={
                            "model": vcfg.model,
                            "messages": [
                                {"role": "system", "content": sys_prompt},
                                {"role": "user", "content": content},
                            ],
                            "temperature": 0.1,
                            "max_tokens": 450,
                        },
                    )
                    resp.raise_for_status()
                    answer = str(resp.json()["choices"][0]["message"].get("content") or "").strip()
            elif vcfg.provider == "gemini":
                base = (vcfg.base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
                url = f"{base}/models/{vcfg.model}:generateContent?key={vcfg.api_key}"
                parts: list[dict[str, Any]] = [{"text": context_text}]
                for _, b64 in encoded_images:
                    parts.append({"inlineData": {"mimeType": "image/png", "data": b64}})
                with httpx.Client(timeout=self.settings.llm_timeout_seconds) as client:
                    resp = client.post(
                        url,
                        json={
                            "systemInstruction": {"parts": [{"text": sys_prompt}]},
                            "contents": [{"role": "user", "parts": parts}],
                            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 450},
                        },
                    )
                    resp.raise_for_status()
                    rparts = resp.json()["candidates"][0]["content"].get("parts") or []
                    answer = "\n".join(str(p.get("text") or "") for p in rparts).strip()
            elif vcfg.provider == "anthropic":
                base = (vcfg.base_url or "https://api.anthropic.com/v1").rstrip("/")
                content = []
                for _, b64 in encoded_images:
                    content.append(
                        {
                            "type": "image",
                            "source": {"type": "base64", "media_type": "image/png", "data": b64},
                        }
                    )
                content.append({"type": "text", "text": context_text})
                with httpx.Client(timeout=self.settings.llm_timeout_seconds) as client:
                    resp = client.post(
                        f"{base}/messages",
                        headers={
                            "x-api-key": vcfg.api_key,
                            "anthropic-version": "2023-06-01",
                        },
                        json={
                            "model": vcfg.model,
                            "max_tokens": 450,
                            "temperature": 0.1,
                            "system": sys_prompt,
                            "messages": [{"role": "user", "content": content}],
                        },
                    )
                    resp.raise_for_status()
                    answer = "\n".join(
                        str(b.get("text") or "")
                        for b in (resp.json().get("content") or [])
                        if b.get("type") == "text"
                    ).strip()

            return VQAResult(
                available=True,
                answer=answer,
                provider_used=f"{vcfg.provider}:{vcfg.model}",
                images_inspected=[lbl for lbl, _ in encoded_images],
                status_message=f"visual interpretation completed via {vcfg.provider}:{vcfg.model}",
            )
        except Exception as exc:
            logger.warning("VLM visual question answering failed: %s", exc)
            return VQAResult(
                available=False,
                answer=None,
                provider_used=f"{vcfg.provider}:{vcfg.model}",
                images_inspected=[],
                status_message=f"VLM request failed: {exc}",
            )
