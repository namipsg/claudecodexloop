import asyncio
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

try:
    from mcp import Client, StdioServerParameters
except ModuleNotFoundError as exc:
    if exc.name != "mcp":
        raise
    raise unittest.SkipTest("Install requirements-mcp.txt to run the MCP protocol tests.") from exc


PROJECT = Path(__file__).resolve().parents[1]
TOOLS = {
    "start_task", "get_task_status", "get_task_history", "post_supervisor_note",
    "begin_round", "submit_report", "get_pending_report", "review_report",
    "start_autonomous_run", "join_autonomous_run", "get_autonomous_run", "stop_autonomous_run",
}


class IntercomMCPTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="intercom-mcp-test-")
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        self.db = self.work / "shared state #1.sqlite3"
        self.workdirs = {agent: self.work / agent for agent in ("claude", "codex")}
        for directory in self.workdirs.values():
            directory.mkdir()

    def client(self, agent, mode="auto"):
        transport = StdioServerParameters(
            command=sys.executable,
            args=["-B", str(PROJECT / "intercom_mcp.py"), "--db", str(self.db), "--agent", agent],
            cwd=self.workdirs[agent],
        )
        return Client(transport, mode=mode)

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-B", str(PROJECT / "intercom.py"), "--db", str(self.db), *args],
            cwd=self.work, capture_output=True, text=True, encoding="utf-8", timeout=10,
        )

    async def call(self, client, name, task_id, *, error=None, **kwargs):
        result = await client.call_tool(name, {"task_id": task_id, **kwargs})
        if error:
            self.assertTrue(result.is_error, result)
            self.assertIn(error, " ".join(item.text for item in result.content))
            return None
        self.assertFalse(result.is_error, result.content)
        self.assertIsNotNone(result.structured_content)
        return result.structured_content

    async def test_discovery_schemas_resources_and_prompts(self):
        async with self.client("claude") as client:
            self.assertEqual(client.protocol_version, "2026-07-28")
            advertised = {tool.name: tool for tool in (await client.list_tools()).tools}
            self.assertEqual(set(advertised), TOOLS)
            self.assertTrue(all(tool.output_schema for tool in advertised.values()))
            self.assertTrue(advertised["get_task_status"].annotations.read_only_hint)
            claim = advertised["begin_round"]
            self.assertFalse(claim.annotations.read_only_hint)
            self.assertNotIn("agent", claim.input_schema["properties"])
            self.assertFalse(claim.input_schema["properties"]["bypass_supervision_note"]["default"])
            self.assertEqual(claim.input_schema["properties"]["round_number"]["minimum"], 1)

            resources = (await client.list_resources()).resources
            self.assertEqual([str(resource.uri) for resource in resources], ["intercom://workflow"])
            workflow = await client.read_resource(resources[0].uri)
            self.assertIn("operator", workflow.contents[0].text)
            self.assertIn("begin_round", workflow.contents[0].text)
            self.assertEqual({p.name for p in (await client.list_prompts()).prompts}, {
                "execute_round", "review_round",
            })
            prompt = await client.get_prompt("execute_round", {"task_id": "smoke"})
            self.assertIn('"smoke"', prompt.messages[0].content.text)
            self.assertIn("reportback", prompt.messages[0].content.text)
            await self.call(client, "get_task_status", "smoke", error="database_missing")
            self.assertFalse(self.db.exists())

    async def test_two_role_assignments_with_modern_and_legacy_clients(self):
        async with self.client("claude") as claude, self.client("codex", mode="legacy") as codex:
            self.assertTrue(codex.protocol_version.startswith("2025-"))
            for task, supervisor, executor, supervisor_id, executor_id in (
                ("release", claude, codex, "claude", "codex"),
                ("triage", codex, claude, "codex", "claude"),
            ):
                with self.subTest(task=task):
                    started = await self.call(
                        supervisor, "start_task", task, supervisor=supervisor_id,
                        executor=executor_id, brief="Create and verify the checklist.",
                    )
                    self.assertEqual(started["round"]["state"], "awaiting_note")
                    pending = await self.call(supervisor, "get_pending_report", task)
                    self.assertEqual(pending["code"], "no_reportback")
                    self.assertEqual(pending["message"], "No reportback to read.")
                    await self.call(
                        supervisor, "post_supervisor_note", task, round_number=1,
                        note="Verify the populated case.",
                    )
                    for number, note, decision, feedback in (
                        (1, "Verify the populated case.", "request-changes", "Verify the empty case."),
                        (2, "Verify the empty case.", "approve", "Both cases verified."),
                    ):
                        claimed = await self.call(executor, "begin_round", task, round_number=number)
                        self.assertEqual(claimed["round"]["note"], note)
                        report = f"Checked round {number}.\nVerification passed."
                        await self.call(
                            executor, "submit_report", task, round_number=number, report=report,
                        )
                        pending = await self.call(supervisor, "get_pending_report", task)
                        self.assertEqual(pending["round"]["report"], report)
                        reviewed = await self.call(
                            supervisor, "review_report", task, round_number=number,
                            decision=decision, feedback=feedback,
                        )
                        self.assertEqual(reviewed["reviewed_round"], number)

                    history = await self.call(supervisor, "get_task_history", task)
                    first, second = history["rounds"]
                    self.assertEqual((first["state"], second["state"]), ("changes_requested", "closed"))
                    self.assertEqual(first["feedback"], second["note"])
                    self.assertEqual((await self.call(
                        supervisor, "get_pending_report", task,
                    ))["code"], "no_reportback")

    async def test_bound_identity_and_one_time_bypass(self):
        async with self.client("claude") as claude, self.client("codex") as codex:
            await self.call(
                codex, "start_task", "urgent", supervisor="codex", executor="claude", brief="Verify it.",
            )
            spoofed = await codex.call_tool("begin_round", {
                "task_id": "urgent", "round_number": 1, "agent": "claude",
                "bypass_supervision_note": True,
            })
            self.assertTrue(spoofed.is_error)
            await self.call(codex, "begin_round", "urgent", round_number=1, error="wrong_role")
            await self.call(claude, "begin_round", "urgent", round_number=1, error="missing_note")
            for invalid in ({"round_number": 0}, {"round_number": 1, "bypass_supervision_note": "true"}):
                bad = await claude.call_tool("begin_round", {"task_id": "urgent", **invalid})
                self.assertTrue(bad.is_error)
            claim = await self.call(
                claude, "begin_round", "urgent", round_number=1, bypass_supervision_note=True,
            )
            self.assertTrue(claim["round"]["bypassed"])
            self.assertIsNone(claim["round"]["note"])
            await self.call(
                claude, "begin_round", "urgent", round_number=1, bypass_supervision_note=True,
                error="round_unavailable",
            )
            await self.call(claude, "submit_report", "urgent", round_number=1, report="Initial work done.")
            await self.call(
                codex, "review_report", "urgent", round_number=1,
                decision="request-changes", feedback="Verify a second case.",
            )
            claim = await self.call(claude, "begin_round", "urgent", round_number=2)
            self.assertFalse(claim["round"]["bypassed"])
            self.assertEqual(claim["round"]["note"], "Verify a second case.")
            await self.call(
                codex, "start_task", "fresh", supervisor="codex", executor="claude", brief="Another task.",
            )
            await self.call(claude, "begin_round", "fresh", round_number=1, error="missing_note")
            fresh = await self.call(claude, "get_task_status", "fresh")
            self.assertEqual(fresh["round"]["state"], "awaiting_note")
            self.assertFalse(fresh["round"]["bypassed"])

    async def test_cli_database_interop_and_concurrent_report_submission(self):
        created = self.cli(
            "start", "mixed", "--supervisor", "claude", "--executor", "codex",
            "--text", "Read and write the same task through both interfaces.",
        )
        self.assertEqual(created.returncode, 0, created.stderr)
        async with self.client("claude") as claude, self.client("codex") as codex:
            self.assertEqual(
                await self.call(claude, "get_task_status", "mixed"),
                json.loads(created.stdout),
            )
            await self.call(
                claude, "start_task", "mixed", supervisor="codex", executor="claude",
                brief="Replace the assignments.", error="task_exists",
            )
            await self.call(
                claude, "post_supervisor_note", "mixed", round_number=1, note="Prepare a report.",
            )
            claimed = self.cli("begin", "mixed", "--agent", "codex", "--round", "1")
            self.assertEqual(claimed.returncode, 0, claimed.stderr)
            mcp_result, cli_result = await asyncio.gather(
                codex.call_tool("submit_report", {
                    "task_id": "mixed", "round_number": 1, "report": "From MCP.",
                }),
                asyncio.to_thread(
                    self.cli, "report", "mixed", "--agent", "codex", "--round", "1",
                    "--text", "From the CLI.",
                ),
            )
            self.assertEqual(sum((not mcp_result.is_error, cli_result.returncode == 0)), 1)
            pending = self.cli("pending-report", "mixed", "--agent", "claude")
            self.assertEqual(pending.returncode, 0, pending.stderr)
            report = "From the CLI." if mcp_result.is_error else "From MCP."
            self.assertEqual(json.loads(pending.stdout)["round"]["report"], report)
            await self.call(
                claude, "review_report", "mixed", round_number=1,
                decision="request-changes", feedback="Do another pass.",
            )
            stale = self.cli(
                "review", "mixed", "--agent", "claude", "--round", "1", "--decision",
                "approve", "--text", "Delayed approval.",
            )
            self.assertEqual(stale.returncode, 1)
            self.assertEqual(json.loads(stale.stderr)["code"], "stale_round")
            current = await self.call(codex, "get_task_status", "mixed")
            self.assertEqual(current["round"]["number"], 2)
            self.assertEqual(current["round"]["note"], "Do another pass.")

    async def test_autonomous_tools_save_limits_and_stop_a_configured_run(self):
        from intercom_mcp import create_server

        async with Client(create_server(self.db, "claude")) as client:
            await self.call(
                client, "start_task", "automatic", supervisor="codex", executor="claude", brief="Verify the file.",
            )
            with patch("intercom_mcp.launch_coordinator", return_value=12345) as launch:
                configured = await self.call(
                    client, "start_autonomous_run", "automatic", project_path=str(self.work),
                    milestone="The expected file matches.", max_seconds=60, max_rounds=2,
                )
                launch.assert_called_once_with(self.db, "automatic", configured["id"])
            self.assertEqual(configured["state"], "configured")
            self.assertEqual(configured["max_rounds"], 2)
            self.assertEqual(configured["claude_transport"], "desktop")
            joined = await self.call(client, "join_autonomous_run", "automatic", run_id=configured["id"])
            self.assertEqual(joined["id"], configured["id"])
            stopped = await self.call(client, "stop_autonomous_run", "automatic")
            self.assertEqual(stopped["state"], "stopped")
            current = await self.call(client, "get_autonomous_run", "automatic")
            self.assertEqual(current["reason"], "operator_stop")

    async def test_hourly_defaults_exact_join_and_unscoped_write_rejection(self):
        from intercom_mcp import create_server
        async with Client(create_server(self.db, "claude")) as client:
            await self.call(client, "start_task", "pinned", supervisor="claude", executor="codex", brief="Verify output.")
            with patch("intercom_mcp.launch_coordinator", return_value=12345):
                first = await self.call(client, "start_autonomous_run", "pinned", project_path=str(self.work), milestone="Verified")
            self.assertEqual((first["max_seconds"], first["turn_timeout_seconds"], first["join_timeout_seconds"]), (3600, 3600, 3600))
            await self.call(client, "post_supervisor_note", "pinned", round_number=1, note="Unscoped", error="run_context_required")
            joined = await self.call(client, "join_autonomous_run", "pinned", run_id=first["id"])
            self.assertEqual(joined["task_snapshot"]["round"]["state"], "awaiting_note")
            self.assertIn("Wait", joined["next_action"])
            await self.call(client, "stop_autonomous_run", "pinned", run_id=first["id"])
            with patch("intercom_mcp.launch_coordinator", return_value=12345):
                second = await self.call(client, "start_autonomous_run", "pinned", project_path=str(self.work), milestone="Verified")
            await self.call(client, "join_autonomous_run", "pinned", run_id=first["id"], error="run_finished")
            pinned = await self.call(client, "get_autonomous_run", "pinned", run_id=second["id"])
            self.assertIsNone(pinned["claude_session"])
            self.assertEqual(pinned["dispatches"], [])
            await self.call(client, "stop_autonomous_run", "pinned", run_id=second["id"])
