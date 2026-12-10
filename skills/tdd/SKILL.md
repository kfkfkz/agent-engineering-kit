---
name: tdd
description: "为指定或关键行为按 RED→GREEN→REFACTOR 实施测试先行。"
license: MIT
metadata:
  source: "Adapted from mattpocock/skills tdd and improve-codebase-architecture"
---

# 测试先行

Claude Code 使用 `/tdd`，Codex 使用 `$tdd`。

先确定可观察行为、独立预期与项目验证门槛。定位现有接缝必须先用 `codebase-memory`，按当前工作树与 coverage 取证。缺陷根因不明时先诊断。

每个纵向切片先验证目标行为断言在修复前因预期原因失败，再做最小实现并复跑同一断言，最后整理。环境、构建或无关断言失败不能作为 RED。修复前已绿时，先核对复现条件和断言是否能区分缺陷行为。测试走稳定公共接口，预期值以已确认事实为准。优先使用真实系统接缝验证并发、失败和恢复。

难测、过度 mock 或散弹修改属于架构信号。公开契约或模块边界变化回到 `repo-delivery` 处理。在已有记录中用一行说明关键用例验证什么、未覆盖什么，并引用 RED/GREEN 结果。

本技能吸收 Matt Pocock 上游资料中 tdd 的公共接口、独立预期值和纵向切片思想，并参考其中 improve-codebase-architecture 的深模块、locality 与 deletion test 校准测试接缝；后二者是来源资料名，不是 AEK 可调用 skill。上游版权为 Copyright (c) 2026 Matt Pocock，按 MIT License 使用和改编；来源：`mattpocock/skills`。
