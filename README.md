# Agent Engineering Kit（aek）

让 Claude Code、Codex 等 Coding Agent 在现有仓库中按工程规则完成开发：先理解项目，再按任务复杂度选择流程，最后用审查和验证证据交付。

AEK 将 Skills、项目记忆、代码图谱接入和可重复执行的门禁安装到你的项目。适合持续维护的存量系统，也能用于新项目；日常通常只需要一个入口：`repo-delivery`。

[快速开始](#快速开始) · [使用指南](USAGE.md) · [设计与架构](overview.md) · [版本记录](CHANGELOG.md)

## 能做什么

- **按任务大小控制流程**：局部修复走轻量路径，跨模块或长期任务再进入设计与任务拆分；安全、数据和兼容风险独立追加审查。
- **先取得项目事实**：历史决策和经验优先查 Memory MCP；符号、调用链和影响范围优先查代码图谱，代码更新后重新确认索引。
- **让设计和实现接得上**：按需生成需求、设计、任务和测试文档，追踪评审问题与上游变化；业务流程图由 archify 生成。
- **凭证随版本变化**：代码、文档、策略或证据变化后，重新检查相关结论；中断任务先核验进度和提交状态再继续。
- **安全审查留下可复核证据**：依赖采用前核对公告与兼容性，交付时复核真实解析版本和发布物；安全发现的修复、独立复验、审批和关闭分别记录。

当前代码版本为 **1.1.0**。稳定发布以 [GitHub Releases](https://github.com/kfkfkz/agent-engineering-kit/releases) 为准，完整变化见 [Changelog](CHANGELOG.md)。

**1.1.0 优先降低日常开发和评审的默认 Token 消耗。** 专项资料按需加载，送审合并预检并支持紧凑输出，长材料可按摘要回查。Memory MCP 可复用同会话已持有的正文。详见[使用指南](USAGE.md)。

安全机械入口 `security-check` 提供只读 evaluate/report/doctor/plan。可选扫描器不自动安装或下载；固定工具执行需可信宿主明确配置、采用与授权，普通 CLI/MCP 不授予扫描、审批或关闭权限。用户仍通过 `security-review` 获得定向审查与补验建议，详见[使用指南](USAGE.md#安全审查与依赖治理)。

## 快速开始

需要 **Python 3.10+**。从 [Releases](https://github.com/kfkfkz/agent-engineering-kit/releases) 选择正式稳定标签。下面以 v1.1.0 为例。

```bash
git clone --branch v1.1.0 --depth 1 https://github.com/kfkfkz/agent-engineering-kit.git
cd agent-engineering-kit
```

### 1. 安装到项目

Linux / macOS / WSL：

```bash
./install.sh /path/to/your-project
```

原生 Windows，在 AEK 目录下用 PowerShell：

```powershell
python -m installer "D:\code\your-project"
```

基础安装在取得 AEK 源码后可离线执行。安装器管理自己的资源，并保留用户记忆和根指引的非受管内容；首次安装还会在 `docs/memory/constitution.md` 提供一份可编辑的通用协作宪章种子，已有宪章不会被覆盖，卸载也会保留。

多仓库工作区中，建议从目标仓库打开 Codex 会话，使用仓库自身的 Skill。若父级工作区专用于一个项目，也可以显式公开该项目的 Skill：

```bash
./install.sh --codex-root /path/to/workspace /path/to/workspace/your-project
```

Windows 的等价方式是 `python -m installer --codex-root "D:\code" "D:\code\your-project"`。
POSIX 默认使用受管技能链接；Windows 默认复制，不要求符号链接权限。

### 2. 按需启用增强能力

| 能力 | 依赖与接入 |
| --- | --- |
| 代码结构、调用链与影响分析 | `--with-codebase-memory` 安装或配置 codebase-memory MCP；此步骤需要联网 |
| 项目文档与记忆的语义检索 | 安装可选依赖 `zvec`；索引和查询细节见[使用指南](USAGE.md#项目记忆与代码图谱) |
| archify 交互图表 | Node.js ≥18；自动截图还需要 Chrome/Chromium |

例如，安装时同时接入代码图谱：

```bash
./install.sh --with-codebase-memory /path/to/your-project
```

安装后重新打开目标项目的 Agent 会话，让 Skills 和 MCP 配置生效。安装检查只能证明配置状态；首次使用时，Agent 还会核对工具是否可见、仓库是否已索引以及图谱是否覆盖当前代码。

Claude Code 的项目 Hook 将项目发现和符号查询分开。仅调用 `list_projects` 或查看架构后，首次大范围搜索代码符号仍会提示先用 `search_graph`。工具未显示时用 `ToolSearch(query="search_graph")` 发现全名。图谱不可用或缺少覆盖时可定向读源码。单条搜索被拦后，改成简单的只读组合搜索最多再拦一次。

连续取证约 8、16 次或约 3 分钟无可见进度时提醒简报。第 24 次起遇到明确只读的文件查看或搜索时暂停一次，与同次图谱提醒合并。可见汇报或编辑后重新计数。构建、测试、写入和用途不明的组合命令不因这一阈值暂停。计数无法判定汇报质量或授权。

确认、拒绝、追问及部分授权由 Agent 结合上下文判断。Hook 只提示复用同一工作树的有效证据，不判定授权或拦截评审。当前轮内，简单的 `cat`、`head`、`tail` 重复查看同一未变文件时最多拦一次。重复验证命令只提醒核对上次结果。

Hook 按最近一次可见请求的输入量估算上下文，包含缓存读取和写入。达到 15 万 Token 提醒复用，30 万在下一次用户输入时提示阶段交接和 Claude Code 内置命令 /compact，50 万提示过载。同档不重复提醒，不会自动清空会话。

同轮取证结果重叠、出现跨表或递归扫描迹象时只提醒核对已有证据和范围。对可识别的 Arthas 挂载及服务重启，同目标连续失败两次后，Claude Hook 在本轮拒绝继续重试。下一轮由 Agent 重新核对授权与方案。无法识别的脚本、缺失或截断的回传依赖 Agent 主动止损。只读检查不受此限制。

Hook 需要 `python3`，只在本机处理工具事件和最多 64 KiB 的新增会话记录。`~/.cache/aek/research/` 按会话保存计数、时间、阶段标记和摘要，不保存命令、正文或工具输出。可在启动 Claude Code 前设置 `AEK_RESEARCH_GUARD=off` 停用。Codex 继续使用原有指引。

### 3. 开始一个任务

Claude Code：

```text
/repo-delivery 为订单列表增加 CSV 导出，沿用当前筛选和数据权限，最多导出 5 万条。
```

Codex：

```text
$repo-delivery 为订单列表增加 CSV 导出，沿用当前筛选和数据权限，最多导出 5 万条。
```

也可以描述缺陷，例如“支付回调重试时偶发重复扣减库存，请定位并修复”。只想做设计时，在请求中加上“本轮不要编码”。

Agent 会按范围完成取证、实现和验证。需要人工确认时，给出结论与签核人即可；随后由 Agent 记录并继续流程。

## 任务会走多深

| 路线 | 典型范围 | 工作深度 |
| --- | --- | --- |
| Direct | 文案、格式等局部无行为修改 | 修改与针对性验证 |
| Bounded | 明确、局部、可逆的小功能或缺陷 | 简短验收、必要测试与快速审查 |
| Standard | 跨模块、公共契约变化或实质不确定性 | 影响分析、适用设计、计划与审查 |
| Initiative | 多仓库、长期或多团队协作 | 完整 SDD、工作单元拆分与集成验证 |

工作量与风险分别判断。例如，一行认证修改可以保持轻量流程，同时完成必要的安全审查。SQL/ORM 变化先做适配目标数据库的低成本初查，有规模或热点风险再深入。

## 专项入口

通常让 `repo-delivery` 自动调度；目标明确时也可单独使用：

| 目的 | Skill |
| --- | --- |
| 理解代码结构与影响范围 | `codebase-memory` |
| 生成、评审与推进设计文档 | `design-pipeline` |
| 定位故障 / 测试先行实现 | `systematic-debugging` / `tdd` |
| 技术选型 / 安全审查 | `reuse-research` / `security-review` |
| 审查与验证交付结果 | `delivery-gate` |
| 交接任务 / 迁移 Spec Kit 文档 | `task-handoff` / `spec-migrate` |
| 巡检 / 沉淀项目记忆 | `memory-check` / `memory-capture` |

Claude Code 使用 `/技能名`，Codex 使用 `$技能名`。CLI 命令由 Agent 在内部执行；用户继续任务的入口仍是 Skill。

## 维护安装

在 AEK 源码目录运行：

```bash
./install.sh --doctor /path/to/your-project     # 检查安装
./install.sh --update /path/to/your-project     # 从当前 AEK 源码更新
./install.sh --uninstall /path/to/your-project  # 移除受管资源，保留用户记忆
```

Windows 将 `./install.sh` 替换为 `python -m installer`。升级源码版本、SVN 接入、修复与中断恢复见[使用指南](USAGE.md#更新检查与卸载)。

## 进一步阅读

- [使用指南](USAGE.md)：安装选项、检索能力、文档流程、文件所有权、团队协作与故障处理。
- [AEK Overview](overview.md)：设计目标、架构和适用边界。
- [Changelog](CHANGELOG.md)：各版本能力与兼容性变化。
- [CI](https://github.com/kfkfkz/agent-engineering-kit/actions)：Ubuntu 与原生 Windows 验证，包括安装生命周期、CLI/MCP、文档门禁和行为回归。

MIT License，见 [LICENSE](LICENSE)。第三方组件与思想来源见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
