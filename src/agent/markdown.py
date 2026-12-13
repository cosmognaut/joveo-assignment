from __future__ import annotations

from typing import Any

from .schemas import ComputedStats, MarketBrief


def _resolve_confidence(basis: str, stats: ComputedStats | None) -> str:
    if stats is None:
        return "Low"
    return stats.pay_confidence if basis == "pay" else stats.volume_confidence


def _format_salary_band(stats: ComputedStats | None) -> str:
    if stats is None or stats.median is None:
        return "Not disclosed (insufficient salary data)"
    currency = stats.target_currency
    if stats.p25 is not None and stats.p75 is not None:
        return f"{stats.p25:,.0f}-{stats.p75:,.0f} {currency}"
    return f"{stats.median:,.0f} {currency}"


def build_brief_json(
    brief: MarketBrief,
    stats: ComputedStats | None = None,
    run_notes: list[str] | None = None,
) -> dict[str, Any]:
    """
    Combine pure LLM MarketBrief judgment with deterministic ComputedStats and run_notes
    for exported JSON deliverables (see Decision #7).
    """
    return {
        "role": brief.role,
        "location": brief.location,
        "summary": brief.summary,
        "hiring_outlook": brief.hiring_outlook,
        "hiring_outlook_reason": brief.hiring_outlook_reason,
        "insights": [
            {
                "claim": insight.claim,
                "basis": insight.basis,
                "confidence": _resolve_confidence(insight.basis, stats),
                "evidence_count": insight.evidence_count,
            }
            for insight in brief.insights
        ],
        "recommendations": {
            "suggested_job_title": brief.recommended_job_title,
            "salary_band": _format_salary_band(stats),
            "top_skills": [s.name for s in stats.top_skills[:8]] if stats else [],
            "recommended_channels": [p.name for p in stats.publishers[:3]] if stats else [],
            "top_benefits": [b.name for b in stats.top_benefits[:5]] if stats else [],
        },
        "run_notes": list(run_notes or []),
    }


def render_markdown(
    brief: MarketBrief,
    stats: ComputedStats | None = None,
    run_notes: list[str] | None = None,
) -> str:
    lines: list[str] = []
    lines.append(f"# Talent Market Brief - {brief.role}")
    lines.append("")
    lines.append(f"**Location:** {brief.location}  ")
    lines.append(f"**Hiring outlook:** {brief.hiring_outlook} - {brief.hiring_outlook_reason}")
    lines.append("")
    lines.append(brief.summary)
    lines.append("")

    if brief.insights:
        lines.append("## Key Insights")
        for insight in brief.insights:
            conf = _resolve_confidence(insight.basis, stats)
            lines.append(f"- {insight.claim} _({conf}, n={insight.evidence_count})_")
        lines.append("")

    lines.append("## Recommendations")
    lines.append(f"- **Suggested title:** {brief.recommended_job_title}")
    lines.append(f"- **Salary band:** {_format_salary_band(stats)}")
    if stats and stats.top_skills:
        lines.append(f"- **Top skills:** {', '.join(s.name for s in stats.top_skills[:8])}")
    if stats and stats.publishers:
        lines.append(f"- **Recommended channels:** {', '.join(p.name for p in stats.publishers[:3])}")
    if stats and stats.top_benefits:
        lines.append(f"- **Common benefits:** {', '.join(b.name for b in stats.top_benefits[:5])}")
    lines.append("")

    if stats:
        lines.append("## Verified Stats")
        lines.append(f"- Postings fetched: {stats.total_fetched}")
        lines.append(f"- Relevant postings: {stats.relevant_count} ({stats.volume_confidence} confidence)")
        lines.append(
            f"- Salary disclosure rate: {stats.disclosure_rate * 100:.1f}% ({stats.pay_confidence} confidence)"
        )
        if stats.median is None:
            lines.append("- Median salary: Not disclosed")
        else:
            band = _format_salary_band(stats)
            suffix = f" (middle 50%: {band})" if stats.p25 is not None and stats.p75 is not None else ""
            lines.append(f"- Median salary: {stats.median:,.0f} {stats.target_currency}{suffix}")
        rec = stats.recency
        lines.append(
            f"- Recency: 0-7d: {rec.days_0_7} | 8-14d: {rec.days_8_14} | 15-30d: {rec.days_15_30} | 30d+: {rec.older_than_30d} | unknown: {rec.unknown}"
        )
        lines.append("")

    if run_notes:
        lines.append("## Run Notes")
        for note in run_notes:
            lines.append(f"- {note}")
        lines.append("")

    return "\n".join(lines).strip() + "\n"
