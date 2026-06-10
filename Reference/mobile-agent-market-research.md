# Mobile / Phone GUI Agent 市场调研与对比

调研日期：2026-06-10  
当前项目：Open-AutoGLM  
已放入本项目的外部参考仓库：`x-plug-mobileagent/`，来源 `https://github.com/x-plug/mobileagent`

## 结论先行

如果以 AutoGLM 为参照，现在市面上最值得关注的不是单一竞品，而是三类东西：

1. **手机自动化工程框架**：Mobilerun / Droidrun、MobileUse、AppAgent。这类更像“把任意 LLM 接到手机上跑任务”的工具链。
2. **GUI 专用模型 + Agent 系统**：X-Plug Mobile-Agent / GUI-Owl、MobiAgent / MobiMind、AgentCPM-GUI、UI-TARS。这类更像“训练过 GUI 操作能力的模型或模型家族”。
3. **评测基准与研究环境**：AndroidWorld、SPA-Bench、MobileAgentBench、AndroidLab 等。这类不直接替代 AutoGLM，但决定了大家怎么比较能力。

AutoGLM 的差异点在于：它同时给了 **专门的手机模型 AutoGLM-Phone-9B / Multilingual** 和 **可直接接手机的 Phone Agent 框架**，并且对中文手机应用、Android / HarmonyOS 和第三方 API 服务接入做得比较完整。其它方案要么更工程化、要么更研究化、要么更通用 GUI 化。

## 核心候选对比

| 项目 | 定位 | 支持设备 / 平台 | 模型路线 | 主要优势 | 主要短板 | 更适合的使用场景 |
|---|---|---|---|---|---|---|
| **AutoGLM / Open-AutoGLM** | 开源手机 Agent 模型 + 框架 | Android、HarmonyOS；项目也有 iOS 配置文档 | AutoGLM-Phone-9B / Multilingual，可用自部署或 API | 中文手机 App 适配强；ADB/HDC 链路完整；模型和执行框架一起给 | 模型服务部署成本较高；生态仍偏 AutoGLM 自身 | 中文手机助手、真实手机任务、研究复现、二创 |
| **X-Plug Mobile-Agent** | GUI Agent 家族 | 手机、PC、泛 GUI；仓库含 Mobile-Agent v1/v2/v3/v3.5、Mobile-Agent-E、PC-Agent、GUI-Critic、UI-S1 | GUI-Owl / Mobile-Agent 系列，偏 GUI 专用模型与多 Agent | 研究体系完整；迭代快；覆盖 mobile + desktop + tool use；MIT | 子项目多，工程入口分散；要先选版本和推理方式 | GUI agent 研究、benchmark 对比、跨平台 GUI 自动化探索 |
| **Mobilerun / Droidrun** | LLM-agnostic 手机自动化框架 | Android、iOS；本地设备、云手机、托管真机 | 不绑定模型，支持 OpenAI、Anthropic、Gemini、Ollama、DeepSeek、OpenRouter、OpenAI-compatible | CLI / Python API / Docker / Cloud 都有；工程产品化强；支持 a11y tree + screenshot、trace、custom tools | 本身不是 GUI 专用模型；能力很依赖所接模型和 app cards | QA、数据提取、批量手机自动化、产品化 mobile workflow |
| **MobiAgent** | 可定制 mobile agent 系统 | Android、Harmony；支持 unified runner | MobiMind、AgentRR、MobiFlow；也可跑 AutoGLM、UI-TARS、Qwen-VL、Gemini 等 | 支持纯端侧推理方向；有用户画像记忆、经验记忆、多任务、GraphRAG 等模块 | 系统较复杂，部署和评测成本高 | 端侧/隐私场景、模型对比实验、复杂移动任务研究 |
| **MobileUse** | Android GUI agent 框架 | Android，ADB；AndroidWorld / AndroidLab | 基于多模态 LLM/VLM，官方说明基于 Qwen2.5-VL，强调层级反思、多 Agent、主动探索 | 轻量、开源、面向 AndroidWorld/AndroidLab；思路清晰 | 项目较新，生态小；主要 Android | Android 自动化实验、benchmark 验证、反思式 agent 研究 |
| **AppAgent / AppAgentX** | 早期多模态手机 Agent 框架 | Android 真机 / 模拟器 | GPT-4V 或 Qwen-VL；先探索/示范生成 app 知识库，再执行 | 方法直观；不需要 app 后端接口；MIT；社区认知度高 | 比较老；强依赖 GPT-4V 类模型；需要探索/示范阶段，泛化和稳定性有限 | 学习手机 agent 基础架构、特定 app 自动化 PoC |
| **AutoDroid** | 研究型 Android 任务自动化 | Android；基于 DroidBot | LLM + app/domain knowledge | 论文和代码清楚，适合理解早期方法 | 更新较慢；更像研究基线，不像现成产品 | 研究参考、复现旧基线、理解 DroidBot + LLM 路线 |
| **AgentCPM-GUI** | 端侧 Android GUI agent 模型 | Android；强调 on-device | RFT 强化推理、小动作空间 JSON | 中文/英文 app；端侧效率；Apache-2.0 | 更偏模型/演示，工程框架不如 Mobilerun/AutoGLM 完整 | 端侧模型评估、低 token 动作空间设计 |
| **UI-TARS** | 通用 GUI agent 模型 | 桌面、浏览器、虚拟环境，也覆盖 mobile benchmark | 原生 GUI 多模态模型，UI-TARS-1.5 / 2 | GUI benchmark 能力强；模型影响力大；Apache-2.0 | 不是手机自动化产品框架；落地手机需要额外执行层 | 选 GUI 专用模型、做跨平台 GUI agent 对比 |

## GitHub 活跃度快照

数据通过 GitHub API 查询，时间为 2026-06-10。Star / fork 会持续变化，只用于判断生态热度。

| Repo | Stars | Forks | License | 最近 push |
|---|---:|---:|---|---|
| `zai-org/Open-AutoGLM` | 25,478 | 3,972 | Apache-2.0 | 2026-03-06 |
| `X-PLUG/MobileAgent` | 8,808 | 884 | MIT | 2026-05-14 |
| `droidrun/mobilerun` | 8,526 | 900 | MIT | 2026-06-08 |
| `bytedance/UI-TARS` | 10,899 | 816 | Apache-2.0 | 2026-01-27 |
| `TencentQQGYLab/AppAgent` | 6,770 | 752 | MIT | 2025-03-19 |
| `IPADS-SAI/MobiAgent` | 1,837 | 230 | Apache-2.0 | 2026-05-28 |
| `OpenBMB/AgentCPM-GUI` | 1,375 | 132 | Apache-2.0 | 2026-01-11 |
| `MobileLLM/AutoDroid` | 475 | 68 | MIT | 2024-03-22 |
| `MadeAgents/mobile-use` | 158 | 10 | MIT | 2026-05-07 |

## 关键区别

### 1. “模型”与“执行框架”的分工不同

AutoGLM 和 AgentCPM-GUI 更像“有专门手机 GUI 操作模型的方案”。Mobilerun 更像“手机执行层 + LLM 接入层”，它不押注某一个模型。X-Plug Mobile-Agent 和 MobiAgent 则同时做模型、agent 结构、评测和工具链，研究味更重。

### 2. 感知输入不一样

常见输入有三种：

- **截图 only**：更通用，任何 app 都能看，但定位和稳定性依赖视觉 grounding。
- **Accessibility / UI tree + screenshot**：更工程化，定位更稳，但遇到 WebView、游戏、权限页、部分自绘 UI 会掉信息。
- **截图 + OCR + 历史轨迹 + app knowledge**：更适合长任务，但上下文管理和成本更高。

AutoGLM 偏 VLM 屏幕理解 + ADB/HDC 执行。Mobilerun 明确强调 accessibility tree + screenshot。AppAgent 依靠探索/示范阶段生成 app 文档。MobileUse、MobiAgent、Mobile-Agent 系列更强调反思、记忆、多 Agent 或 GUI 专用模型。

### 3. 中文场景差异明显

AutoGLM 的公开定位里明确区分中文优化的 `AutoGLM-Phone-9B` 和多语言版。SPA-Bench 也把中文 app 纳入评测维度，说明“中文真实手机 app”已经是一个单独竞争点。  
如果目标是美团、微信、携程、大众点评、小红书这类中文 app，AutoGLM、MobiAgent、AgentCPM-GUI 往往比纯英文研究 demo 更值得优先试。

### 4. 产品化程度差异

- **最快拿来自动化设备**：Mobilerun / Droidrun，CLI、Python API、Docker、Cloud、trace 都比较齐。
- **最快跑 AutoGLM 模型体验**：Open-AutoGLM，已有 Phone Agent 框架和 API / 自部署说明。
- **最适合研究 SOTA GUI agent**：X-Plug Mobile-Agent、UI-TARS、MobiAgent。
- **最适合读懂早期方法**：AppAgent、AutoDroid。

## 对 AutoGLM 项目的启发

1. **可以借鉴 Mobilerun 的产品层设计**：CLI / Python API / trace / custom tools / cloud phone 这条线很适合把 AutoGLM 从 demo 变成可运营工具。
2. **可以借鉴 AppAgent 的 app knowledge 思路**：对固定业务 app，先探索/人工示范生成知识库，可能比每次纯视觉推理更稳。
3. **可以借鉴 MobileUse / MobiAgent 的反思和记忆模块**：复杂长任务需要 progress tracking、失败反思、经验重写。
4. **可以借鉴 X-Plug 的多版本研究体系**：把 phone、desktop、tool use、critic/evaluator 拆成子模块，有利于横向扩展。
5. **评测建议不要只看 AndroidWorld**：SPA-Bench 覆盖 340 个任务、66 个 app、中文/英文、单 app/跨 app，更接近中文真实手机 agent 需求。

## 推荐验证路线

如果接下来要真正做技术选型，我建议按这个顺序试：

1. **AutoGLM baseline**：先用当前仓库跑 3-5 个中文 app 任务，记录成功率、步数、token、失败点。
2. **Mobilerun 工程对照**：用同一台 Android 或 iOS 设备跑相同任务，看 a11y tree + screenshot 工程链是否更稳定。
3. **X-Plug Mobile-Agent 对照**：从 `x-plug-mobileagent/Mobile-Agent-v3.5/` 或官方在线 demo 入手，不要一上来混跑所有子项目。
4. **MobiAgent / MobileUse 研究对照**：针对 AndroidWorld / AndroidLab 任务，比较反思、记忆、多 Agent 对长任务的帮助。
5. **固定 app 场景加 app knowledge**：如果目标是某几个 app，实验 AppAgent 式探索文档或 Mobilerun app cards。

## 来源

- AutoGLM / Open-AutoGLM: https://github.com/zai-org/Open-AutoGLM
- AutoGLM project page: https://xiao9905.github.io/AutoGLM/
- X-Plug Mobile-Agent: https://github.com/x-plug/mobileagent
- Mobilerun / Droidrun: https://github.com/droidrun/mobilerun
- MobiAgent: https://github.com/IPADS-SAI/MobiAgent
- MobileUse: https://github.com/MadeAgents/mobile-use
- AppAgent: https://github.com/TencentQQGYLab/AppAgent
- AppAgent project page: https://appagent-official.github.io/
- AutoDroid: https://github.com/MobileLLM/AutoDroid
- AutoDroid project page: https://autodroid-sys.github.io/
- AgentCPM-GUI: https://github.com/OpenBMB/AgentCPM-GUI
- UI-TARS: https://github.com/bytedance/UI-TARS
- AndroidWorld: https://openreview.net/forum?id=il5yUQsrjC
- SPA-Bench: https://ai-agents-2030.github.io/SPA-Bench/
