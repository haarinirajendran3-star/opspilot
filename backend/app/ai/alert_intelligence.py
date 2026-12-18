"""Deterministic, explainable alert and service-health intelligence helpers."""
from __future__ import annotations

import math
import re
from datetime import datetime, timezone

TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokens(value: str) -> set[str]:
    return {t for t in TOKEN_RE.findall(value.lower()) if len(t) > 2}


def similarity(left: str, right: str) -> float:
    a, b = tokens(left), tokens(right)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def anomaly_score(current_count: int, historical_counts: list[int]) -> dict:
    """Compare a recent bucket with historical buckets; require minimum evidence."""
    if len(historical_counts) < 4:
        return {"status": "insufficient_data", "score": None, "baseline": None,
                "current_count": current_count, "reason": "At least four historical buckets are required."}
    mean = sum(historical_counts) / len(historical_counts)
    variance = sum((x - mean) ** 2 for x in historical_counts) / len(historical_counts)
    std = math.sqrt(variance)
    z_score = (current_count - mean) / (std if std > 0 else max(mean ** 0.5, 1.0))
    ratio = current_count / max(mean, 1.0)
    anomalous = current_count >= 5 and (z_score >= 3.0 or ratio >= 3.0)
    return {"status": "anomaly" if anomalous else "normal", "score": round(max(z_score, 0), 3),
            "baseline": round(mean, 2), "current_count": current_count,
            "increase_ratio": round(ratio, 2),
            "reason": "Recent log volume materially exceeds its historical baseline." if anomalous
                      else "Recent log volume is within the observed baseline."}


def health_score(total_logs: int, error_logs: int, active_incidents: int) -> dict:
    if total_logs == 0 and active_incidents == 0:
        return {"score": None, "status": "no_data", "error_rate": None,
                "explanation": "No recent logs or active incidents are available."}
    error_rate = error_logs / total_logs if total_logs else 0.0
    score = max(0, min(100, round(100 - error_rate * 100 - min(active_incidents, 5) * 8)))
    status = "healthy" if score >= 90 else "degraded" if score >= 70 else "unhealthy"
    return {"score": score, "status": status, "error_rate": round(error_rate, 4),
            "total_logs": total_logs, "error_logs": error_logs,
            "active_incidents": active_incidents,
            "explanation": "Score is a heuristic from recent error-log ratio and active incident count; it is not an SLO."}


def severity_recommendation(severity: str, error_rate: float, active_incidents: int) -> dict:
    if error_rate >= 0.25 or active_incidents >= 3:
        suggested = "sev1"
    elif error_rate >= 0.10 or active_incidents >= 2:
        suggested = "sev2"
    elif error_rate >= 0.03 or active_incidents >= 1:
        suggested = "sev3"
    else:
        suggested = "sev4"
    rank = {"sev1": 1, "sev2": 2, "sev3": 3, "sev4": 4}
    return {"current_severity": severity, "recommended_severity": suggested,
            "change_recommended": rank.get(suggested, 4) < rank.get(severity, 4),
            "reason": f"Based on {error_rate:.1%} error-log ratio and {active_incidents} active related incident(s)."}
