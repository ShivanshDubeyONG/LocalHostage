from localhostage.models import Finding


def format_finding(f: Finding) -> str:
    lines = [f"[{f.severity.value.upper()}] {f.check_id}: {f.title} (confidence: {f.confidence.value})"]
    lines.append(f"  {f.summary}")
    for e in f.evidence:
        ref = f" ({e.ref})" if e.ref else ""
        lines.append(f"  - {e.kind}, {e.side}: {e.detail}{ref}")
    if f.suggested_fix:
        lines.append(f"  Fix: {f.suggested_fix}")
    return "\n".join(lines)


def format_findings(findings: list[Finding]) -> str:
    if not findings:
        return "No findings."
    ordered = sorted(findings, key=lambda f: f.sort_key())
    count = f"{len(ordered)} finding" + ("" if len(ordered) == 1 else "s")
    return "\n\n".join([count + "."] + [format_finding(f) for f in ordered])
