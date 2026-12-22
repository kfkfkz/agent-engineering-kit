#!/bin/sh
# shellcheck disable=SC2015,SC2181  # 断言惯用法
# 技能副本一致性:安装到临时目录,校验 skills/ 源 → .claude/.agents 副本一致。
set -e
SRC="$(cd "$(dirname "$0")/.." && pwd)"
T="$(mktemp -d)"
XDG_CONFIG_HOME="$T/xdg-config"; export XDG_CONFIG_HOME  # 隔离事务密钥（不动 HOME：zvec 在 user-site）
trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok()  { pass=$((pass+1)); echo "✓ $1"; }
bad() { fail=$((fail+1)); echo "✗ $1"; }

KIT_SKILLS="memory-check memory-capture repo-delivery codebase-memory systematic-debugging tdd reuse-research security-review delivery-gate spec-migrate task-handoff design-pipeline"

# 先安装到临时目录(确保副本由 install.sh 正确生成)
P="$T/proj"
mkdir -p "$P"
"$SRC/install.sh" "$P" >/dev/null 2>&1
[ -d "$P/.claude/skills" ] || { echo "✗ install.sh 未生成 .claude/skills"; exit 1; }
[ -d "$P/.agents/skills" ] || { echo "✗ install.sh 未生成 .agents/skills"; exit 1; }
ok "install.sh 生成技能副本目录"

# 校验副本与源一致
for tool in $KIT_SKILLS; do
    src="$SRC/skills/$tool/SKILL.md"
    [ -f "$src" ] || { bad "源缺失: skills/$tool/SKILL.md"; continue; }
    src_hash="$(sha256sum "$src" | cut -d' ' -f1)"
    for root in .claude .agents; do
        dst="$P/$root/skills/$tool/SKILL.md"
        if [ -f "$dst" ]; then
            dst_hash="$(sha256sum "$dst" | cut -d' ' -f1)"
            if [ "$src_hash" = "$dst_hash" ]; then
                ok "$root/$tool 一致"
            else
                bad "$root/$tool 漂移"
            fi
        else
            bad "$root/$tool 缺失"
        fi
    done
done

# 截图理解提示词按需加载，但两个客户端都必须取得同一份实际资源。
for reference in screenshot-observation screenshot-observation-workflow ui-source-baseline prototype-confirmation-workflow ui-reference-workflow business-flow-diagrams reviewer-issues review-workflow; do
    for root in .claude .agents; do
        prompt_src="$SRC/skills/design-pipeline/references/$reference.md"
        prompt_dst="$P/$root/skills/design-pipeline/references/$reference.md"
        if [ -f "$prompt_dst" ] && cmp -s "$prompt_src" "$prompt_dst"; then
            ok "$root/design-pipeline $reference 一致"
        else
            bad "$root/design-pipeline $reference 缺失或漂移"
        fi
    done
done

# repo-delivery 是薄入口；重型规则只能从固定 Catalog 按 route/stage 完整读取。
RD_SRC="$SRC/skills/repo-delivery/SKILL.md"
rd_lines="$(wc -l < "$RD_SRC" | tr -d ' ')"
rd_bytes="$(wc -c < "$RD_SRC" | tr -d ' ')"
[ "$rd_lines" -le 100 ] && ok "repo-delivery 主入口不超过 100 行" \
    || bad "repo-delivery 主入口过长（$rd_lines 行）"
[ "$rd_bytes" -le 12288 ] && ok "repo-delivery 主入口不超过 12 KiB" \
    || bad "repo-delivery 主入口过大（$rd_bytes bytes）"

RD_REFS="direct bounded standard initiative evidence-closeout"
for ref in $RD_REFS; do
    src="$SRC/skills/repo-delivery/references/$ref.md"
    [ -f "$src" ] || { bad "repo-delivery reference 源缺失: $ref"; continue; }
    for root in .claude .agents; do
        dst="$P/$root/skills/repo-delivery/references/$ref.md"
        if [ -f "$dst" ] && cmp -s "$src" "$dst"; then
            ok "$root/repo-delivery reference $ref 一致"
        else
            bad "$root/repo-delivery reference $ref 缺失或漂移"
        fi
    done
done

python3 - "$SRC" "$P" "$T" <<'PY'
import json
import os
import subprocess
import sys
from pathlib import Path

src, target, tmp = map(Path, sys.argv[1:])
sys.path.insert(0, str(src))
from aek.core.context.reference_catalog import REFERENCE_CATALOG, ReferenceSpec
from installer.registry import _skill_reference_specs

expected = {"direct", "bounded", "standard", "initiative", "evidence-closeout"}
assert set(REFERENCE_CATALOG.references) == expected
reference_specs = _skill_reference_specs()
repo_reference_specs = [
    spec for spec in reference_specs
    if "repo-delivery-reference" in spec.id
]
assert len(repo_reference_specs) == 2 * len(expected)
for spec in repo_reference_specs:
    name = spec.source_path.rsplit("/", 1)[-1].removesuffix(".md")
    assert spec.source_path == REFERENCE_CATALOG.references[name].source_path
for route in ("direct", "bounded", "standard", "initiative"):
    route_refs = REFERENCE_CATALOG.for_route(route, "route")
    closeout_refs = REFERENCE_CATALOG.for_route(route, "closeout")
    expected_route_ids = {
        "direct": ("direct",), "bounded": ("bounded",),
        "standard": ("standard",),
        "initiative": ("standard", "initiative"),
    }
    assert tuple(ref.id for ref in route_refs) == expected_route_ids[route]
    assert tuple(ref.id for ref in closeout_refs) == ("evidence-closeout",)
    assert "evidence-closeout" not in {ref.id for ref in route_refs}
    assert len({ref.authority for ref in route_refs + closeout_refs}) == len(route_refs + closeout_refs)
for invalid in ("skills/repo-delivery/references/../escape.md",
                "skills/repo-delivery/references/nested/escape.md"):
    try:
        ReferenceSpec("invalid", invalid, ("direct",), ("route",), "invalid")
    except ValueError:
        pass
    else:
        raise AssertionError(f"unsafe reference accepted: {invalid}")
try:
    REFERENCE_CATALOG.for_route("direct", "unknown")
except ValueError:
    pass
else:
    raise AssertionError("unknown stage accepted")

manifest = json.loads((target / ".repo-memory-kit/manifest.json").read_text())
ids = {entry["spec_id"] for entry in manifest["entries"]}
for ref in expected:
    assert f"skill-agents-repo-delivery-reference-{ref}" in ids
    assert f"skill-claude-repo-delivery-reference-{ref}" in ids
for tree in ("agents", "claude"):
    assert f"skill-{tree}-delivery-gate-reference-review-evidence" in ids
    assert (target / f".{tree}/skills/delivery-gate/references/"
            "review-evidence.md").is_file()
for relative in ("__init__.py", "core/__init__.py", "core/context/__init__.py",
                 "core/context/reference_catalog.py", "core/context/budget.py",
                 "core/artifact/__init__.py", "core/artifact/registry.py",
                 "core/planning/__init__.py", "core/planning/facts.py",
                 "core/planning/policy.py",
                 "core/planning/sql_screen.py", "core/context/telemetry.py",
                 "core/context/memory.py",
                 "core/context/capsule.py",
                 "core/artifact/plan.py",
                 "core/review/__init__.py", "core/review/judge.py",
                 "application/__init__.py", "adapters/__init__.py",
                 "adapters/telemetry.py", "adapters/memory.py",
                 "adapters/plan_transaction.py"):
    assert f"lib-aek-{relative.replace('/', '-').replace('.', '-')}" in ids

from installer.registry import AEK_PACKAGE_FILES
source_files = {
    path.relative_to(src / "aek").as_posix()
    for path in (src / "aek").rglob("*.py")
}
assert source_files == set(AEK_PACKAGE_FILES), (
    "package registry mismatch", sorted(source_files - set(AEK_PACKAGE_FILES)),
    sorted(set(AEK_PACKAGE_FILES) - source_files))

env = {**os.environ, "PYTHONPATH": str(target / ".repo-memory-kit/lib")}
proc = subprocess.run(
    [sys.executable, "-c",
     "from aek.core.context.reference_catalog import REFERENCE_CATALOG; "
     "from aek.core.context.budget import resolve_context_budget; "
     "from aek.core.artifact.registry import ARTIFACT_REGISTRY; "
     "from aek.core.planning.facts import FACT_CATALOG; "
     "from aek.core.planning.policy import preview_plan; "
     "from aek.core.planning.sql_screen import SqlPerformanceScreenResult; "
     "from aek.core.context.telemetry import build_context_report; "
     "from aek.adapters.telemetry import ContextLedger; "
     "from aek.application.context_telemetry import report_for_budget; "
     "from aek.core.context.memory import CandidateRef; "
     "from aek.core.context.capsule import build_capsule; "
     "from aek.core.artifact.plan import build_plan; "
     "from aek.core.review.judge import judge_gate; "
     "from aek.core.review.result import validate_review_payload; "
     "from aek.application.review_evidence import plan_code_review_evidence; "
     "from aek.core.policy.evaluator import evaluate_policy; "
     "from aek.adapters.memory import fallback_candidates; "
     "from aek.adapters.plan_transaction import PlanStore; "
     "assert REFERENCE_CATALOG.for_route('bounded', 'route'); "
     "assert resolve_context_budget('bounded', 'routing', 'quick'); "
     "assert ARTIFACT_REGISTRY.get_group('计划'); assert len(FACT_CATALOG) == 8; "
     "assert callable(preview_plan); assert SqlPerformanceScreenResult; "
     "assert callable(plan_code_review_evidence); "
     "assert callable(build_context_report); assert ContextLedger; "
     "assert callable(report_for_budget); "
     "assert CandidateRef; assert callable(fallback_candidates); "
     "assert callable(build_capsule); assert callable(build_plan); "
     "assert PlanStore; assert callable(judge_gate); "
     "assert callable(validate_review_payload); assert callable(evaluate_policy)"],
    cwd=tmp, env=env, capture_output=True, text=True, check=False)
assert proc.returncode == 0, proc.stderr
proc = subprocess.run(
    [str(target / ".repo-memory-kit/bin/doc-gate"), "--help"],
    cwd=tmp, env={key: value for key, value in os.environ.items() if key != "PYTHONPATH"},
    capture_output=True, text=True, check=False)
assert proc.returncode == 0, proc.stderr
decoy = target / ".repo-memory-kit/bin/aek/core/artifact"
decoy.mkdir(parents=True)
(decoy / "registry.py").write_text("raise RuntimeError('decoy imported')\n")
(decoy.parent / "context").mkdir(parents=True)
(decoy.parent / "context/budget.py").write_text(
    "raise RuntimeError('decoy imported')\n")
proc = subprocess.run(
    [str(target / ".repo-memory-kit/bin/doc-gate"), "--help"],
    cwd=tmp, env={key: value for key, value in os.environ.items() if key != "PYTHONPATH"},
    capture_output=True, text=True, check=False)
assert proc.returncode == 0 and "decoy imported" not in proc.stderr, proc.stderr
proc = subprocess.run(
    [str(target / ".repo-memory-kit/bin/route-eval"), "--help"],
    cwd=tmp, env={key: value for key, value in os.environ.items() if key != "PYTHONPATH"},
    capture_output=True, text=True, check=False)
assert proc.returncode == 0 and "decoy imported" not in proc.stderr, proc.stderr
for cli, module_file in (
    ("doc-gate", "core/artifact/registry.py"),
    ("route-eval", "core/context/budget.py"),
):
    managed = target / ".repo-memory-kit/lib/aek" / module_file
    held = tmp / f"{cli}.held"
    managed.rename(held)
    try:
        narrow_env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
        narrow_env.pop("PYTHONPATH", None)
        failed = subprocess.run(
            [str(target / ".repo-memory-kit/bin" / cli), "--help"],
            cwd=tmp, env=narrow_env, capture_output=True, text=True, check=False)
        assert failed.returncode == 3, (cli, failed.returncode, failed.stderr)
        assert "UnicodeEncodeError" not in failed.stderr, failed.stderr
    finally:
        held.rename(managed)
PY
if [ "$?" -eq 0 ]; then
    ok "ReferenceCatalog 与安装 package 可从任意 cwd 使用"
else
    bad "ReferenceCatalog 或安装 package 不可用"
fi

# 从安装后的 Skill 提取内部参数，再用安装后的 CLI 验证实际入口；不导入源码服务。
if python3 - "$SRC" "$P" "$T" <<'PY'
import ast
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

src, target, tmp = map(Path, sys.argv[1:])
fixture_tree = ast.parse((src / "tests/review-v2.test.py").read_text(encoding="utf-8"))
fixtures = {
    node.targets[0].id: ast.literal_eval(node.value)
    for node in fixture_tree.body
    if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
    and node.targets[0].id in {"REQUIREMENTS", "OUTLINE"}
}
env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
env.pop("PYTHONPATH", None)
cli = target / ".repo-memory-kit/bin/doc-gate"

def invoke(sdd, verb, *args):
    return subprocess.run([sys.executable, str(cli), verb, str(sdd), *args],
                          cwd=tmp, env=env, capture_output=True, text=True,
                          encoding="utf-8", check=False)

def payload(proc, expected_code):
    assert proc.returncode == expected_code, proc.stdout + proc.stderr
    return json.loads(proc.stdout)

def internal_flags(skill, verb):
    match = re.search(r"\.repo-memory-kit/bin/doc-gate " + verb
                      + r" <SDD目录> --stage <阶段>([^`\n]*)", skill)
    assert match, f"installed skill has no executable {verb} entry"
    return shlex.split(match.group(1).rstrip("。"))

for tree in ("agents", "claude"):
    skill_path = target / f".{tree}/skills/design-pipeline/SKILL.md"
    skill = skill_path.read_text(encoding="utf-8")
    review = (skill_path.parent / "references/review-workflow.md").read_text(encoding="utf-8")
    assert "需要 AI Reviewer 时读取" in skill and "references/review-workflow.md" in skill
    assert "UI 参与设计时读取" in skill and "references/ui-reference-workflow.md" in skill
    assert "doc-gate review-input" not in skill and "bind-prototype" not in skill
    check_flags = internal_flags(skill, "check")
    review_flags = internal_flags(review, "review-input")
    assert "--precheck-summary" in review_flags
    repo = tmp / f"skill-cli-{tree}"
    (repo / ".git").mkdir(parents=True)
    sdd = repo / "docs/03-SDD/001-review"
    sdd.mkdir(parents=True)
    requirements = fixtures["REQUIREMENTS"].replace("冻结状态：未冻结", "冻结状态：已冻结")
    (sdd / "需求分析.md").write_text(requirements, encoding="utf-8")
    (sdd / "概要设计.md").write_text(fixtures["OUTLINE"], encoding="utf-8")
    payload(invoke(sdd, "freeze", "--stage", "需求分析", "--by", "synthetic-reviewer", "--json"), 0)
    legacy = payload(invoke(sdd, "review-input", "--stage", "概要设计", "--json"), 0)
    assert legacy["request"]["schema_version"] == 1
    prepared = payload(invoke(sdd, "review-input", "--stage", "概要设计", *review_flags), 0)
    request, receipt = prepared["request"], prepared["receipt"]
    assert request["schema_version"] == receipt["schema_version"] == 2
    assert request["mode"] == "full"
    assert dict(request["full_documents"]) == {"概要设计.md": fixtures["OUTLINE"]}
    assert dict(request["supporting_context"])["upstream/需求分析/需求分析.md"] == requirements
    assert request["scope_proof"] and receipt["scope_proof_digest"]
    assert not (sdd / "reviews/概要设计.review-baseline.json").exists()
    for expected_code, text in ((0, fixtures["OUTLINE"]), (1, "# 概要设计\n输入不完整。\n")):
        (sdd / "概要设计.md").write_text(text, encoding="utf-8")
        summary = payload(invoke(sdd, "check", "--stage", "概要设计", *check_flags), expected_code)
        assert set(summary) == {"schema_version", "stage", "status", "summary",
                                "failures", "full_result_ref", "result_digest"}
        assert summary["schema_version"] == 1 and summary["stage"] == "概要设计"
        raw = (sdd / summary["full_result_ref"]).read_bytes()
        assert summary["result_digest"] == hashlib.sha256(raw).hexdigest()
        complete = json.loads(raw)
        assert summary["failures"] == [row for row in complete["checks"] if row["status"] == "FAIL"]
        if expected_code:
            refused = payload(invoke(sdd, "review-input", "--stage", "概要设计", *review_flags), 1)
            assert refused["failures"] == summary["failures"]
            assert "request" not in refused and "receipt" not in refused
            assert refused["result_digest"] == hashlib.sha256(
                (sdd / refused["full_result_ref"]).read_bytes()).hexdigest()
        assert summary["status"] == ("PASS" if expected_code == 0 else "FAIL")
        assert bool(summary["failures"]) == bool(expected_code)
        assert summary["summary"] == complete["summary"]
PY
then
    ok "两棵安装 Skill 实际启用 v2/summary，保留 v1 默认、上游正文与完整预检证据"
else
    bad "安装 Skill 的 v2/summary 实际入口或证据绑定失败"
fi

# design-pipeline 必须从仓库根/同级 skill 定位 archify；不能在
# docs/03-SDD/<需求>/diagrams 下使用 ../.claude 这个错误相对路径。
DP="$P/.agents/skills/design-pipeline/SKILL.md"
DP_DIAGRAMS="$P/.agents/skills/design-pipeline/references/business-flow-diagrams.md"
grep -q 'references/business-flow-diagrams.md' "$DP" \
    && ! grep -q 'ARCHIFY_ROOT=' "$DP" \
    && grep -q 'ARCHIFY_ROOT=.*\.agents/skills/archify' "$DP_DIAGRAMS" \
    && ok "design-pipeline 从仓库根定位 archify" \
    || bad "design-pipeline 缺少稳定 archify 定位"
! grep -q 'node \.\./\.claude/skills/archify' "$DP_DIAGRAMS" \
    && ok "design-pipeline 不再使用错误 ../.claude 路径" \
    || bad "design-pipeline 仍使用错误 ../.claude 路径"
grep -q '\.delivery\.json' "$DP_DIAGRAMS" \
    && ok "design-pipeline 持久化 archify delivery receipt" \
    || bad "design-pipeline 未持久化 delivery receipt"
for root in .agents .claude; do
    cmp -s "$SRC/skills/delivery-gate/references/performance-review.md" \
        "$P/$root/skills/delivery-gate/references/performance-review.md" \
        && ok "$root/delivery-gate 按需性能审查参考一致" \
        || bad "$root/delivery-gate 按需性能审查参考缺失或漂移"
done
DP_REVIEW="$P/.agents/skills/design-pipeline/references/review-workflow.md"
grep -q 'doc-gate review-input' "$DP_REVIEW" \
    && grep -q 'review-receipt.json' "$DP_REVIEW" \
    && grep -q 'request.mode=full|incremental' "$DP_REVIEW" \
    && ok "design-pipeline 通过 ReviewService 绑定实际送审输入" \
    || bad "design-pipeline 未接 ReviewService/receipt"
! grep -q '^```mermaid' "$P/docs/01-需求/_模板/业务流程设计.md" \
    && ok "业务流程模板不再默认诱导 Mermaid" \
    || bad "业务流程模板仍含默认 Mermaid 块"

if python3 "$SRC/tests/check-skill-routing.py"; then
    ok "用户可见的 skill 路由名可解析且平台写法完整"
else
    bad "用户可见的 skill 路由名存在歧义或无效引用"
fi

# repo-delivery 必须先做低成本分流，并精确定义会导致误升径的字段。
RD="$P/.agents/skills/repo-delivery/SKILL.md"
grep -q '^## 零阶段路线' "$RD" \
    && ok "repo-delivery 在深读上下文前先做零阶段分流" \
    || bad "repo-delivery 缺少零阶段快速分流"
grep -q '立即运行 `route-eval <根> --make-card' "$RD" \
    && grep -q '已有根因依据、最小影响面和回归办法时' "$RD" \
    && grep -q '首轮只看候选' "$RD" \
    && grep -q 'expand_paths' "$RD" \
    && grep -q 'mcp__agent-engineering__memory_recall' "$RD" \
    && grep -q '直接调用 Skill 一次' "$P/CLAUDE.md" \
    && grep -q 'PROJECT_STATUS_REQUIRED' "$P/.claude/skills/codebase-memory/SKILL.md" \
    && ok "repo-delivery 先裁决路线，按待决问题有界取证" \
    || bad "repo-delivery 缺少取证收敛或候选优先入口"
grep -q '只有正向证据才升径' "$RD" \
    && ok "repo-delivery 要求用正向证据升级路线" \
    || bad "repo-delivery 缺少防保守过度路由规则"
grep -q '不是源代码与测试目录的数量' "$RD" \
    && ok "modules 按独立边界而非目录计数" \
    || bad "modules 计数语义仍可能误升径"
grep -q '不是对话轮数或工具调用次数' "$RD" \
    && ok "sessions 按跨会话交接而非工具调用计数" \
    || bad "sessions 计数语义仍可能误升径"
grep -q 'route_fit=too_heavy' "$RD" \
    && grep -q 'route_override' "$RD" \
    && ok "无理由超配路线会被机械阻断" \
    || bad "repo-delivery 未说明超配路线阻断机制"
grep -q 'execution_profile' "$RD" \
    && ok "repo-delivery 消费机器可读执行深度" \
    || bad "repo-delivery 未消费 execution_profile"
grep -Eq 'intent_gaps=none. 要有明确需求或现有契约支撑' "$RD" \
    && grep -q '首次修改实现、配置或交付文档前' "$RD" \
    && grep -q '一两句即可' "$RD" \
    && grep -q '写入前确定的验收条件和必须保持的行为' "$(dirname "$RD")/references/evidence-closeout.md" \
    && ok "repo-delivery 写入前核实、轻量简报并按原验收收口" \
    || bad "repo-delivery 缺少写入前判断或验收对照"

DG="$P/.agents/skills/delivery-gate/SKILL.md"
DGREF="$P/.agents/skills/delivery-gate/references/review-evidence.md"
dg_bytes="$(wc -c < "$DG")"
if [ "$dg_bytes" -le 6144 ] \
    && grep -q 'references/full-receipt.md' "$DG" \
    && ! grep -q '^type: receipt' "$DG" \
    && cmp -s "$SRC/skills/delivery-gate/references/full-receipt.md" \
        "$P/.agents/skills/delivery-gate/references/full-receipt.md" \
    && cmp -s "$P/.agents/skills/delivery-gate/references/full-receipt.md" \
        "$P/.claude/skills/delivery-gate/references/full-receipt.md"; then
    ok "交付入口按需引用完整回执模板，两端均已安装"
else
    bad "回执模板重复进入主提示或安装引用缺失"
fi
grep -q 'receipt_detail=compact' "$DG" \
    && grep -q '不得扩成全仓库审查' "$DG" \
    && ok "delivery-gate 对轻路线保持紧凑验证预算" \
    || bad "delivery-gate 仍可能把轻路线扩成重型门禁"
grep -q '^### 代码评审取证顺序' "$DG" \
    && grep -q 'references/review-evidence.md' "$DG" \
    && grep -q 'stage=closeout' "$DGREF" \
    && grep -q 'purpose=review_required' "$DGREF" \
    && grep -q '第一次结构检索必须用' "$DGREF" \
    && grep -q 'check_index_coverage' "$DGREF" \
    && ok "delivery-gate 强制 Memory-first 与 Codebase-first 评审取证" \
    || bad "delivery-gate 仍允许代码评审直接 grep"
grep -q 'MCP 成功后不得再跑' "$DGREF" \
    && grep -q 'grep 扫记忆' "$DGREF" \
    && grep -q 'coverage 明示的' "$DGREF" \
    && grep -q 'partial/skipped/excluded 缺口' "$DGREF" \
    && ok "delivery-gate 限制评审文本回退且禁止重复检索" \
    || bad "delivery-gate 的评审回退边界不完整"

SR="$P/.agents/skills/security-review/SKILL.md"
grep -q 'stage=closeout' "$SR" \
    && grep -q 'purpose=review_required' "$SR" \
    && grep -q 'freshness barrier' "$SR" \
    && grep -q '第一次结构检索' "$SR" \
    && ok "security-review 直接入口复用统一评审取证顺序" \
    || bad "security-review 直接入口仍可能绕过 Memory/codebase"

# 所有会主动发现或核实代码结构的入口都必须显式禁止“先 grep 代码”。
CODE_DISCOVERY_SKILLS="repo-delivery systematic-debugging tdd reuse-research security-review delivery-gate spec-migrate task-handoff design-pipeline memory-capture codebase-memory memory-check"
for tool in $CODE_DISCOVERY_SKILLS; do
    skill="$P/.agents/skills/$tool/SKILL.md"
    if [ "$tool" = "delivery-gate" ]; then
        skill="$P/.agents/skills/delivery-gate/references/review-evidence.md"
    elif [ "$tool" = "memory-check" ]; then
        skill="$P/docs/memory/RULES.md"
    fi
    grep -Eq '结构检索先用|结构检索必须先用|第一次结构检索必须|第一次结构检索（含|定位现有接缝必须先用|STRUCTURAL 的第一次检索必须|grep 仅限字面量' "$skill" \
        && ok "$tool 固化 codebase-first 结构取证" \
        || bad "$tool 仍可能先 grep 代码"
done

for section in "$SRC/templates/agents-md-section.md" "$SRC/templates/claude-md-section.md"; do
    grep -q '只有正向证据才升径' "$section" \
        && grep -q 'execution_profile' "$section" \
        && ok "$(basename "$section") 固化轻量路由纪律" \
        || bad "$(basename "$section") 缺少轻量路由纪律"
done

# 两端自然语言与技能入口均保留实施前的用户确认。
grep -q -- '--plan-file' "$P/.claude/skills/repo-delivery/SKILL.md" \
    && grep -q '有当前范围裁决、适用冻结和评审凭证才汇报' "$P/.agents/skills/design-pipeline/SKILL.md" \
    && grep -q '同一文档集中修改后复核一次' "$P/.agents/skills/design-pipeline/SKILL.md" \
    && grep -q '汇报前立即核对计划范围' "$P/.claude/skills/design-pipeline/SKILL.md" \
    && grep -q '可再次查看、接口只返回一次' "$P/.agents/skills/design-pipeline/references/reviewer-issues.md" \
    && ok "计划交接复核范围与跨文档承诺" \
    || bad "计划交接检查缺失"
for guide in "$P/AGENTS.md" "$P/CLAUDE.md"; do
    grep -q '扩充现有前端或绘制原型草稿' "$guide" \
        && ok "$(basename "$guide") 在原型草稿阶段引导 UI 取证" \
        || bad "$(basename "$guide") 缺少原型草稿入口"
    grep -q '默认等用户确认方案再改代码' "$guide" \
        && ok "$(basename "$guide") 保留缺陷修复确认" \
        || bad "$(basename "$guide") 缺少缺陷修复确认"
    grep -Fq "首次结构检索前分别加载 \`systematic-debugging\` 或 \`delivery-gate\`" "$guide" \
        && ok "$(basename "$guide") 在自然语言排障和评审时先加载取证入口" \
        || bad "$(basename "$guide") 可能在加载排障或评审前先搜源码"
    grep -q '自然语言提出非平凡变更时也走' "$guide" \
        && grep -q '写入前先核实实际目标、现状、必须保持的行为和验收' "$guide" \
        && ok "$(basename "$guide") 自然语言任务保留写入前核实" \
        || bad "$(basename "$guide") 自然语言任务缺少写入前核实"
done
grep -Fq "MCP 未显示时先用 \`ToolSearch\`" "$P/CLAUDE.md" \
    && grep -q '仍不可用时说明原因，有界读源码' "$P/CLAUDE.md" \
    && ok "CLAUDE.md 在结构检索降级前先发现图谱工具" \
    || bad "Claude Code 缺少图谱工具发现或有界回退规则"
grep -q 'existing_images' "$P/.claude/skills/design-pipeline/references/ui-reference-workflow.md" \
    && grep -q '只重渲染受影响的状态' "$P/.agents/skills/design-pipeline/references/ui-reference-workflow.md" \
    && ok "两端 UI 设计复用现有截图并限制局部渲染" \
    || bad "UI 设计缺少已有截图复用流程"
for root in .claude .agents; do
    for tool in repo-delivery systematic-debugging; do
        skill="$P/$root/skills/$tool/SKILL.md"
        grep -q '默认等待用户确认方案后再修改代码或配置' "$skill" \
            && ok "$root/$tool 保留缺陷修复确认" \
            || bad "$root/$tool 缺少缺陷修复确认"
    done
done

python3 - "$P" <<'PY' \
    && ok "两端 Skills 绑定原问题与验收，泛化查询须用户明确要求" \
    || bad "已安装的定点取证和评审边界缺失"
from pathlib import Path
import sys

project = Path(sys.argv[1])
expectations = {
    "repo-delivery/SKILL.md": ("新增核查须对应原问题", "用户明确要求泛化查询后再查"),
    "codebase-memory/SKILL.md": ("先用 `ToolSearch` 查找 codebase-memory 的 `search_graph`",),
    "systematic-debugging/SKILL.md": ("根因已证实且直接影响明确时进入方案交付",
                                     "触发条件、实际入口和当前源码位置", "只作待核实线索"),
    "tdd/SKILL.md": ("目标行为断言在修复前因预期原因失败", "修复前已绿时",
                    "关键用例验证什么、未覆盖什么"),
    "reuse-research/SKILL.md": ("已有能力经核实满足约束时", "结束候选搜索，继续适用的依赖采用核验",
                               "已查 / 不可用 / 按范围跳过", "可能改变选型的证据时保持未决"),
    "delivery-gate/SKILL.md": ("围绕本轮 diff、原问题、已确认验收和直接影响",
                               "HIGH、CRITICAL 和交付阻断发现须检查反证", "禁止静默换模型"),
    "delivery-gate/references/review-evidence.md": ("筛出符合上述范围的候选", "同根因先合并再复核",
                                                  "已确认缺陷须有当前源码位置", "列为待核实线索",
                                                  "强制检查缺证时维持待验证"),
    "design-pipeline/SKILL.md": ("须对应已确认需求及其直接影响",),
    "design-pipeline/references/review-workflow.md": ("全文送审仍按这次已确认的任务范围",
                                                    "禁止静默换模型"),
    "design-pipeline/references/reviewer-issues.md": ("本轮待复核的已有问题",
                                                   "用户明确要求泛化查询后再纳入"),
    "security-review/SKILL.md": ("用户明确要求时才查询同类入口",),
    "security-review/references/source-review.md": ("当前宿主、工作区与实际加载入口",
                                                    "按实际注册项核对被调用的脚本或命令",
                                                    "文档或示例位置不降低其风险"),
}
for client in (".claude", ".agents"):
    for relative, markers in expectations.items():
        document = (project / client / "skills" / relative).read_text(encoding="utf-8")
        assert all(marker in document for marker in markers), (client, relative)
template = (project / "docs/01-需求/_模板/测试方案.md").read_text(encoding="utf-8")
assert "每条用例必须挂到验收项" in template
assert "只为本次已确认验收、直接受影响的行为或适用治理添加用例" in template
PY

memory_rules="$P/docs/memory/RULES.md"
grep -Eq '优先使用 .memory_recall. MCP' "$memory_rules" \
    && grep -q '现有取证未覆盖时，定向读取' "$memory_rules" \
    && ! grep -Eq '会话开始.*(优先读|必须先读)|改代码前执行增量巡检' "$memory_rules" \
    && ok "记忆规则按需取证与巡检" \
    || bad "记忆规则仍绕过预算或预读画像"

echo
echo "通过 $pass / 失败 $fail"
[ "$fail" = 0 ]
