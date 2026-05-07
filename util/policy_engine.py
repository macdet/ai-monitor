from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def check_policies(snapshot: dict[str, Any]) -> list[str]:
    """
    Checks if any policy thresholds are exceeded.
    Returns list of policy violations.
    """
    violations = []
    
    # Example policy: GPU temperature above 85°C
    if snapshot.get("gpu_temp") > 85:
        violations.append("GPU temperature exceeds threshold")
    
    # Example policy: VRAM usage above 90%
    if snapshot.get("vram_percent") > 90:
        violations.append("VRAM usage exceeds threshold")
    
    # Example policy: CPU temperature above 95°C
    if snapshot.get("cpu_temp") > 95:
        violations.append("CPU temperature exceeds threshold")
    
    return violations
