from __future__ import annotations

import unittest
from pathlib import Path

LAUNCHER = Path(__file__).parents[1] / "tools" / "affiliate-platform-tunnel.ps1"


class WindowsTunnelLauncherContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = LAUNCHER.read_text(encoding="utf-8")

    def test_launcher_is_present_and_uses_the_approved_forwards(self) -> None:
        self.assertTrue(LAUNCHER.is_file())
        for marker in (
            "$UiPort = 13000",
            "$ApiPort = 8000",
            "$ForwardUi",
            "$ForwardApi",
            "127.0.0.1`:3000",
            "127.0.0.1`:8000",
            "abedallahj@affiliate-server.local",
            "ExitOnForwardFailure=yes",
            "BatchMode=yes",
            "http://127.0.0.1:$UiPort/login",
            "http://127.0.0.1:$ApiPort/health",
        ):
            self.assertIn(marker, self.text)

    def test_launcher_has_reuse_conflict_close_and_shortcut_paths(self) -> None:
        for marker in (
            "Test-WorkingTunnel",
            "Get-NetTCPConnection",
            "Get-Process -Name ssh",
            "netstat -ano -p TCP",
            "-Close",
            "-InstallShortcut",
            "Affiliate Platform.lnk",
            "Stop-Process -Id $processId -Force",
        ):
            self.assertIn(marker, self.text)
        self.assertNotIn("StrictHostKeyChecking=no", self.text)
        self.assertNotIn("sudo", self.text.lower())


if __name__ == "__main__":
    unittest.main()
