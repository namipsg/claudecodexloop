from pathlib import Path
import plistlib
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import intercom_service as service
from intercom_store import IntercomError


class VisualizerServiceTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="intercom-service-")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.db = self.home / "shared data.sqlite3"
        self.loaded = False
        self.commands = []
        self.platform = patch.object(service.sys, "platform", "darwin")
        self.platform.start()
        self.addCleanup(self.platform.stop)
        self.runner = patch.object(service, "_launchctl", self.launchctl)
        self.runner.start()
        self.addCleanup(self.runner.stop)

    def launchctl(self, *args, check=True):
        self.commands.append(args)
        if args[0] == "print":
            return subprocess.CompletedProcess(args, 0 if self.loaded else 113,
                                               "state = running\n pid = 1234\n" if self.loaded else "", "")
        if args[0] == "bootstrap":
            self.loaded = True
        if args[0] == "bootout":
            self.loaded = False
        return subprocess.CompletedProcess(args, 0, "", "")

    def test_persistent_configuration_uses_absolute_argument_paths(self):
        config = service.launch_agent_config(self.db, home=self.home)
        self.assertTrue(config["RunAtLoad"])
        self.assertTrue(config["KeepAlive"])
        self.assertEqual(config["ProcessType"], "Background")
        self.assertEqual(config["ProgramArguments"][-3:], ["visualize", "--port", "8765"])
        self.assertIn(str(self.db.resolve()), config["ProgramArguments"])
        self.assertNotIn("--open", config["ProgramArguments"])
        self.assertTrue(Path(config["ProgramArguments"][0]).is_absolute())
        self.assertEqual(config["WorkingDirectory"], str(service.PROJECT))
        for port in (0, 65536):
            with self.assertRaises(IntercomError):
                service.launch_agent_config(self.db, port, home=self.home)

    def test_install_status_idempotency_and_uninstall(self):
        installed = service.manage_service(self.db, "install", home=self.home)
        path = Path(installed["plist"])
        self.assertTrue(installed["installed"])
        self.assertTrue(installed["loaded"])
        self.assertEqual(installed["pid"], 1234)
        self.assertEqual(plistlib.loads(path.read_bytes())["Label"], service.LABEL)
        self.assertTrue((self.home / "Library/Logs/IntercomVisualizer").is_dir())
        service.manage_service(self.db, "install", home=self.home)
        self.assertEqual(sum(command[0] == "bootstrap" for command in self.commands), 1)
        removed = service.manage_service(self.db, "uninstall", home=self.home)
        self.assertFalse(removed["installed"])
        self.assertFalse(self.loaded)
        self.assertFalse(path.exists())
        self.assertFalse(service.manage_service(self.db, "status", home=self.home)["loaded"])

    def test_unrelated_service_file_is_preserved(self):
        path = self.home / "Library/LaunchAgents" / f"{service.LABEL}.plist"
        path.parent.mkdir(parents=True)
        original = plistlib.dumps({"Label": service.LABEL, "ProgramArguments": ["/another/program"]})
        path.write_bytes(original)
        with self.assertRaises(IntercomError) as error:
            service.manage_service(self.db, "install", home=self.home)
        self.assertEqual(error.exception.code, "unmanaged_service")
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(self.commands, [])

    def test_failed_upgrade_restores_previous_configuration(self):
        installed = service.manage_service(self.db, "install", home=self.home)
        path = Path(installed["plist"])
        original = path.read_bytes()
        previous_runner = self.launchctl
        attempts = 0

        def failed_bootstrap(*args, check=True):
            nonlocal attempts
            if args[0] == "bootstrap":
                attempts += 1
                if attempts == 1:
                    raise IntercomError("service_command_failed", "Fixture bootstrap failure.")
            return previous_runner(*args, check=check)

        with patch.object(service, "_launchctl", failed_bootstrap):
            with self.assertRaises(IntercomError):
                service.manage_service(self.db, "install", port=8766, home=self.home)
        self.assertEqual(path.read_bytes(), original)
        self.assertTrue(self.loaded)


if __name__ == "__main__":
    unittest.main()
