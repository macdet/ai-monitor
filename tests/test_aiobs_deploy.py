#!/usr/bin/env python3
"""Tests für die systemd-Deployment-Dateien (Service + Timer).

Stellen sicher, dass die vorbereiteten Units die Vereinbarungen aus dem
Review (P1-2) einhalten: oneshot-Ausführung, Overlap-Schutz per flock,
Minuten-Intervall, kein [Install] am Service.
"""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEPLOY_DIR = REPO_ROOT / "deploy" / "systemd"
SERVICE_FILE = DEPLOY_DIR / "aiobs-collect.service"
TIMER_FILE = DEPLOY_DIR / "aiobs-collect.timer"


def _unit_text(path: Path) -> str:
    assert path.is_file(), f"Fehlt: {path}"
    return path.read_text(encoding="utf-8")


class TestCollectService:
    def test_service_is_oneshot_with_flock_overlap_guard(self):
        text = _unit_text(SERVICE_FILE)
        assert "Type=oneshot" in text
        # Overlap-Schutz: flock -n bricht ab, wenn ein Lauf noch aktiv ist.
        # Lock liegt im User-Runtime-Verzeichnis (%t = /run/user/<uid>).
        assert "flock -n %t/aiobs-collect.lock" in text
        assert "TimeoutStartSec=" in text

    def test_service_runs_cli_collect_from_repo(self):
        text = _unit_text(SERVICE_FILE)
        assert ".venv/bin/python -m src.cli.main collect" in text
        assert f"WorkingDirectory={REPO_ROOT}" in text

    def test_service_has_no_install_section(self):
        """Der Service wird ausschließlich per Timer gestartet; ein
        [Install]-Abschnitt mit Enabled=true wäre irreführend."""
        section_headers = [line.strip() for line in
                           _unit_text(SERVICE_FILE).splitlines()
                           if line.startswith("[")]
        assert "[Install]" not in section_headers


class TestCollectTimer:
    def test_timer_runs_every_minute(self):
        text = _unit_text(TIMER_FILE)
        assert "OnUnitActiveSec=1min" in text
        assert "OnBootSec=" in text
        assert "Unit=aiobs-collect.service" in text

    def test_timer_installs_into_timers_target(self):
        text = _unit_text(TIMER_FILE)
        assert "WantedBy=timers.target" in text