# mermaid-view 功能设计：本地预览 / 语法纠正 / AI 生成

版本：v1 设计稿（2026-10-28）
范围：仅设计，不含实现，本轮代码零改动。

---

## 1. 现状评估

### 1.1 现有功能清单

| 功能 | 位置 | 说明 |
|---|---|---|
| Markdown → HTML 服务端渲染 | `md_parser.py` | 手写解析器，零第三方依赖：标题 / 引用 / 分隔线 / 围栏代码块 / 表格（含对齐）/ 嵌套无序列表 / 段落 / 行内（粗斜体、行内代码、图片、链接） |
| HTTP 服务 | `md_server.py` | stdlib http.server，端口 8765；GET 静态文件，POST `/render` |
| Mermaid 渲染 | `static/mermaid.min.js` v11.16.0 | 本地 bundle，不依赖外网 CDN；前端对 `pre.mermaid` 逐块 `mermaid.render` |
| 双栏实时预览 | `static/index.html` | 300ms 防抖实时渲染（可关）、立即渲染按钮、Ctrl+S 触发 |
| 状态反馈 | `static/index.html` | Mermaid 就绪 / 渲染成败计数徽标；解析错误、单图渲染失败红色提示 |
| 其他 | `proxy.bat`、`Temp_check_server.py` | git 代理开关；`<br/>` 转义的手测脚本（临时文件） |

### 1.2 与三个目标功能相关的现状短板

1. **无法访问本地文件**：内容只能粘贴，无打开 / 保存 / 文件监听；浏览器端 `input[type=file]` 拿不到绝对路径，文件读写必须由服务端提供 API。
2. **无语法检查**：错误只在渲染时由 `mermaid.render` 抛出（`index.html:274-279`），无行号、无定位、无修复建议；mermaid 自身 parse 报错的行号信息也不可靠，需自建 lint。
3. **无 AI 接入**：无出站请求能力，无配置与 Key 管理。
4. **架构约束（改造前必须处理）**：
   - `md_server.py:88` 是单线程 `HTTPServer` —— 加入 AI 调用（秒级阻塞）和文件轮询后会卡死全部请求，必须换 `ThreadingHTTPServer`。
   - 监听 `0.0.0.0` —— 一旦开放文件读写 API，必须默认收紧为 `127.0.0.1`。
   - 编辑器是裸 textarea：无行号、无高亮、无法内联标注诊断，限制语法纠正的交互上限。
   - `md_parser.py:99` 仅在"无 HTML 标签"时才转义，配合 `securityLevel: 'loose'`（`index.html:198`），预览区可被注入任意 HTML；本地工具风险低，但 AI 生成内容也走同一路径，一并收紧。

---

## 2. 总体设计原则

- **零依赖延续**：服务端继续 stdlib-only（AI 请求用 `urllib.request`）；前端资源一律本地 vendor（沿用 `mermaid.min.js` 模式），不引 CDN、不引 node 构建链。
- **本地优先**：文件、配置、API Key 全部留在本机；Key 只存服务端，前端不经手。
- **mermaid.parse 是最终裁判**：Python lint 负责"渲染前预检 + 可执行的修复"，前端 `mermaid.parse()` 负责权威验证，二者互补。
- **分三期交付**，每期独立可用：① 本地文件预览 → ② 语法检查与纠正 → ③ AI 生成。

---

## 3. 功能一：流程图本地预览（打开 / 保存 / 外改监听）

### 3.1 目标场景

1. 命令行 `python md_server.py path/to/a.md` 直接打开本地文件预览；
2. 在 VSCode 等外部编辑器里改文件，本页面自动刷新预览（监视模式）；
3. 在本页面编辑后保存回原文件；支持 .md 全文渲染与 .mmd 纯图渲染。

### 3.2 服务端文件 API（新增 `file_service.py`）

| 端点 | 方法 | 入参 | 出参 | 说明 |
|---|---|---|---|---|
| `/api/file` | GET | `?path=` | `{content, mtime, size}` | 读文件（UTF-8，剥离 BOM） |
| `/api/file` | POST | `{path, content, base_mtime?}` | `{ok, mtime}` | 写回；`base_mtime` 不一致返回 409 冲突 |
| `/api/file/stat` | GET | `?path=` | `{mtime, size}` | 轮询用，不传内容 |
| `/api/browse` | GET | `?path=` | 目录列表 | 页内目录浏览器（限 allowed_roots） |
| `/api/recent` | GET/POST | — | 最近文件列表 | 持久化到 config.json |

安全约束：
- `allowed_roots` 白名单（config.json 配置，默认项目根目录）；`resolve()` 后必须 `is_relative_to(root)`（复用 `md_server.py:38` 静态文件已有的套路）；
- 仅允许 `.md / .markdown / .mmd / .txt` 后缀；
- 服务默认绑定 `127.0.0.1`，config 可显式开 `0.0.0.0`。

### 3.3 打开文件的三个入口（统一走同一打开管线）

1. **CLI 直开**：`python md_server.py a.md` → 前端按 `?file=` 参数加载（最常用，零 UI 成本）；
2. **页内目录浏览器**：浏览器拿不到本地绝对路径，这是纯 Web 方案下通用的"打开"入口（弹窗浏览 allowed_roots 内目录）；
3. **拖拽**：拖 .md/.mmd 进窗口 → File API 读内容（无路径，标记"未关联文件"，保存时走另存为）。

### 3.4 外部修改监听（监视模式）

- 前端每 1.5s 轮询 `/api/file/stat` 比对 `mtime + size`（Windows 下轮询比 inotify 类方案稳，且不引 watchdog 依赖）；
- 外部修改时：编辑器无未保存改动 → 静默重载；有未保存改动 → 顶栏黄条"文件已被外部修改 [重新加载] [保留我的]"；
- 工具栏监视开关，默认开。

### 3.5 保存与脏状态

- `beforeunload` 拦截未保存改动；Ctrl+S = 回写原文件；无关联文件时弹另存为（目录浏览器 + 文件名输入）；
- `.mmd` 文件进入**纯 Mermaid 模式**：整文件视为单图渲染，不包 Markdown 外壳。

---

## 4. 功能二：语法检查与纠正

### 4.1 定位

- **检查（lint）**：渲染前给出行级诊断，点击定位到代码行；
- **纠正（fix）**：确定性规则一键安全修复；不确定的只给候选建议。

### 4.2 新增模块 `mermaid_lint.py`（纯 Python）

```python
Diagnostic = {rule_id, severity, line, col, message, suggestion, auto_fixable}
LintRule   = {id, severity, check(code) -> list[Diagnostic]}

lint(code) -> list[Diagnostic]        # 全规则检查
fix(code)  -> (new_code, applied[])   # 仅应用 auto_fixable 的规则
```

配套：`md_parser.py` 新增 `extract_mermaid_blocks(md) -> [{index, code, doc_start_line}]`，让 lint / fix / render 三方共用同一切块逻辑，保证行号一致。

### 4.3 首批规则（按中文用户高频错误排序）

| 优先级 | 规则 | 示例 → 修复 | auto_fixable |
|---|---|---|---|
| P0 | 全角标点/全角空格 | `A：B`、`（）`、`“”`、`；` → 半角 | ✓ |
| P0 | 节点 id 含中文/空格/连字符 | `开始[开始]` → `start["开始"]`（自动改名 + 全文引用替换） | ✓ |
| P0 | 括号不配对 | 行级计数 `[ ] { } ( )` | ✗（给定位） |
| P1 | 缺图类型声明 | 首行非 flowchart/sequenceDiagram/… → 补 `flowchart TD` | ✓ |
| P1 | 保留字做 id | `end` / `o` / `x` → 建议改名 `eNd` 等 | ✓ |
| P1 | subgraph 无 end | 计数配对 | ✗ |
| P1 | 边语法笔误 | `->` → `-->`；em dash `—` → `--`；`A --"标签"--> B` → `A -- "标签" --> B` 或 `A -->|标签| B` | ✓ |
| P2 | `#` 当注释 | `# 注释` → `%% 注释`（mermaid 注释是 `%%`） | ✓ |
| P2 | direction 值校验 | 仅 TD/TB/LR/RL/BT；`TD` 归一为 `TB` | ✓ |
| P2 | 重复 id 定义冲突 | 警告 | ✗ |
| P2 | sequenceDiagram 箭头语义 | `->` 与 `->>` 区分提示 | ✗ |

### 4.4 交互设计

- **一期（textarea 不动）**：编辑器下方"诊断面板"列出全部问题（规则 / 行号 / 消息 / 建议），点击条目 → textarea 选中该行并滚动定位；工具栏"一键修复" → 服务端 `fix` → 前端弹 diff 预览（只允许改 mermaid 块内部，文档其余部分不动）→ 确认后替换文档。
- **二期（可选升级）**：vendor 一份 CodeMirror 6（约 300KB 本地 bundle，与 mermaid.min.js 同模式），获得行号、语法高亮、gutter 诊断标记与内联波浪线；textarea 保留为降级方案。
- **验证闭环**：修复后的代码先过前端 `mermaid.parse()`，通过才回填；状态徽标扩展为"N 图正确 / M 图有错"。

### 4.5 端点

```
POST /api/lint   {markdown, fix?: bool}
→  {blocks: [{index, doc_start_line, diagnostics: [...]}],
    fixed_markdown?: "...", applied?: [...]}
```

### 4.6 测试

`Temp_check_server.py` 演进为 `tests/`：每条 lint 规则至少 3 个用例（正 / 反 / 边界），md_parser 加渲染快照回归。

---

## 5. 功能三：AI 自动生成流程图

### 5.1 交互形态

1. **AI 生成**：工具栏按钮 → 弹窗输入自然语言（可"从编辑器选取需求文本"）→ 选图类型（自动 / flowchart / sequence / …）→ 生成；
2. **AI 修复**：某图渲染失败时，错误卡片上出现"用 AI 修复此图"，携带代码 + lint 诊断 + mermaid 报错发送；
3. **AI 优化**（P2）：对已有图下达"简化 / 加配色 / 换方向"等指令。

弹窗左右布局：左侧代码、右侧实时预览（复用现有渲染管线）；确认后"插入到光标处 / 替换原图"。

### 5.2 服务端（新增 `ai_provider.py`）

- **Provider 抽象**：`AIProvider.chat(messages, **kw) -> str`；一期只实现 OpenAI 兼容协议（`POST {base_url}/chat/completions`），用 stdlib `urllib.request` —— GLM / DeepSeek / Kimi / 本地 Ollama 全兼容，零新依赖；
- **配置**：`config.json`（进 .gitignore）：

  ```json
  {
    "ai":   {"base_url": "...", "api_key": "...", "model": "...",
             "temperature": 0.3, "timeout_s": 60, "proxy": ""},
    "file": {"allowed_roots": ["D:/PythonProject/mermaid-view"]},
    "server": {"host": "127.0.0.1", "port": 8765}
  }
  ```

  另附 `config.example.json` 模板；前端设置弹窗可改，含"测试连接"；
- **代理**：读取 config 的 `ai.proxy` 或环境变量 `HTTP(S)_PROXY`（`proxy.bat` 表明本机走 `127.0.0.1:7897`，AI 出站大概率需要）；
- `md_server.py:88` 同步改 `ThreadingHTTPServer`（AI 请求秒级阻塞，不换必卡死）。

### 5.3 端点

```
POST /api/generate
// 请求
{"action": "generate | repair | optimize",
 "instruction": "描述登录流程，含失败重试",
 "diagram_type": "auto",
 "current_code": "…（repair 时）",
 "error_context": "…（mermaid 报错 / lint 诊断）"}
// 响应
{"code": "flowchart TD\n…", "diagnostics": [...], "raw": "模型原始输出"}
```

服务端职责：拼 system prompt → 调 LLM → 正则抽取 ```mermaid 块 → 本地跑 lint → 返回 code + diagnostics（前端再用 `mermaid.parse` 终审）。Key 只在服务端使用。

### 5.4 Prompt 设计要点（system prompt 模板，随 action 切换）

- 只输出一个 ```mermaid 代码块，无任何解释文字；
- **节点 id 一律英文，标签可中文**（规避"中文 id"这一最难自动修复的问题，与 lint 规则形成双保险）；
- 声明 Mermaid 11 语法约束：不用已废弃写法、subgraph 必须 end、含引号标签的转义规范；
- `repair`：把 lint 诊断与 mermaid 原始报错原文注入上下文，要求只改错处、保持原有结构；
- `generate`：节点数适中（≤15）、分支完整（含异常路径）；内嵌 1 个 flowchart + 1 个 sequence 的 few-shot 示例。

### 5.5 自愈重试环（核心差异化）

```
生成 → mermaid.parse 校验 ──通过──→ 展示
        │失败（自动 ≤2 次）
        └→ 携带报错回炉 /api/generate(repair) → 再校验
仍失败 → 展示最后一次代码 + 报错，提供 [手动编辑] [再试]
```

该环全在前端编排（复用 repair action），默认自动重试 2 次，设置中可关。

### 5.6 流式输出（P2）

`/api/generate/stream` 用 SSE（chunked + flush）逐段返回代码，弹窗内打字机效果 + 提前预览；一期非流式，但请求/响应结构预留 `stream` 字段。

### 5.7 安全与健壮性

- 出站请求仅由服务端发起；超时（默认 60s）与错误映射（401 → Key 无效 / 429 → 限流 / 超时 → 提示检查代理）；
- **最小上下文**：不发送编辑器全文，生成只发 instruction，修复只发该图代码 + 报错；
- AI 输出仍走现有转义管线（`md_parser.py:163` 已转义），并将 `securityLevel` 由 `'loose'` 收紧为 `'strict'`（`index.html:198`）。

---

## 6. 架构改动汇总

```
mermaid-view/
├── md_server.py        # ThreadingHTTPServer；路由表化（/render + /api/*）；CLI 参数
├── md_parser.py        # + extract_mermaid_blocks()
├── mermaid_lint.py     # 新增：规则引擎 + fix
├── ai_provider.py      # 新增：OpenAI 兼容客户端 + prompt 模板
├── file_service.py     # 新增：读/写/stat/browse + allowed_roots 校验
├── config.json         # 新增（gitignore）：AI key、roots、host/port
├── config.example.json # 新增
├── tests/              # 新增：lint 规则用例、parser 回归
└── static/
    ├── index.html      # 工具栏扩展（打开/保存/AI/设置）、诊断面板、AI 弹窗
    ├── app.js          # 建议拆出
    ├── codemirror.bundle.js  # 可选（二期）
    └── mermaid.min.js  # v11.16.0 不变
```

## 7. 实施顺序

| 期 | 内容 | 验收标准 |
|---|---|---|
| 一 | 文件 API + CLI 直开 + 外改监听 + 保存 | 打开 a.md → 外部编辑 → 预览自动刷新；Ctrl+S 正确回写；越权路径被拒 |
| 二 | lint 规则引擎 + 诊断面板 + 一键修复 | 全角标点 / 中文 id / 箭头笔误三类错误可检出、可一键修复且 `mermaid.parse` 通过 |
| 三 | AI 设置 + 生成弹窗 + AI 修复 + 自愈环 | "描述登录流程"→ 生成 → 自动渲染成功；故意注入坏图可被 AI 修复 |

期与期无依赖耦合，可独立上线；建议按序实施（二的 P0 规则同时服务于三的自愈环）。

## 8. 开放问题（需拍板）

1. **AI 供应商**：默认按 OpenAI 兼容协议实现，首个适配目标是否为智谱 GLM（`base_url=https://open.bigmodel.cn/api/paas/v4`）？
2. **编辑器升级**：是否引入 CodeMirror 6（本地 vendor，无构建链）？影响二期交互上限与工作量。
3. **打开方式**：CLI 直开 + 最近文件是否够用，还是必须做页内目录浏览器？
4. **监听地址**：是否需要保留 `0.0.0.0`（局域网访问）？默认建议收紧为 `127.0.0.1`。
