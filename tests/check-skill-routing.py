#!/usr/bin/env python3
"""Validate the user-visible skill routing contract.

The public seam is the prose installed into a target repository: every name that
looks invokable must resolve to an installed skill, platform-specific examples
must not silently prefer one client, and an orchestration skill must hand control
back to the orchestrator instead of asking users to guess the next specialist.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from installer.registry import KIT_SKILLS, KIT_TOOLS  # noqa: E402


def frontmatter_name(path: Path) -> str | None:
    match = re.search(r"(?m)^name:\s*[\"']?([^\"'\n]+)[\"']?\s*$", path.read_text())
    return match.group(1).strip() if match else None


errors: list[str] = []
skill_dirs = {path.parent.name for path in (ROOT / "skills").glob("*/SKILL.md")}
registered = set(KIT_SKILLS)
invokable = registered | {"archify"}

if skill_dirs != registered:
    errors.append(
        "installer.registry.KIT_SKILLS 与 skills/*/SKILL.md 不一致: "
        f"only_dirs={sorted(skill_dirs - registered)}, "
        f"only_registry={sorted(registered - skill_dirs)}"
    )

for path in sorted((ROOT / "skills").glob("*/SKILL.md")):
    if frontmatter_name(path) != path.parent.name:
        errors.append(f"{path.relative_to(ROOT)} frontmatter name 与目录名不一致")

archify = ROOT / "vendor/archify/SKILL.md"
if frontmatter_name(archify) != "archify":
    errors.append("vendor/archify/SKILL.md 未声明 canonical name: archify")

# Explicit /foo or $foo examples are user-facing invocations, not prose labels.
documents = [ROOT / "README.md", *sorted((ROOT / "skills").glob("*/SKILL.md")),
             *sorted((ROOT / "skills").glob("*/references/*.md")),
             *sorted((ROOT / "templates").rglob("*.md"))]
for path in documents:
    text = path.read_text(encoding="utf-8")
    for match in re.finditer(r"`([/$])([a-z][a-z0-9-]*)(?:\s+[^`]*)?`", text):
        name = match.group(2)
        if name not in invokable:
            line = text.count("\n", 0, match.start()) + 1
            errors.append(f"{path.relative_to(ROOT)}:{line} 引用了未安装 skill: {match.group(0)}")

# The installed memory rules are shared by Claude Code and Codex, so an explicit
# invocation must show both spellings rather than teaching only slash commands.
memory_rules = (ROOT / "templates/memory-RULES.md").read_text(encoding="utf-8")
if "`/memory-check <符号>`" not in memory_rules or "`$memory-check <符号>`" not in memory_rules:
    errors.append("templates/memory-RULES.md 必须同时给出 /memory-check 与 $memory-check")

# These are CLI tools. Calling them "skills" is what made generated next-step
# prompts invent aliases, so the routing contract must classify them explicitly.
delivery = (ROOT / "skills/repo-delivery/SKILL.md").read_text(encoding="utf-8")

# A new goal in an existing conversation may never invoke a skill. Both host
# instructions must carry the same early feedback and evidence boundaries.
checkpoints = []
for client in ("agents", "claude"):
    guide = (ROOT / f"templates/{client}-md-section.md").read_text(encoding="utf-8")
    rules = [line for line in guide.splitlines() if line.startswith("- 默认引导模式")]
    if len(rules) != 1 or not all(s in rules[0] for s in (
        "8 次", "3 分钟", "连续两轮", "自主模式", "证据和授权",
    )):
        errors.append(f"{client} 缺少默认取证节奏或自主模式边界")
    checkpoints.append(rules)
    for phrase in ("新目标重新分流", "实际目标工作树", "假设", "证据不足"):
        if phrase not in guide:
            errors.append(f"{client} 根指引缺少 {phrase}")
if checkpoints[0] != checkpoints[1]:
    errors.append("两个宿主的取证节奏不一致")
for skill, phrases in {
    "systematic-debugging": ("首次偏离", "反证", "尚未证实", "最小验证"),
    "codebase-memory": ("跨工作树", "启动目录", "当前源码"),
    "repo-delivery": ("首次取证前", "已有进展"),
    "delivery-gate": ("待核实", "反证"),
    "task-handoff": ("已排除", "未决假设"),
}.items():
    body = (ROOT / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
    for phrase in phrases:
        if phrase not in body:
            errors.append(f"{skill} 缺少取证约束 {phrase}")
delivery_references = "\n".join(
    path.read_text(encoding="utf-8")
    for path in sorted((ROOT / "skills/repo-delivery/references").glob("*.md"))
)
delivery_bundle = delivery + "\n" + delivery_references
if "canonical skill" not in delivery:
    errors.append("repo-delivery 缺少 canonical skill 路由约束")
else:
    routing_section = delivery.split("## 入口与名称", 1)[1].split("\n## ", 1)[0]
    routing_names = set(re.findall(r"`([a-z][a-z0-9-]*)`", routing_section))
    missing_routes = (registered - {"repo-delivery"}) - routing_names
    unknown_routes = routing_names - invokable - set(KIT_TOOLS)
    if missing_routes:
        errors.append(f"repo-delivery canonical 路由清单缺失: {sorted(missing_routes)}")
    if unknown_routes:
        errors.append(f"repo-delivery 路由区含未知名称: {sorted(unknown_routes)}")
for tool in ("memory-recall", "memory-build", "doc-gate", "route-eval", "governance-eval", "domain-check"):
    if tool not in KIT_TOOLS:
        errors.append(f"测试配置错误：{tool} 不在 KIT_TOOLS")
    if not re.search(rf"`{re.escape(tool)}`[^\n]*是 CLI|是 CLI[^\n]*`{re.escape(tool)}`", delivery):
        errors.append(f"repo-delivery 未把 {tool} 明确标为 CLI")

# design-pipeline is a specialist inside repo-delivery. After design it must
# return to the orchestrator; tdd and delivery-gate are not alternative entry
# names for the next user action.
pipeline = (ROOT / "skills/design-pipeline/SKILL.md").read_text(encoding="utf-8")
if "返回 `repo-delivery`" not in pipeline:
    errors.append("design-pipeline 完成后没有明确返回 repo-delivery")
for phrase in ("docs/需求/<版本>/<名称>/", "init <名称> --version <版本>", "package.design_root",
               "package.source_root", "index_registration"):
    if phrase not in pipeline:
        errors.append(f"design-pipeline 缺少实际需求包定位约定: {phrase}")

# Human approval is a decision gate, not a reason to delegate local CLI work.
# Once approval and signer identity are explicit, the orchestrating Agent must
# persist the record and run doc-gate itself. Otherwise generated responses keep
# ending with copy/paste commands labelled as the user's next step.
for phrase in (
    "人工决策与机械执行分离",
    "当前稿件链接",
    "本轮实际变化",
    "待裁决项",
    "结论和签核人",
    "由 Agent 写入签核记录并完成内部冻结",
    "按计划进入下一个参与阶段",
    "给当前客户端的 canonical skill 入口",
    "`/design-pipeline <SDD目录>`",
    "`$design-pipeline <SDD目录>`",
    "当前任务可继续时自动续跑",
    "用户提示零 CLI 泄漏",
    "不得出现 `doc-gate`、`.repo-memory-kit/bin/`、`--stage` 或 `--by`",
):
    if phrase not in pipeline:
        errors.append(f"design-pipeline 缺少自动续跑约束: {phrase}")
if re.search(r"提醒\s*维护者运行\s*`?\.repo-memory-kit/bin/doc-gate freeze", pipeline):
    errors.append("design-pipeline 仍要求维护者手工运行 doc-gate freeze")
if "确认后我会继续当前 design-pipeline 流程并进入详细设计" in pipeline:
    errors.append("业务流程评审话术将下一参与阶段写死为详细设计")
if re.search(
    r"评审人明确通过当前版本后.{0,160}doc-gate freeze",
    pipeline,
    flags=re.DOTALL,
):
    errors.append("业务流程评审叙述仍把人工确认与 freeze CLI 相邻，容易诱导提示泄漏")

business_flow_template = (
    ROOT / "templates/requirements/业务流程设计.md"
).read_text(encoding="utf-8")
review_note = business_flow_template.split("## 5. 评审记录", 1)[-1]
if "doc-gate" in review_note:
    errors.append("业务流程模板的人工评审记录仍向读者暴露内部 CLI")
if "完成内部冻结" not in review_note:
    errors.append("业务流程模板没有说明评审后由 Agent 自动续跑")
if "总览图" not in business_flow_template or "只在本次有界面影响时引用实际原型证据" not in business_flow_template:
    errors.append("业务流程模板未区分必需总览图和按 UI 影响使用的原型证据")

requirements_template = (
    ROOT / "templates/requirements/需求分析.md"
).read_text(encoding="utf-8")
freeze_note = requirements_template.split("## 冻结记录", 1)[-1]
if "doc-gate" in freeze_note:
    errors.append("需求分析模板的人工冻结记录仍向读者暴露内部 CLI")
if "完成内部冻结" not in freeze_note:
    errors.append("需求分析模板没有说明确认后由 Agent 自动续跑")

if "本地 CLI 的执行责任" not in delivery:
    errors.append("repo-delivery 未声明本地 CLI 应由 Agent 自动执行")
human_gate_section = delivery.split("本地 CLI 的执行责任在 Agent", 1)[-1]
human_gate_section = human_gate_section.split("\n## ", 1)[0]
if "doc-gate freeze" in human_gate_section:
    errors.append("repo-delivery 的人工门禁说明仍把确认与 freeze CLI 相邻")
if "完成内部冻结" not in human_gate_section:
    errors.append("repo-delivery 的人工门禁说明没有抽象为内部冻结")

task_template = (ROOT / "templates/requirements/任务清单.md").read_text(encoding="utf-8")
for phrase in ("执行前计划基线", "执行记录与勾选状态", "完整终态哈希"):
    if phrase not in task_template:
        errors.append(f"任务清单模板缺少执行期冻结协议: {phrase}")

delivery_gate = (ROOT / "skills/delivery-gate/SKILL.md").read_text(encoding="utf-8")
performance_ref = (ROOT / "skills/delivery-gate/references/performance-review.md").read_text(encoding="utf-8")
for phrase in ("统一收口", "doc-gate closeout", "计划.closeout.json"):
    if phrase not in delivery_gate:
        errors.append(f"delivery-gate 缺少计划收口步骤: {phrase}")
for phrase in (
    "性能与容量风险覆盖",
    "sql-performance-screen",
    "数据库无关初查",
    "初查不要求执行计划或压测",
    "目标数据库的方言",
    "不得把 PostgreSQL",
    "performance-review",
    "N+1",
    "EXPLAIN",
    "代表性数据规模",
    "不得虚构性能阈值",
    "静态审查不能证明运行时性能",
    "NEEDS HUMAN REVIEW",
):
    if phrase not in delivery_gate + performance_ref:
        errors.append(f"delivery-gate 缺少性能审查契约: {phrase}")
if "references/performance-review.md" not in delivery_gate or "N+1" in delivery_gate:
    errors.append("delivery-gate 应按命中风险读取性能审查参考")
if "未命中时不增加性能专项步骤" not in delivery_gate:
    errors.append("delivery-gate 没有保持性能审查的风险触发式预算")
for phrase in ("执行前计划基线", "doc-gate closeout"):
    if phrase not in delivery_bundle:
        errors.append(f"repo-delivery 缺少执行期计划协议: {phrase}")
for phrase in (
    "sql-performance-screen",
    "不自动升径",
    "performance_capacity",
    "性能/容量风险",
    "performance-review",
):
    if phrase not in delivery_bundle:
        errors.append(f"repo-delivery 缺少性能风险路由: {phrase}")
if "执行前计划基线" not in pipeline:
    errors.append("design-pipeline 未说明计划门禁建立执行前基线")

detail_template = (ROOT / "templates/requirements/详细设计.md").read_text(encoding="utf-8")
database_template = (ROOT / "templates/requirements/数据库设计.md").read_text(encoding="utf-8")
test_template = (ROOT / "templates/requirements/测试方案.md").read_text(encoding="utf-8")
for path, text, phrases in (
    ("详细设计.md", detail_template, ("性能与容量设计", "延迟/吞吐/资源预算")),
    ("数据库设计.md", database_template, ("查询与容量", "执行计划", "锁与表重写")),
    ("测试方案.md", test_template, ("性能与容量验证", "代表性数据规模", "基线/目标")),
):
    for phrase in phrases:
        if phrase not in text:
            errors.append(f"{path} 缺少性能证据字段: {phrase}")

# An upstream source title previously looked exactly like an invokable skill.
tdd = (ROOT / "skills/tdd/SKILL.md").read_text(encoding="utf-8")
if "`improve-codebase-architecture`" in tdd:
    errors.append("tdd 把上游资料名 improve-codebase-architecture 伪装成可调用 skill")

if errors:
    print("skill routing contract: FAIL")
    for error in errors:
        print(f"- {error}")
    raise SystemExit(1)

print("skill routing contract: PASS")
