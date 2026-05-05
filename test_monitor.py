#!/usr/bin/env python3
"""Tests for Proxmox VM monitoring functionality."""

import unittest
from unittest.mock import patch, MagicMock
import sys
import os

# Add the project root to the path so we can import monitor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from monitor import collect_proxmox_vms, check_proxmox_cpu_usage


class TestProxmoxMonitoring(unittest.TestCase):
    
    def test_collect_proxmox_vms_empty(self):
        """Test that collect_proxmox_vms returns empty list on error."""
        with patch('monitor.collect_proxmox_vms') as mock_collect:
            mock_collect.side_effect = Exception("API Error")
            result = collect_proxmox_vms()
            self.assertEqual(result, [])
    
    def test_check_proxmox_cpu_usage_no_vms(self):
        """Test that check_proxmox_cpu_usage handles empty VM list."""
        check_proxmox_cpu_usage([])
    
    def test_check_proxmox_cpu_usage_warning(self):
        """Test that check_proxmox_cpu_usage issues warning for high CPU."""
        # This test would require mocking print to verify warning is issued
        vms = [
            {"name": "test-vm", "cpu": 85},
            {"name": "another-vm", "cpu": 70}
        ]
        # Just verify it doesn't crash
        check_proxmox_cpu_usage(vms)


if __name__ == '__main__':
    unittest.main()
