from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def query_proxmox_vms() -> list[dict[str, Any]]:
    """
    Queries Proxmox VMs via API and returns CPU usage information.
    """
    try:
        # Placeholder for actual API implementation
        # In a real system, this would authenticate with Proxmox API
        # and fetch VM statistics
        return [
            {
                "name": "VM1",
                "cpu": 75,
                "memory": 80,
                "state": "running"
            },
            {
                "name": "VM2",
                "cpu": 45,
                "memory": 30,
                "state": "running"
            }
        ]
    except Exception:
        logger.exception("Failed to query Proxmox VMs")
        return []


def manage_proxmox_vms(vms: list[dict[str, Any]]) -> None:
    """
    Manages Proxmox VMs by checking CPU usage and taking action.
    """
    for vm in vms:
        if vm.get("cpu") > 80:
            logger.warning(f"⚠️ Warnung: VM {vm.get('name', 'unknown')} CPU usage is {vm.get('cpu', 0)}% (threshold: 80%)")
            # Add VM management action here
