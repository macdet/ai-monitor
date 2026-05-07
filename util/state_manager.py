from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def update_system_state(snapshot: dict[str, Any]) -> str:
    """
    Updates system state based on collected metrics.
    Returns state classification: 'ok', 'warn', 'critical'
    """
    state = 'ok'
    
    # Example state logic
    if snapshot.get("gpu_temp") > 85:
        state = 'warn'
    if snapshot.get("vram_percent") > 90:
        state = 'critical'
    if snapshot.get("cpu_temp") > 95:
        state = 'critical'
    
    return state
