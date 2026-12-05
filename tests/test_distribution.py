import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from intercom_setup import configuration_files, default_state_directory, environment_python, write_configuration
from scripts.check_release import audit_tracked_files


class DistributionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="intercom-distribution-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / "clone with spaces #1"
        self.root.mkdir()
        (self.root / "setup").mkdir()
        for name in ("AGENTS.md", "CLAUDE.md"):
            (self.root / "setup" / name).write_text("Operator-enabled tasks only.\n")
        self.state = self.root.parent / "private state $literal"

    def test_both_client_configurations_use_identical_database_and_fixed_identity(self):
        files = configuration_files(self.root, self.state)
        codex = tomllib.loads(files["mcp.codex.toml"])["mcp_servers"]["intercom"]
        claude = json.loads(files["mcp.claude.json"])["mcpServers"]["intercom"]
        self.assertEqual(codex["command"], claude["command"])
        self.assertEqual(codex["args"][:-1], claude["args"][:-1])
        self.assertEqual(codex["args"][-1], "codex")
        self.assertEqual(claude["args"][-1], "claude")
        self.assertEqual(codex["args"][codex["args"].index("--db") + 1], str(self.state / "intercom.sqlite3"))
        self.assertIn(".venv-mcp", codex["command"])
        self.assertEqual(codex["command"], str(environment_python(self.root)))

    def test_generation_is_private_and_does_not_create_database_or_global_config(self):
        result = write_configuration(self.root, self.state)
        self.assertTrue(self.state.is_dir())
        self.assertFalse(Path(result["database"]).exists())
        self.assertFalse((self.root / ".claude.json").exists())
        self.assertFalse((self.root / ".codex").exists())
        files = list((self.root / "local").iterdir())
        self.assertEqual(len(files), 6)
        for path in files:
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertIn(str(self.state), (self.root / "local/AGENTS.intercom.md").read_text())

    def test_generated_shell_preserves_special_path_characters(self):
        write_configuration(self.root, self.state)
        shell = shutil.which("sh")
        result = subprocess.run([shell, "-c", '. "$1"; printf "%s\\n%s\\n" "$INTERCOM_ROOT" "$INTERCOM_DB"',
                                 "sh", str(self.root / "local/env.sh")], capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout.splitlines(), [str(self.root), str(self.state / "intercom.sqlite3")])

    def test_default_macos_state_is_separate_from_clone(self):
        home = self.root.parent / "tester"
        self.assertEqual(default_state_directory(home, "darwin"), home / "Library/Application Support/Intercom")
        self.assertNotEqual(default_state_directory(home, "darwin"), self.root)

    def test_release_audit_rejects_tracked_operator_database(self):
        subprocess.run(["git", "init", "-b", "main"], cwd=self.root, capture_output=True, check=True)
        (self.root / "operator.sqlite3").write_bytes(b"fixture operator state")
        subprocess.run(["git", "add", "operator.sqlite3"], cwd=self.root, check=True)
        audit = audit_tracked_files(self.root)
        self.assertEqual(audit["tracked_files"], 1)
        self.assertTrue(any("Operator/generated state" in error for error in audit["errors"]))

    def test_release_audit_rejects_private_machine_paths(self):
        subprocess.run(["git", "init", "-b", "main"], cwd=self.root, capture_output=True, check=True)
        (self.root / "config.txt").write_text(str(Path("/") / "Users" / "tester" / "private-config"))
        subprocess.run(["git", "add", "config.txt"], cwd=self.root, check=True)
        self.assertTrue(any("Machine-specific private path" in error for error in audit_tracked_files(self.root)["errors"]))


if __name__ == "__main__":
    unittest.main()
