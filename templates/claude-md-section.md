## 项目记忆（坑与流程）

历史踩坑与流程经验沉淀在 [docs/memory/](docs/memory/)——规则见 [RULES.md](docs/memory/RULES.md)（kit 管辖），索引见 [README.md](docs/memory/README.md)：

- 跨项目协作准则见 `docs/memory/constitution.md`（首次安装种子、项目可编辑）；开始非平凡任务前阅读。它不替代用户指令、项目规范或 AEK 治理门禁；轻量任务仍按任务路由处理

- 自然语言提出非平凡变更时也走 `repo-delivery`。直接调用 Skill 一次，显式入口为 `/repo-delivery [任务描述]`。从候选模块生成 Route Card 并裁决，再展开源码、历史设计与测试。只有正向证据才升径，按 `execution_profile` 控制深度，复用既有 spec/SDD。
- 写入前先核实实际目标、现状、必须保持的行为和验收。
- 第一次结构检索必须先用 `codebase-memory` 绑定当前工作树和图谱。MCP 未显示时先用 `ToolSearch` 查找 codebase-memory 的 `search_graph`；仍不可用时说明原因，有界读源码。字面量、配置和 coverage 缺口可定向查找；切分支、更新或写入后重验。
- 自然语言要求查 Bug、排查异常或评审代码时，首次结构检索前分别加载 `systematic-debugging` 或 `delivery-gate`。缺陷先确认触发条件、实际入口和根因证据，再给出最小修复与回归方式。默认等用户确认方案再改代码；已明确授权直接修复时继续执行。
- 新依赖、外部集成、通用组件或关键选型先用 `reuse-research`，形成采用/扩展/组合/自建的证据化决策
- 认证授权、外部输入、敏感操作、依赖或 Agent 配置变更使用 `security-review`；高危结论必须有利用路径并做对抗式复核
- 扩充现有前端或绘制原型草稿时，先用 `design-pipeline` 的 UI 取证定位当前页面源码和已有截图，再设计改动。正式设计沿原门禁确认。代码交付或用户点名时立即载入 `delivery-gate`，复用已得证据。无回执不得声称交付通过。
- 已有 `.specify/specs` 先用 `spec-migrate` 检查；只有明确要求时才增量迁移，待核验标记不等于设计完成
- 项目建有 `docs/03-SDD/` 时，功能的设计交付物（业务流程设计/详细设计/API/验收）以其版本目录为载体
- 任务中断或跨 Agent/会话移交时使用 `task-handoff`，以当前源码和权威 spec 复核交接内容
- 查旧需求、历史方案或经验先调用 `memory_recall` MCP。工具延迟加载时用 `ToolSearch` 找到它；按 `repo-delivery` 的取证约定复用或降级。
- bug 修复人工审核通过后，将原因/影响范围/修复方案整理为新 pitfall 条目入库
- 环境操作、测试数据、可执行测试流程放 `docs/memory/playbooks/`
- 功能验收通过后，按 RULES.md 的功能蒸馏清单沉淀核心流程与环境信息（跨 Agent 记忆区）
- 记忆触发：用户说"记一下/沉淀记忆"等，或任务收尾（功能验收/bug 修复完成）时，执行记忆捕获（memory-capture 技能）：提取候选 → 起草 → 用户确认 → 入库 docs/memory
