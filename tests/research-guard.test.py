"""Claude hook contract, including delivered command and installer ownership."""
import json
import os
import re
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

    def test_discovery_and_overview_do_not_replace_symbol_queries(self):
        self.tool("ToolSearch", query="search_graph")
        self.result()
        self.tool("mcp__codebase-memory-mcp__list_projects")
        self.result()
        self.tool("mcp__codebase-memory-mcp__get_architecture")
        self.result()
        hint = str(self.tool("Grep", pattern="getDataBaseInfoV2"))
        self.assertEqual(self.state["graphs"], 0)
        self.assertIn("deny", hint)
        self.assertIn("list_projects", hint)
        self.tool(GRAPH, name_pattern="getDataBaseInfoV2")
        self.assertEqual(self.state["graphs"], 1)
        self.assertIsNone(self.tool("Grep", pattern="getDataBaseInfoV2"))

    def test_combined_structural_retry(self):
        (self.root / "backend").mkdir()
        query = 'grep -rn "getDataBaseInfoV2" backend --include=*.java | head'
        batch = ('grep -rn "getDataBaseInfoV2" backend/impl/*.java | head -5; '
                 'echo "---"; ' + query)
        self.assertIn("deny", str(self.tool("Bash", command=query + " -10")))
        self.assertIn("deny", str(self.tool("Bash", command=batch)))
        self.tool(GRAPH, name_pattern="getDataBaseInfoV2")
        self.assertIsNone(self.tool("Bash", command=batch))
        self.start()
        self.assertIn("deny", str(self.tool("Bash", command="rg loadOrder . && grep -rn loadOrder .")))
        self.assertNotIn("deny", str(self.tool("Bash", command="rg loadOrder . && grep -rn loadOrder .")))

    def test_batch_never_blocks_unclassified_or_mutating_commands(self):
        for suffix in ("; touch done", " && sed -i s/x/y/ file", " > results", " | tee results",
                       "; rg --pre helper loadOrder .", "; echo $(touch done)", "; find . -delete",
                       "; grep -rn loadOrder . > results", " && mvn test", "; echo ok > log"):
            with self.subTest(suffix=suffix):
                self.start()
                self.state["streak"] = 23
                self.assertNotIn("deny", str(self.tool("Bash", command="rg loadOrder ." + suffix)))

    def test_graph_retry_at_checkpoint_merges_pause(self):
        self.tool("Bash", command="rg loadOrder .")
        self.state["streak"] = 23
        hint = str(self.tool("Bash", command="rg loadOrder .; grep -rn loadOrder . | head"))
        self.assertIn("deny", hint)
        self.assertIn("search_graph", hint)
        self.assertIn("简报", hint)
        self.assertIsNone(self.tool("Read", file_path="order.ts"))

    def test_missing_graph_allows_search_batch(self):
        self.tool("ToolSearch", query="search_graph")
        self.result("No matching deferred tools found")
        self.assertIsNone(self.tool("Bash", command="rg loadOrder .; grep -rn loadOrder ."))

    def test_silent_investigation_pauses_on_next_safe_read_only_once(self):
        for n in range(1, 24):
            hint = self.tool("Read", file_path="test", offset=n)
            if n in (8, 16):
                self.assertIn("简报", str(hint))
        self.assertNotIn("deny", str(self.tool("Bash", command="cat file; touch marker")))
        self.assertNotIn("deny", str(self.tool("Bash", command="mvn test")))
        self.append("assistant", dict(type="thinking", thinking="analysis"))
        hint = str(self.tool("Read", file_path="next"))
        self.assertIn("deny", hint)
        self.assertIn("简报", hint)
        self.assertIsNone(self.tool("Read", file_path="next"))
        self.append("assistant", dict(type="text", text="已核对入口，只差一处字段映射。"))
        self.assertIsNone(self.tool("Read", file_path="next"))
        self.assertEqual(self.state["streak"], 1)
        self.assertEqual(self.state["blocks"], 1)

    def test_progress_or_writes_do_not_trigger_pause(self):
        for _ in range(23):
            self.tool()
        self.append("assistant", dict(type="text", text="已确认调用方，继续核对返回值。"))
        self.assertIsNone(self.tool("Glob", pattern="*.ts"))
        self.state["streak"] = 24
        self.assertIsNone(self.tool("Edit", file_path="file"))
        self.assertEqual(self.state["streak"], 0)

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

    def test_failed_remote_attach_stops_even_with_zero_exit(self):
        cmd = "ssh -o BatchMode=yes -p 22 ops@node-a 'java -jar /opt/arthas-boot.jar --telnet-port {} 123'"
        for port, failure in [(3001, "Failed to execute ognl, exception message: x"),
                              (3002, "--execution-timeout <value>   The timeout (ms) of execute commands")]:
            self.assertNotIn("deny", str(self.tool("Bash", command=cmd.format(port))))
            self.result(failure)
            self.tool("Bash", command="ssh ops@node-a 'tail service.log'")
            self.result("read-only")
        self.assertIn("deny", str(self.tool("Bash", command=cmd.format(3003))))
        self.assertIn("deny", str(self.tool("Bash", command=cmd.format(3004))))
        self.assertIn("deny", str(self.tool("Bash", command="ssh node-a java -jar arthas-boot.jar 123")))
        self.assertNotIn("deny", str(self.tool("Bash", command=cmd.format(3004).replace(" 123", " 456"))))
        self.assertNotIn("deny", str(self.tool("Bash", command=cmd.format(3003).replace("node-a", "node-b"))))
        self.assertNotIn("deny", str(self.tool("Bash", command="grep arthas-boot.jar instructions.md")))
        self.assertNotIn("deny", str(self.tool("Bash", command="ssh ops@node-a 'java -jar arthas-boot.jar --help'")))
        self.assertNotIn("node-a", str(self.state))
        self.start("调整后的新方案")
        self.assertNotIn("deny", str(self.tool("Bash", command=cmd.format(3003))))

    def test_restart_failure_success_reset_and_scope(self):
        cmd = "systemctl restart worker"
        for failed in (True, False, True, True):
            self.assertNotIn("deny", str(self.tool("Bash", command=cmd)))
            self.result(error=failed)
        self.assertIn("deny", str(self.tool("Bash", command=cmd)))
        for other in ("systemctl status worker", "systemctl restart other", "echo systemctl restart worker"):
            self.assertNotIn("deny", str(self.tool("Bash", command=other)))

    def test_restart_wrappers_and_read_only_literals(self):
        for cmd in ("ssh host systemctl restart worker", "ssh ops@host 'sudo -n systemctl restart worker.service'"):
            self.tool("Bash", command=cmd)
            self.result(error=True)
        for cmd in ("ssh host 'grep \"systemctl restart worker\" .bash_history'",
                    "grep 'systemctl restart worker' .bash_history | head"):
            self.assertNotIn("deny", str(self.tool("Bash", command=cmd)))
            self.result()
        self.assertIn("deny", str(self.tool("Bash", command="ssh host 'systemctl restart worker'")))
        for _ in range(2):
            self.tool("Bash", command="docker restart -t 5 worker")
            self.result(error=True)
        self.assertNotIn("deny", str(self.tool("Bash", command="docker restart -t 5 api")))
        self.assertIn("deny", str(self.tool("Bash", command="docker restart worker")))

    def test_target_pid_and_structured_failure(self):
        cmd = "java -jar arthas-boot.jar "
        for _ in range(2):
            self.tool("Bash", command=cmd + "42")
            self.result([{"type": "text", "text": "  Failed to execute ognl"}])
        self.assertNotIn("deny", str(self.tool("Bash", command=cmd + "43")))
        self.assertIn("deny", str(self.tool("Bash", command=cmd + "42")))

    def test_no_false_block_on_literal_or_autonomous_bypass(self):
        self.start("自主模式")
        for _ in range(2):
            self.tool("Bash", command="java -jar arthas-boot.jar 42")
            self.result("com.sun.tools.attach.AttachNotSupportedException: test")
        for prefix in ("echo", "grep", "rg"):
            self.assertNotIn("deny", str(self.tool("Bash", command=prefix + " 'java -jar arthas-boot.jar 42'")))
        self.assertIn("deny", str(self.tool("Bash", command="java -jar arthas-boot.jar 42")))

    def test_similar_evidence_is_advisory_and_not_stored(self):
        content = "\n".join(f"private diagnostic result from a sample location {i}" for i in range(8))
        self.tool("Bash", command="ssh u@node 'tail file.log'")
        self.result(content)
        self.tool("Bash", command="ssh u@node 'sed -n 1,10p file.log'")
        self.result([{"type": "text", "text": "new line\n" + content}])
        hint = str(self.tool("Bash", command="pwd"))
        self.assertIn("重叠", hint)
        self.assertNotIn("deny", hint)
        self.assertNotIn("private", str(self.state))
        self.assertIsNone(self.tool("Bash", command="pwd"))

    def test_broad_sweep_hint_once_and_phase_boundary(self):
        cmd = "for db in a b; do psql -c 'select * from information_schema.columns'; done"
        self.assertIn("范围", str(self.tool("Bash", command=cmd)))
        self.assertIsNone(self.tool("Bash", command=cmd))
        self.start("查这个类")
        self.assertIn("范围", str(self.tool("Bash", command="python -c 'glob.glob(\"**/*.java\", recursive=True)'")))
        self.usage(307017)
        self.assertNotIn("压缩", str(self.tool("Bash", command="pwd")))
        hint = self.start("已更新，触发验证")
        self.assertIn("/compact", hint["systemMessage"])
        self.assertIn("阶段", str(hint))
        self.assertIsNone(self.start("继续"))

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

    def diagnose(self):
        self.start("批量删除提示成功，实际失败")
        self.tool("Skill", skill="systematic-debugging")
        self.tool(GRAPH, query="privateSymbol")
        self.result()
        self.tool("Read", file_path="mapper.xml")
        self.result()
        self.append("assistant", dict(type="text", text="根因已确认。最小修复方案：privatePatch。"))

    def test_batch_delete_handoff(self):
        self.diagnose()
        self.now += 600
        hint = self.start("嗯，你改吧")
        self.assertIn("复用", str(hint))
        self.assertNotIn("permissionDecision", str(hint))
        self.assertNotIn("private", str(self.state))
        self.assertEqual(len(self.state["prior"]), 2)
        self.assertEqual(self.state["streak"], 0)
        self.assertIsNone(self.tool("Skill", skill="delivery-gate"))
        self.assertIn("复用", str(self.tool("Read", file_path="mapper.xml")))
        self.assertIn("deny", str(self.tool("Grep", pattern="loadOrder")))
        self.tool("Edit", file_path="mapper.xml")
        self.assertIsNone(self.tool("Skill", skill="delivery-gate"))

    def test_hook_never_decides_consent(self):
        hints = set()
        for prompt in ("嗯", "继续", "你改吧？", "别改", "嗯，你改吧", "只改第二个", "不要动，我还没确认"):
            with self.subTest(prompt=prompt):
                self.diagnose()
                hints.add(str(self.start(prompt)))
                self.assertNotIn("implement", self.state)
                self.assertIsNone(self.tool("Skill", skill="delivery-gate"))
        self.assertEqual(len(hints), 1)
        self.diagnose()
        self.assertIn("delivery-gate", str(self.start("你改吧，先评审代码")))
        self.assertIsNone(self.tool("Skill", skill="delivery-gate"))
        self.start("帮我排查")
        self.assertIsNone(self.start("你改吧"))
        self.diagnose()
        (self.root / ".git/HEAD").write_text("ref: refs/heads/other")
        self.start("你改吧")
        self.assertFalse(self.state["seen"])
        self.assertIsNone(self.tool("Skill", skill="delivery-gate"))

    def test_real_followups_without_explicit_skill(self):
        for prompt in ("嗯，你改吧。改完我验证", "前三个改，第四个不动",
                       "第四个不管它，你记录就可以，其他的就按你说的修复"):
            with self.subTest(prompt=prompt):
                self.start("会不会是升级诱发的问题")
                self.tool("Read", file_path="example.java")
                self.result()
                self.append("assistant", dict(type="text", text="原因已定位。要我修复吗？请确认。"))
                hint = str(self.start(prompt))
                self.assertIn("复用", hint)
                self.assertIn("原话", hint)
                self.assertNotIn("permissionDecision", hint)
                self.assertEqual(len(self.state["prior"]), 1)
                self.assertNotIn("implement", self.state)

    def test_followup_question_reuses_but_never_authorizes(self):
        self.diagnose()
        self.assertIn("复用", str(self.start("这个会影响其他功能吗？")))
        self.assertIsNone(self.tool("Skill", skill="delivery-gate"))
        self.append("assistant", dict(type="text", text="只影响当前入口。"))
        self.start("按方案修复")
        self.assertIsNone(self.tool("Skill", skill="delivery-gate"))
        self.diagnose()
        self.start("还有另外一个问题，也按你说的修复")
        self.assertFalse(self.state["seen"])
        self.assertFalse(self.state.get("graph"))

    def test_queued_scope_and_confirmation_do_not_erase_prior_queries(self):
        self.diagnose()
        self.usage(840442)
        self.assertIn("过载", str(self.start("第四个不管它，你记录就可以")))
        self.assertEqual(len(self.state["prior"]), 2)
        self.assertIsNone(self.start("其他的就按你说的修复"))
        self.assertEqual(len(self.state["prior"]), 2)
        self.assertIsNone(self.tool("Skill", skill="delivery-gate"))
        self.assertIn("复用", str(self.tool("Read", file_path="mapper.xml")))
        (self.root / ".git/HEAD").write_text("ref: refs/heads/other")
        self.start("继续")
        self.assertFalse(self.state["prior"])

    def usage(self, new, cached=0, written=0):
        with self.log.open("a", encoding="utf-8") as f:
            print(json.dumps(dict(type="assistant", message=dict(content=[], usage=dict(
                input_tokens=new, cache_read_input_tokens=cached,
                cache_creation_input_tokens=written, output_tokens=4000)))), file=f)

    def test_context_is_latest_request_not_cumulative(self):
        self.usage(149999)
        self.assertIsNone(self.tool())
        self.usage(10000, 130000, 10000)
        self.assertIn("复用", str(self.tool()))
        self.usage(150000)
        self.assertIsNone(self.tool())
        self.usage(300000)
        self.assertIn("压缩", str(self.start("新增功能")))
        self.usage(500000)
        self.assertIn("过载", self.start("新的任务")["systemMessage"])
        self.usage(510000)
        self.assertIsNone(self.start("继续"))
        self.usage(1000)
        self.assertIsNone(self.start("新的任务"))
        self.usage(310000)
        self.assertIn("压缩", str(self.start("新的任务")))

    def test_large_context_does_not_interrupt_confirmed_fix(self):
        self.diagnose()
        self.usage(840000)
        hint = str(self.start("嗯，你改吧。改完我验证"))
        self.assertIn("新任务", hint)
        self.assertNotIn("deny", hint)
        self.assertIn("复用", hint)
        self.assertIsNone(self.tool("Edit", file_path="mapper.xml"))

    def test_repeated_plain_display_blocked_once_only_if_unchanged(self):
        file = self.root / "source"
        file.write_text("before")
        def show():
            return self.tool("Bash", command="cat source")
        self.assertIsNone(show())
        self.result(error=True)
        self.assertIsNone(show())
        self.result()
        file.write_text("after")
        self.assertIsNone(show())
        self.result()
        self.assertIn("deny", str(show()))
        self.assertNotIn("deny", str(show()))
        for cmd in ("cat source | head", "cat source; echo done", "cat source > copy"):
            self.tool("Bash", command=cmd)
            self.result()
            self.assertNotIn("deny", str(self.tool("Bash", command=cmd)))

    def test_validation_repeat_advisory_only(self):
        def check():
            return self.tool("Bash", command="cd backend && mvn test | tail -20")
        self.assertIsNone(check())
        self.result(error=True)
        self.assertIsNone(check())
        self.result()
        hint = str(check())
        self.assertIn("验证", hint)
        self.assertNotIn("deny", hint)
        self.tool("Edit", file_path="source.java")
        self.assertIsNone(check())

    def test_confirmation_across_repeated_tree_switches(self):
        other = self.root / "tenant"
        other.mkdir()
        (other / ".git").mkdir()
        (other / ".git/HEAD").write_text("ref: refs/heads/tenant")
        self.start("排查失败原因")
        self.tool("Bash", command="cd tenant && cat mapper.xml")
        self.result()
        self.tool("Bash", command="cat other.xml")
        self.result()
        self.append("assistant", dict(type="text", text="根因及修复方案已列出"))
        self.start("你改吧")
        self.assertEqual(len(self.state["prior"]), 2)
        self.assertIsNone(self.tool("Bash", command="cat mapper.xml"))
        self.assertIn("复用", str(self.tool("Bash", command="cd tenant && cat mapper.xml")))

    def test_worktree_advance_invalidates_resume(self):
        self.diagnose()
        (self.root / ".git/logs").mkdir()
        (self.root / ".git/logs/HEAD").write_text("new commit")
        self.assertIsNone(self.start("嗯，你改吧"))
        self.assertFalse(self.state["seen"])
        self.assertIsNone(self.tool("Skill", skill="delivery-gate"))

    def test_no_gate_block_after_edit_or_failure(self):
        for name in ("Edit", "Write", "Bash"):
            self.diagnose()
            self.start("直接修复")
            self.tool(name, command="pytest tests/", file_path="a")
            self.result(error=True)
            self.assertIsNone(self.tool("Skill", skill="delivery-gate"))

    def test_answer_is_context_not_permission(self):
        self.diagnose()
        self.tool("AskUserQuestion")
        self.result("privateAnswer")
        hint = self.tool("Read", file_path="other.xml")
        self.assertIn("确认", str(hint))
        self.assertNotIn("privateAnswer", str(self.state))
        self.assertNotIn("permissionDecision", str(hint))
        self.assertIsNone(self.tool("Read", file_path="another.xml"))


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
        # Simulate the previous matcher sharing a group with a user-owned hook.
        config = json.loads(self.settings.read_bytes())
        group = config["hooks"]["PreToolUse"][-1]
        group["matcher"] = group["matcher"].replace("Skill|", "")
        user_hook = {"type": "command", "command": "echo local"}
        group["hooks"].append(user_hook)
        old["hooks"]["PreToolUse"].append({"matcher": group["matcher"], "hooks": [user_hook]})
        self.settings.write_text(json.dumps(config))
        self.install("--update")
        self.install("--update")
        hooks = json.loads(self.settings.read_bytes())["hooks"]
        self.assertTrue(any(re.fullmatch(g["matcher"], "Skill") and
                            any("research-guard" in h["command"] for h in g["hooks"])
                            for g in hooks["PreToolUse"]))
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
