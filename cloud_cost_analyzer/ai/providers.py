"""AI provider adapters.

Three providers, one interface. :class:`HeuristicProvider` needs no key and no
network - it is the reason "generate report" always produces something useful.
The LLM providers are asked for strict JSON so their output lands in the same
:class:`AIReport` structure as the heuristic one.
"""

from __future__ import annotations

import json
import logging
import os
import re
from abc import ABC, abstractmethod
from typing import Any

from cloud_cost_analyzer.ai.models import ActionItem, AIReport, ReportSection
from cloud_cost_analyzer.core.settings import Settings, get_settings

log = logging.getLogger(__name__)


class ProviderUnavailable(RuntimeError):
    """The provider has no credentials, no SDK, or refused the request."""


def load_secret(name: str) -> str:
    """Read a secret from the environment, falling back to Streamlit secrets."""
    value = os.environ.get(name)
    if value and value.strip():
        return value.strip()
    try:
        import streamlit as st

        secret = st.secrets.get(name)  # type: ignore[union-attr]
        if secret:
            return str(secret).strip()
    except Exception:  # noqa: BLE001 - secrets are optional in every non-Streamlit context
        pass
    return ""


SYSTEM_PROMPT = """You are a senior AWS FinOps consultant writing for an engineering \
leadership audience. You are precise with numbers, sceptical of easy wins, and you \
name trade-offs rather than hiding them.

You will receive a JSON cost analysis. Write a report grounded ONLY in that data.

Hard rules:
- Never invent a number. Every dollar figure must come from the JSON.
- Recommendations sharing a "mutually_exclusive_with" group are ALTERNATIVES. Never \
sum them and never present both as achievable at once. Put ONLY recommendations with \
"selected": true in the actions list - a false one was passed over for a stronger \
option in the same group.
- Savings on the same service COMPOUND rather than add: each change acts on what the \
previous one left behind. The actions you list will therefore total less than a naive \
sum of their parts.
- "realizable_monthly_savings" is the authoritative savings figure. Never exceed it.
- Name the trade-off for anything risky (Spot interruption, Deep Archive retrieval \
time, reduced Lambda CPU share, region latency).
- Write in plain English. No filler, no marketing language, no restating the obvious.

Respond with ONLY a JSON object in exactly this shape:
{
  "title": "short report title",
  "executive_summary": "2-4 sentences for a CTO: what the estate costs, what is \
recoverable, and the single most important thing to do",
  "sections": [
    {"heading": "Where the money goes", "body": "prose", "bullets": ["..."]},
    {"heading": "What is recoverable", "body": "prose", "bullets": ["..."]},
    {"heading": "Architecture and hygiene", "body": "prose", "bullets": ["..."]}
  ],
  "actions": [
    {"title": "...", "detail": "why and how", "monthly_savings": 0.0,
     "timeframe": "This week|This month|This quarter", "owner": "team name",
     "effort": "Low|Medium|High"}
  ],
  "risks": ["caveat the reader should know before acting"]
}"""


def build_user_prompt(context: dict[str, Any]) -> str:
    return (
        "Cost analysis JSON:\n\n"
        f"{json.dumps(context, indent=2, default=str)}\n\n"
        "Write the report now. Return only the JSON object, no prose around it, no "
        "markdown code fences."
    )


def _extract_json(text: str) -> dict[str, Any]:
    """Pull a JSON object out of a model response that may be fenced or padded."""
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(.+?)```", cleaned, re.DOTALL)
    if fence:
        cleaned = fence.group(1).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start != -1 and end > start:
        return json.loads(cleaned[start : end + 1])
    raise ValueError("Model response contained no JSON object")


def parse_report(payload: dict[str, Any], provider: str, model: str, raw: str = "") -> AIReport:
    sections = tuple(
        ReportSection(
            heading=str(s.get("heading", "")).strip() or "Analysis",
            body=str(s.get("body", "")).strip(),
            bullets=tuple(str(b).strip() for b in s.get("bullets", []) if str(b).strip()),
        )
        for s in payload.get("sections", [])
        if isinstance(s, dict)
    )
    actions = tuple(
        ActionItem(
            title=str(a.get("title", "")).strip(),
            detail=str(a.get("detail", "")).strip(),
            monthly_savings=float(a.get("monthly_savings", 0) or 0),
            timeframe=str(a.get("timeframe", "This month")).strip(),
            owner=str(a.get("owner", "Platform team")).strip(),
            effort=str(a.get("effort", "Medium")).strip(),
        )
        for a in payload.get("actions", [])
        if isinstance(a, dict) and str(a.get("title", "")).strip()
    )
    return AIReport(
        title=str(payload.get("title", "AWS Cost Optimization Report")).strip(),
        executive_summary=str(payload.get("executive_summary", "")).strip(),
        provider=provider,
        model=model,
        sections=sections,
        actions=actions,
        risks=tuple(str(r).strip() for r in payload.get("risks", []) if str(r).strip()),
        raw=raw,
    )


class AIProvider(ABC):
    name: str = "provider"

    @abstractmethod
    def is_available(self) -> bool: ...

    @abstractmethod
    def model_label(self) -> str: ...

    @abstractmethod
    def generate(self, context: dict[str, Any]) -> AIReport: ...


class GeminiProvider(AIProvider):
    name = "Google Gemini"

    # Ordered by preference; the first that the account can actually call wins.
    FALLBACK_MODELS = ("gemini-2.0-flash", "gemini-1.5-flash", "gemini-1.5-pro-latest")

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.api_key = load_secret("GEMINI_API_KEY")
        self._resolved_model = ""

    def is_available(self) -> bool:
        if not self.api_key:
            return False
        try:
            import google.generativeai  # noqa: F401
        except ImportError:
            return False
        return True

    def model_label(self) -> str:
        return self._resolved_model or (self.settings.gemini_model or self.FALLBACK_MODELS[0])

    def _candidates(self, genai: Any) -> list[str]:
        configured = self.settings.gemini_model
        available: set[str] = set()
        try:
            for m in genai.list_models():
                methods = getattr(m, "supported_generation_methods", None) or []
                if "generateContent" in methods:
                    available.add(str(getattr(m, "name", "")).replace("models/", ""))
        except Exception:  # noqa: BLE001 - listing is a nicety, not a requirement
            pass

        ordered = [c for c in (configured, *self.FALLBACK_MODELS) if c]
        if available:
            preferred = [c for c in ordered if c in available]
            return preferred or sorted(available)[:1]
        return ordered

    def generate(self, context: dict[str, Any]) -> AIReport:
        if not self.is_available():
            raise ProviderUnavailable("GEMINI_API_KEY is not set or google-generativeai is missing")

        import google.generativeai as genai

        genai.configure(api_key=self.api_key)
        prompt = f"{SYSTEM_PROMPT}\n\n{build_user_prompt(context)}"

        last_error: Exception | None = None
        for model_name in self._candidates(genai):
            try:
                model = genai.GenerativeModel(model_name)
                response = model.generate_content(
                    prompt,
                    generation_config={
                        "temperature": 0.3,
                        "max_output_tokens": self.settings.ai_max_output_tokens,
                        "response_mime_type": "application/json",
                    },
                )
                text = _response_text(response)
                if not text:
                    raise ProviderUnavailable("Gemini returned an empty response")
                self._resolved_model = model_name
                return parse_report(_extract_json(text), self.name, model_name, text)
            except Exception as exc:  # noqa: BLE001 - try the next model on any failure
                last_error = exc
                log.warning("Gemini model %s failed: %s", model_name, exc)
                continue
        raise ProviderUnavailable(f"All Gemini models failed: {last_error}")


def _response_text(response: Any) -> str:
    """Read text out of a Gemini response across SDK shapes."""
    text = getattr(response, "text", None)
    if text:
        return str(text)
    for candidate in getattr(response, "candidates", None) or []:
        parts = getattr(getattr(candidate, "content", None), "parts", None) or []
        chunks = [str(getattr(p, "text", "")) for p in parts if getattr(p, "text", "")]
        if chunks:
            return "\n".join(chunks)
    return ""


class AnthropicProvider(AIProvider):
    name = "Anthropic Claude"

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.api_key = load_secret("ANTHROPIC_API_KEY")

    def is_available(self) -> bool:
        if not self.api_key:
            return False
        try:
            import anthropic  # noqa: F401
        except ImportError:
            return False
        return True

    def model_label(self) -> str:
        return self.settings.anthropic_model

    def generate(self, context: dict[str, Any]) -> AIReport:
        if not self.is_available():
            raise ProviderUnavailable("ANTHROPIC_API_KEY is not set or the anthropic SDK is missing")

        import anthropic

        client = anthropic.Anthropic(api_key=self.api_key, timeout=self.settings.ai_timeout_seconds)
        try:
            message = client.messages.create(
                model=self.settings.anthropic_model,
                max_tokens=self.settings.ai_max_output_tokens,
                temperature=0.3,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": build_user_prompt(context)}],
            )
        except Exception as exc:  # noqa: BLE001
            raise ProviderUnavailable(f"Anthropic request failed: {exc}") from exc

        text = "".join(block.text for block in message.content if getattr(block, "type", "") == "text")
        if not text.strip():
            raise ProviderUnavailable("Anthropic returned an empty response")
        return parse_report(_extract_json(text), self.name, self.settings.anthropic_model, text)


class HeuristicProvider(AIProvider):
    """A deterministic analyst built from the analysis itself.

    Not a language model - a template engine with judgement encoded in it. It is
    always available, produces the same structured report, and is what makes an
    offline demo indistinguishable in shape from a live one.
    """

    name = "Built-in analyst"

    def is_available(self) -> bool:
        return True

    def model_label(self) -> str:
        return "rule-based"

    def generate(self, context: dict[str, Any]) -> AIReport:
        totals = context["totals"]
        services = context.get("services", [])
        recs = context.get("recommendations", [])
        monthly = totals["monthly_cost"]
        savings = totals["realizable_monthly_savings"]
        score = totals["efficiency_score"]

        top = services[0] if services else None
        top_two = services[:2]
        concentration = round(sum(s["percent_of_total"] for s in top_two), 1)

        summary = (
            f"The estate costs ${monthly:,.2f}/month (${totals['annual_cost']:,.2f}/year) in "
            f"{context['region']}. "
        )
        if top:
            summary += (
                f"{top['service']} alone accounts for {top['percent_of_total']:.0f}% of it at "
                f"${top['monthly_cost']:,.2f}/month. "
            )
        if savings > 0:
            summary += (
                f"${savings:,.2f}/month (${totals['realizable_annual_savings']:,.2f}/year, "
                f"{totals['savings_pct']:.0f}%) is recoverable without reducing capacity, "
                f"giving an efficiency score of {score}/100."
            )
        else:
            summary += (
                f"No material savings were found at this configuration - the estate scores "
                f"{score}/100 on efficiency."
            )

        sections = [
            self._cost_drivers(services, monthly, concentration),
            self._recoverable(context, recs, savings),
            self._architecture(context, recs),
        ]

        actions = []
        timeframes = {"Low": "This week", "Medium": "This month", "High": "This quarter"}
        actionable = [r for r in recs if r["monthly_savings"] > 0 and r.get("selected", True)]
        for rec in actionable[:5]:
            actions.append(
                ActionItem(
                    title=rec["title"],
                    detail=f"{rec['category']} change on {rec['service']}. "
                    f"Confidence {rec['confidence']:.0%}, {rec['risk'].lower()} risk.",
                    monthly_savings=rec["monthly_savings"],
                    timeframe=timeframes.get(rec["effort"], "This month"),
                    owner="Platform team",
                    effort=rec["effort"],
                )
            )

        return AIReport(
            title=f"AWS Cost Optimization Report - {context['region']}",
            executive_summary=summary,
            provider=self.name,
            model=self.model_label(),
            sections=tuple(sections),
            actions=tuple(actions),
            risks=tuple(self._risks(context, recs)),
        )

    def _cost_drivers(self, services, monthly: float, concentration: float) -> ReportSection:
        bullets = []
        for svc in services[:5]:
            top_item = svc.get("top_line_item") or "usage"
            bullets.append(
                f"**{svc['service']}** - ${svc['monthly_cost']:,.2f}/mo "
                f"({svc['percent_of_total']:.0f}% of total), driven mainly by {top_item.lower()}."
            )
        body = (
            f"The top two services carry {concentration:.0f}% of the ${monthly:,.2f}/month bill. "
            if len(services) >= 2
            else ""
        )
        body += (
            "Concentrated spend is good news for optimisation: effort spent on the largest line "
            "returns more than the same effort spread evenly."
            if concentration >= 60
            else "Spend is spread fairly evenly, so expect incremental rather than headline wins."
        )
        return ReportSection(heading="Where the money goes", body=body, bullets=tuple(bullets))

    def _recoverable(self, context, recs, savings: float) -> ReportSection:
        quick = context.get("quick_wins", {})
        by_category = context.get("savings_by_category", {})
        bullets = []
        for category, amount in list(by_category.items())[:5]:
            bullets.append(f"**{category}** - ${amount:,.2f}/mo (${amount * 12:,.2f}/yr).")
        body = (
            f"{quick.get('count', 0)} of the recommendations are low-effort and low-risk, worth "
            f"${quick.get('monthly_savings', 0):,.2f}/month between them - that is the sensible "
            f"first sprint. The full plan reaches ${savings:,.2f}/month."
            if savings > 0
            else "No recommendation exceeded its confidence threshold at this configuration."
        )
        if any(r.get("mutually_exclusive_with") for r in recs):
            body += (
                " Some recommendations are alternatives to one another (you can buy a commitment "
                "or run on Spot, not both); the total counts only the best option in each group."
            )
        return ReportSection(heading="What is recoverable", body=body, bullets=tuple(bullets))

    def _architecture(self, context, recs) -> ReportSection:
        arch = [r for r in recs if r["category"] in ("Architecture", "Networking", "Reliability")]
        bullets = [
            f"{r['title']} - "
            + (f"${r['monthly_savings']:,.2f}/mo." if r["monthly_savings"] > 0 else "no direct saving, but worth doing.")
            for r in arch[:4]
        ]
        body = (
            "These are structural changes rather than settings changes. They take longer and carry "
            "more risk, but they move the cost curve rather than shifting it down once."
            if arch
            else "No structural changes are indicated - the opportunities here are configuration-level."
        )
        return ReportSection(heading="Architecture and hygiene", body=body, bullets=tuple(bullets))

    def _risks(self, context, recs) -> list[str]:
        risks = [
            "All figures are AWS public list prices. Enterprise Discount Programs, private "
            "pricing and existing commitments are not reflected.",
            "Utilisation-based recommendations assume the entered figures represent a typical "
            "month. Validate against 30 days of CloudWatch data before acting.",
        ]
        ids = {r["id"] for r in recs}
        if any("spot" in i for i in ids):
            risks.append(
                "Spot capacity can be reclaimed with two minutes' notice. Only stateless, "
                "interruption-tolerant workloads should move."
            )
        if any("deep_archive" in i or "glacier" in i for i in ids):
            risks.append(
                "Archive storage classes carry minimum-duration charges and retrieval fees. Early "
                "deletion or unexpected reads can cost more than the storage saved."
            )
        if any("rightsize" in i or "memory" in i for i in ids):
            risks.append(
                "Rightsizing removes headroom. Confirm peak-hour behaviour, not just averages, "
                "before reducing any instance or memory allocation."
            )
        if any(r["category"] == "Purchasing" for r in recs):
            risks.append(
                "Commitments are contractual. Buy against a conservative baseline (~80% of steady "
                "usage) so a workload change does not strand the purchase."
            )
        return risks
