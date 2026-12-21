"""Claude hook contract, including delivered command and installer ownership."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
decide = runpy.run_path(str(ROOT / "research-guard"))["decide"]
GRAPH = "mcp__codebase-memory-mcp__search_graph"


class GuardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / ".git").mkdir()
        (self.root / ".git/HEAD").write_text("ref: refs/heads/main")
        self.log = self.root / "session.jsonl"
        self.log.touch()
        self.base = dict(cwd=str(self.root), session_id="test", transcript_path=str(self.log))
        self.state = {}
        self.now = 0
        self.start()

    def start(self, prompt="继续"):
        return decide(dict(self.base, hook_event_name="UserPromptSubmit", prompt=prompt), self.state, self.now)

    def tool(self, name="Read", **args):
        self.now += 1
        return decide(dict(self.base, hook_event_name="PreToolUse", tool_name=name,
                           tool_input=args, tool_use_id=str(self.now)), self.state, self.now)

    def result(self, content="ok", error=False):
        self.append("user", dict(type="tool_result", tool_use_id=str(self.now),
                                 content=content, is_error=error))

    def append(self, role, item):
        with self.log.open("a", encoding="utf-8") as f:
            print(json.dumps(dict(type=role, message=dict(content=[item]))), file=f)

    def test_prompt_reset_and_discovery(self):
        self.assertIn("systematic-debugging", str(self.start("另一个bug")))
        self.assertIn("delivery-gate", str(self.start("代码评审")))
        self.assertIn("精确名称未命中", str(self.tool("ToolSearch", query="select:mcp__codebase-memory__search_graph")))
        self.result("No matching deferred tools found")
        self.tool("ToolSearch", query="search_graph")
        self.result("No matching deferred tools found")
        self.assertIsNone(self.tool("Grep", pattern="loadOrder"))
        self.start()
        self.assertIn("deny", str(self.tool("Grep", pattern="loadOrder")))
        self.assertIsNone(self.tool("Grep", pattern="loadOrder"))

    def test_disconnect(self):
        self.tool("mcp__codebase-memory-mcp__list_projects")
        self.result("Connection closed", True)
        self.assertIsNone(self.tool("Bash", command="grep -rn loadOrder ."))

    def test_tree_and_branch(self):
        self.tool(GRAPH, query="loadOrder")
        self.assertIsNone(self.tool("Bash", command="grep -rn loadOrder ."))
        (self.root / ".git/HEAD").write_text("ref: refs/heads/tenant")
        self.assertIn("deny", str(self.tool("Bash", command="grep -rn loadOrder .")))
        other = self.root / "second tree"
        other.mkdir()
        (other / ".git").write_text("gitdir: ../.git")
        self.start()
        self.tool(GRAPH, query="loadOrder")
        self.assertIn("deny", str(self.tool("Bash", command=f'cd "{other}" && rg loadOrder . | head -10')))

    def test_allow_literals_targeted_reads_and_compound_commands(self):
        (self.root / "file.py").touch()
        for cmd in ["grep -rn loadOrder file.py", "rg -F loadOrder .", "rg 'error message' .",
                    "grep -rn loadOrder --include=*.log .", "rg loadOrder .; echo done"]:
            self.assertIsNone(self.tool("Bash", command=cmd), cmd)
        self.assertIsNone(self.tool("Grep", pattern="getOrder", glob="*.json"))
        self.assertNotIn("deny", str(self.tool("Bash", command="rg loadOrder . | sort")))

    def test_progress_and_one_pause(self):
        self.tool(GRAPH)
        for n in range(2, 26):
            result = self.tool("Bash", command=f"grep -rn getOrder{n} .")
            if n in (8, 16):
                self.assertIn(f"{n} 次", str(result))
            elif n == 24:
                self.assertEqual(result["hookSpecificOutput"]["permissionDecision"], "deny")
            else:
                self.assertIsNone(result, n)
        self.assertEqual(self.state["blocks"], 1)

    def test_real_progress_resets_but_tool_text_does_not(self):
        for _ in range(7):
            self.tool()
        self.result("text: completed")
        self.append("assistant", dict(type="thinking", thinking="not visible"))
        self.assertIn("8 次", str(self.tool()))
        self.append("assistant", dict(type="text", text="已找到入口"))
        for i in range(7):
            self.assertIsNone(self.tool(offset=20 + i))
        self.assertIn("8 次", str(self.tool()))
        self.tool("Edit", file_path="test")
        self.assertEqual(self.state["streak"], 0)

    def test_time_wait_and_autonomous_mode(self):
        self.now += 181
        self.assertIn("简报", str(self.tool()))
        self.start()
        self.tool("Bash", command="./gradlew test")
        self.now += 600
        self.assertIsNone(self.tool())
        self.tool("AskUserQuestion")
        self.now += 600
        self.assertIsNone(self.tool())
        self.start("自主模式")
        for _ in range(25):
            self.assertIsNone(self.tool())

    def test_reuse_success_only_and_file_version(self):
        file = self.root / "source"
        file.write_text("before")
        args = dict(file_path=str(file), offset=4)
        self.tool(**args)
        self.result(error=True)
        self.assertIsNone(self.tool(**args))
        self.result()
        self.assertIsNone(self.tool(file_path=str(file), offset=8))
        self.assertIn("复用", str(self.tool(**args)))
        file.write_text("different")
        self.assertIsNone(self.tool(**args))
        self.assertEqual(self.state["repeats"], 1)

    def test_large_transcript_and_privacy(self):
        self.log.write_bytes(b"x" * 200000 + b"\n")
        self.start("private_msg")
        self.tool("Bash", command="grep -rn privateSymbol .")
        self.result("private_result")
        self.tool()
        self.assertNotIn("private", str(self.state))
        self.assertNotIn(str(self.root), str(self.state))
        self.assertEqual(self.state["offset"], self.log.stat().st_size)


class InstallerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.repo = home / "repo with spaces"
        self.settings = self.repo / ".claude/settings.json"
        self.settings.parent.mkdir(parents=True)
        self.env = dict(os.environ, HOME=str(home), USERPROFILE=str(home),
                        XDG_CONFIG_HOME=str(home / "config"), CLAUDE_PROJECT_DIR=str(self.repo))
        self.env.pop("AEK_RESEARCH_GUARD", None)

    def install(self, *args):
        subprocess.run([sys.executable, "-m", "installer", *args, str(self.repo)],
                       cwd=ROOT, env=self.env, check=True, stdout=subprocess.DEVNULL)

    def test_lifecycle(self):
        old = {"hooks": {"PreToolUse": [{"matcher": "Read", "hooks": []}],
                         "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "echo user"}]}]}}
        self.settings.write_text(json.dumps(old))
        self.install()
        self.install("--update")
        hooks = json.loads(self.settings.read_bytes())["hooks"]
        for name in ("UserPromptSubmit", "PreToolUse"):
            commands = [h["command"] for group in hooks[name] for h in group["hooks"]
                        if "research-guard" in h["command"]]
            self.assertEqual(len(commands), 1)
        if os.name == "posix":
            def run(raw, **env):
                return subprocess.run(["sh", "-c", commands[0]], input=raw, text=True,
                                      cwd=self.repo, env=dict(self.env, **env),
                                      check=True, capture_output=True).stdout
            raw = json.dumps(dict(hook_event_name="PreToolUse", session_id="one", cwd=str(self.repo),
                                  tool_name="Bash", tool_input={"command": "rg loadOrder ."}))
            self.assertEqual(run("invalid"), "")
            self.assertEqual(run(raw, AEK_RESEARCH_GUARD="off"), "")
            self.assertIn("deny", run(raw))
            self.assertEqual(run(raw), "")
            self.assertIn("deny", run(raw.replace('"one"', '"two"')))
        self.install("--uninstall")
        self.assertEqual(json.loads(self.settings.read_bytes()), old)
        self.assertFalse((self.repo / ".repo-memory-kit/bin/research-guard").exists())

    def test_foreign_script_never_enabled(self):
        target = self.repo / ".repo-memory-kit/bin/research-guard"
        target.parent.mkdir(parents=True)
        target.write_text("user script")
        self.install()
        self.assertNotIn("research-guard", self.settings.read_text())
        self.assertEqual(target.read_text(), "user script")


if __name__ == "__main__":
    unittest.main()
