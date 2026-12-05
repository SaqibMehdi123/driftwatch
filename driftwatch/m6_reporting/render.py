"""Report rendering (M6): Markdown output for humans, JSON for machines."""

from __future__ import annotations

from ..domain.types import iso


def render_markdown(payload: dict) -> str:
    """Drift report payload -> Markdown report."""
    skill = payload.get("skill", {})
    run = payload.get("run", {})
    worst = payload.get("worst", {}) or {}
    lines: list[str] = []
    lines.append(f"# Drift Report: {skill.get('name', 'unknown skill')}")
    lines.append("")
    lines.append(f"- **Verdict:** {payload.get('verdict', 'none').upper()}")
    lines.append(f"- **Significant:** {'yes' if payload.get('significant') else 'no'}")
    lines.append(f"- **Strikes:** {payload.get('strikes', 0)}")
    if worst.get("dimension"):
        lines.append(
            f"- **Worst dimension:** {worst.get('dimension')} "
            f"({worst.get('drop_points', 0)} points)"
        )
    lines.append(f"- **Model:** {run.get('model_id', '')}")
    lines.append(f"- **Run:** {run.get('id', '')} ({run.get('kind', '')})")
    lines.append(f"- **Generated:** {iso(payload.get('generated_at'))}")
    lines.append("")
    lines.append("## Dimension scores")
    lines.append("")
    lines.append("| Dimension | Baseline | Current | Delta |")
    lines.append("|---|---|---|---|")
    for dim, d in (payload.get("dimensions") or {}).items():
        lines.append(
            f"| {dim} | {d.get('baseline')} | {d.get('current')} | {d.get('delta')} |"
        )
    lines.append("")
    failing = payload.get("failing_cases") or []
    if failing:
        lines.append("## Failing cases")
        lines.append("")
        for c in failing:
            flag = " (flake suspected)" if c.get("flake_suspected") else ""
            lines.append(f"- `{c['case_id']}`{flag}")
        lines.append("")
    else:
        lines.append("All cases passed.")
        lines.append("")
    lines.append(f"Signature: `{payload.get('signature', '')[:16]}...`")
    return "\n".join(lines) + "\n"
