import json
import os


def _load_secret(name: str) -> str:
    """Load a secret from env vars first, then Streamlit secrets if available."""
    value = os.environ.get(name)
    if value:
        return value.strip()

    try:
        import streamlit as st

        secret_value = st.secrets.get(name)
        if secret_value:
            return str(secret_value).strip()
    except Exception:
        # Streamlit secrets are optional; env vars may still be used.
        pass

    return ""


def _resolve_gemini_model(genai_module) -> str:
    """Pick a Gemini model that supports generateContent.

    Priority:
    1) User-configured model (if valid)
    2) Known stable fallbacks
    3) First available model from list_models supporting generateContent
    """
    configured = _load_secret("GEMINI_MODEL") or ""
    preferred = [
        configured,
        "gemini-1.5-flash",
        "gemini-2.0-flash",
        "gemini-1.5-pro-latest",
    ]
    preferred = [m for m in preferred if m]

    # Normalize names from API to plain model IDs (strip models/ prefix).
    available = {}
    try:
        for m in genai_module.list_models():
            methods = getattr(m, "supported_generation_methods", []) or []
            if "generateContent" not in methods:
                continue
            raw_name = getattr(m, "name", "") or ""
            clean_name = raw_name.replace("models/", "")
            if clean_name:
                available[clean_name] = True
    except Exception:
        # If list_models fails, we'll still try preferred list below.
        pass

    for model_name in preferred:
        if available.get(model_name):
            return model_name

    if available:
        # Deterministic pick for reproducibility.
        return sorted(available.keys())[0]

    # Last resort if API does not allow listing models.
    return "gemini-1.5-flash"


def _gemini_model_candidates(genai_module) -> list[str]:
    configured = _load_secret("GEMINI_MODEL") or ""
    resolved = _resolve_gemini_model(genai_module)
    candidates = [
        configured,
        resolved,
        "gemini-1.5-flash",
        "gemini-2.0-flash",
        "gemini-1.5-pro-latest",
    ]

    unique = []
    seen = set()
    for name in candidates:
        if name and name not in seen:
            seen.add(name)
            unique.append(name)
    return unique


def get_ai_provider_label() -> str:
    """Return the active AI provider label based on configured keys."""
    if _load_secret("GEMINI_API_KEY"):
        return _load_secret("GEMINI_MODEL") or "Gemini (auto model)"
    if _load_secret("ANTHROPIC_API_KEY"):
        return "Claude claude-sonnet-4-6"
    return "No AI key configured"


def get_ai_analysis(report_dict: dict, recommendations: list) -> str:
    recs_summary = [
        {'service': r.service, 'action': r.action,
         'monthly_savings': r.monthly_savings, 'effort': r.effort}
        for r in recommendations[:10]
    ]
    cost_summary = {
        'total_monthly_cost': report_dict['total_monthly_cost'],
        'total_annual_cost': report_dict['total_annual_cost'],
        'services': {
            name: {
                'monthly_cost': data['monthly_cost'],
                'percent_of_total': data['percent_of_total'],
                'savings_levers': data['savings_levers']
            }
            for name, data in report_dict['services'].items()
        },
        'top_recommendations': recs_summary
    }
    prompt = f'''You are an AWS FinOps expert.
Analyze the following AWS cost report and provide a structured analysis.

Cost Report:
{json.dumps(cost_summary, indent=2)}

Respond in exactly 3 paragraphs with these headings:
**Cost Drivers:** Explain what is driving the most cost, with specific dollar amounts and percentages.
**Immediate Actions:** List the top 3 changes the team should make this week, with exact expected dollar savings.
**Long-Term Recommendations:** Suggest 2-3 architectural changes to reduce costs over the next 6-12 months.

Keep the total response under 250 words. Use plain English, no jargon.'''

    gemini_api_key = _load_secret("GEMINI_API_KEY")
    anthropic_api_key = _load_secret("ANTHROPIC_API_KEY")

    try:
        if gemini_api_key:
            try:
                import google.generativeai as genai
            except Exception:
                return (
                    "AI analysis unavailable: Gemini SDK not installed. "
                    "Install package 'google-generativeai' and retry."
                )

            genai.configure(api_key=gemini_api_key)
            response = None
            last_error = None
            for model_name in _gemini_model_candidates(genai):
                try:
                    model = genai.GenerativeModel(model_name)
                    response = model.generate_content(prompt)
                    break
                except Exception as model_err:
                    last_error = model_err
                    err_text = str(model_err).lower()
                    if "not found" in err_text or "not supported" in err_text or "404" in err_text:
                        continue
                    raise

            if response is None and last_error is not None:
                raise last_error

            text = getattr(response, "text", None)
            if text:
                return text

            # Fallback parsing for SDK response formats that don't expose .text.
            candidates = getattr(response, "candidates", None) or []
            if candidates:
                first = candidates[0]
                content = getattr(first, "content", None)
                parts = getattr(content, "parts", None) or []
                chunks = [getattr(p, "text", "") for p in parts if getattr(p, "text", "")]
                if chunks:
                    return "\n".join(chunks)

            return "AI analysis unavailable: Gemini returned an empty response."

        if anthropic_api_key:
            import anthropic

            client = anthropic.Anthropic(api_key=anthropic_api_key)
            message = client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=600,
                messages=[{"role": "user", "content": prompt}],
            )
            return message.content[0].text

        return (
            "AI analysis unavailable: no API key found. Configure GEMINI_API_KEY "
            "or ANTHROPIC_API_KEY in environment variables or Streamlit secrets."
        )
    except Exception as e:
        return f"AI analysis unavailable: {str(e)}"
