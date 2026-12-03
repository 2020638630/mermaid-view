# Mermaid Studio (mermaid-view)

<div align="center">

![Mermaid Studio Banner](assets/icon.ico)

### 现代化本地 Markdown & Mermaid 智能可视化创作工作台

面向工程师、架构师与技术文档撰写者的生产力桌面应用。
基础编辑、渲染和导出可离线使用，AI 功能连接你配置的服务。

[![Python Version](https://img.shields.io/badge/Python-3.10%2B%20(Recommended%203.12%2B)-blue.svg)](https://www.python.org/)
[![Mermaid Version](https://img.shields.io/badge/Mermaid.js-v11.16.0-ff69b4.svg)](https://mermaid.js.org/)
[![Platform](https://img.shields.io/badge/Platform-Windows%20x64%20%7C%20Cross--Platform-success.svg)](#)

</div>

---

## 🌟 核心特性一览

### 1. 🪟 原生双窗口协同桌面引擎 (v2.0)
- **360° 灵动悬浮球**：常驻桌面边缘的 52px 流线型控制球，支持丝滑指针拖拽与屏幕边缘阻尼磁吸；
- **五大生产力放射轮盘**：轻触悬停即绽放 360° 环形菜单，提供「🖥 工作台」「➕ 新建」「📋 转图」「⚡ AI 极速」「🎨 换肤」一键触发；
- **无白边圆角裁剪**：深度封装 Win32 GDI 物理正圆裁剪 (`CreateEllipticRgn`) 与非阻塞跨线程调用 (`safe_execute_js`)，彻底告别 WebView2 直角白框与多线程挂死；
- **24px 大圆角主工作台**：结合 Win32 DWM 阴影与 0.28s 弹簧放大过渡动效，后台预热秒开。

### 2. 🐟 零依赖【原生因果鱼骨图 (Fishbone / Ishikawa) 渲染引擎】
- **离线模板工坊**：7 套成品与 7 类分类图块，支持组装、预览、插入及 AI 按骨架填充；新增蓝色弧骨和彩色圆点图示预设。
- **计算几何布局器 + 原生 SVG 矢量渲染器**：商务信息图风支持上下成对分类、实色卡片、统一图标、清晰文字层级与突出问题卡；同时保留传统工程骨架风。
- **莫兰迪低饱和配色**：人/机/料/法/环/测 6M 维度多骨分列脊柱两侧，引线行序自外向内聚拢，多级因果根因分解；
- **完整工程闭环**：语法诊断护栏防误伤、主题联动自适应配色、2x 超采样高清 PNG / 纯矢量 SVG 一键无损导出。

### 3. 🎨 全局 5 大界面视觉风格（默认跟随系统）
- **跟随系统自适应 (默认推荐)**：通过 `matchMedia` 实时感知 Windows 操作系统深浅模式，系统换肤界面毫秒级自动响应；
- **四大质感调色板**：
  - **🌌 极夜黑 (ProcessOn 旗舰深色)**：Midnight Obsidian 灰阶，搭配 Linear 科技天蓝高对比；
  - **☀️ 清新流线纯白 (Paper White)**：纯净白底搭配浅灰流线，适合明亮光照与文字阅读；
  - **🌐 暗夜蓝图 (Cyber Blueprint)**：深海沉浸冷蓝搭配赛博荧光青，专属技术架构与网络蓝图；
  - **🪨 极简暗灰 (Minimal Slate)**：现代炭黑石板底色搭配温润薄荷绿，低反差护眼长时编码；
- **连线微光高对比 (`⚡`)**：暗色画布连线自适应注入石板银白与霓虹微光外发光，告别暗底黑线看不清。

### 4. ⚡ Mermaid 智能语法检查 (Lint) 与一键纠错自愈
- **纯 Python 静态检查**：离线秒级检测缺少图表声明、全角标点混入（如 `：`、`，`、`（）`）、`#` 误用注释、箭头写法笔误（`-- >`、`--> >`）、未闭合子图括号等；
- **中文节点 ID 安全重写**：精准识别裸中文 ID 并映射为合法英数标识，严格保护引号内的中文标签不被破坏；
- **行号精准定位与 Diff 对比**：诊断条目点击直达目标代码行并触发脉冲高亮；一键修复前弹出 Diff 对比确认框，安全可控。

### 5. 🤖 生产级 AI 流程图生成与自愈重试环
- **OpenAI 兼容客户端**：原生 `urllib.request` 零第三方依赖实现，支持 DeepSeek、智谱 GLM、通义千问、Kimi、Ollama 等任意标准服务；
- **出站代理**：可在设置中指定 HTTP 代理；
- **两级自愈校验**：AI 生成内容本地先经静态 Lint 过滤，再经前端 `mermaid.parse` 终审；若语法异常则自动触发回炉重修环（最多 2 次自动修复）。

### 6. 🔒 本地文件系统安全读写与外改监听
- **零外部网络泄露**：核心解析、渲染、纠错、文件读写均运行在本地 `127.0.0.1` 安全沙箱；
- **严密白名单防御**：防目录穿越 (`..`) 校验，限制仅访问用户授权目录；
- **毫秒级外改监视**：基于 mtime 轮询感知 VS Code / Typora 等外部编辑器修改并自动刷新画布；内置乐观并发锁防覆盖冲突。

---

## 🚀 快速上手

### 选项 A：Windows 原生桌面包
获取桌面包并完整解压，保留同级的 `_internal` 文件夹：
1. 双击 `MermaidStudio.exe`（或 `Start.bat`）即可直接运行；
2. 双击 `启动程序.vbs` 可实现**静默无控制台黑框后台运行**；
3. 双击 `register_context_menu.bat` 可在 Windows 任意 `.md` / `.mmd` 文件上**右键直开预览**。

如果 Windows 智能应用控制拦截桌面 EXE，优先考虑下方的浏览器免安装包。详见 [Windows 使用指南](RELEASE_WINDOWS.md)。

### 选项 B：开发者源码运行
环境需求：Python 3.10+（推荐 3.12+，本次在 Windows Python 3.11.9 验证）。原生桌面模式支持 Windows，需要系统 WebView2 Runtime 与 .NET Framework 4.8；其他环境使用浏览器模式。

```bash
# 1. 克隆代码仓库
git clone https://github.com/2020638630/mermaid-view.git
cd mermaid-view

# 2. 仅使用 Python 标准库启动浏览器工作台
python browser_launcher.py
python browser_launcher.py ./demo.md --port 9000

# 3. 如需 Windows 桌面模式，安装依赖后启动
python -m pip install -r requirements.txt
python md_server.py --desktop
```

### 选项 C：Windows 浏览器分享包

运行 `python build_browser_package.py` 生成 `dist/MermaidStudio-Browser-Source.zip`。
接收者安装 Python 3.10+ 后完整解压，双击 `双击启动.bat`；脚本自动检测 Python 并打开本机浏览器，不需要 pip 安装或桌面依赖。
该包使用文件白名单组装，不包含私人配置、密钥、日志或自制 EXE。详细接收者说明见 `BROWSER_SOURCE_README.txt`。

若接收者不想安装 Python，运行 `python build_browser_package.py --with-python`。
构建时会下载并校验 Python 官网的 Windows x64 嵌入式运行环境，生成 `dist/MermaidStudio-Browser-Portable-Windows-x64.zip`。
接收者完整解压后双击启动即可；不需要安装 Python 或第三方依赖。详细说明见 `BROWSER_PORTABLE_README.txt`。

两个浏览器包均仅监听本机。分享构建出的 ZIP；使用后的解压目录可能包含个人配置和文档。构建时可用 `--output-dir` 选择新目录。

在「设置」里填写自己的 AI 服务地址、模型和密钥。出现超时提示时，它报告的是本机客户端等待服务响应的时间，默认 60 秒。可在关闭应用后更新本地 `config.json` 的 `ai.timeout_s`，或改用响应更快的模型。

---

## 🐟 原生鱼骨图 (Fishbone) 语法范例

在 Markdown 围栏代码块中直接书写：

````markdown
```mermaid
fishbone
  %% style: flagship
  title 线上系统偶发性宕机事故深度归因分析
  人员
    开发经验不足
    代码审查不严格
  工具与环境
    缺少全链路追踪链路 APM
    CI/CD 自动化回归覆盖率低
  流程与方法
    发布窗口未经灰度分流
    容量压测模型偏离实况
  架构设计
    核心链路缺乏降级熔断
    单点缓存穿透雪崩
```
````

- **结构层级**：以 `2 空格` 递进缩进，根级为大骨分类（如 6M：人员/机器/物料/方法/测量/环境），次级为中骨，再次为小骨根因；
- **可选样式**：`flagship`（商务信息图）、`engineering`（工程骨架）、`blue-arc`（蓝色弧骨）、`color-nodes`（彩色圆点）。
- **全格式导出**：点击画布浮动操作栏可直接无损导出 2x 超采样高清 PNG 或矢量 SVG。

---

## 🛠 自动化构建与便携打包

本项目内建一键自动化 PyInstaller 绿色便携打包流水线：

```bash
# 安装运行与构建依赖
python -m pip install -r requirements-build.txt

# 一键执行构建（自动清理、编译、资源组装与 ZIP 打包）
python build_exe.py
```

构建交付产物位于 `dist/`：
- `dist/MermaidStudio-Windows-x64/`：完整免安装绿色目录；
- `dist/MermaidStudio-Windows-x64.zip`：便携分发归档。请完整解压后双击 EXE，保留 `_internal` 文件夹。

---

## 🧪 自动化测试套件

安装 Node.js 并将其加入 PATH。Python 测试包含本机 HTTP 接口与鱼骨 SVG 渲染，前端回归覆盖编辑、保存、导出和 AI 应答状态。AI 测试使用模拟响应。

```bash
python -B -m unittest discover -s tests -v
node tests/frontend_regression.cjs
```

---

## 📂 项目工程结构

```text
mermaid-view/
├── app_desktop.py          # pywebview 原生桌面双窗口引擎与 Win32 DWM / GDI 深度去白边
├── browser_launcher.py     # 浏览器版入口，固定监听本机
├── md_server.py            # 多线程 HTTP 服务端 (ThreadingHTTPServer) 与路由分发
├── md_parser.py            # 零依赖纯 Python Markdown 块级与行内解析器
├── mermaid_lint.py         # Mermaid 语法检测、智能纠错与代码修复自愈引擎
├── file_service.py         # 本地文件沙箱、路径防穿越白名单与乐观并发锁
├── ai_provider.py          # OpenAI 兼容客户端与自愈生成 Prompt 模板
├── fishbone_templates.py   # 共享鱼骨模板校验、原生语法序列化与 AI 骨架提示
├── config.py               # 本地配置安全读写（API Key 脱敏隔离）
├── build_exe.py            # 绿色便携包自动化打包脚本
├── build_browser_package.py # 浏览器源码包和内置 Python 免安装包
├── MermaidStudio.spec      # PyInstaller 打包构建规约
├── static/
│   ├── index.html          # 主工作台结构与毛玻璃模态弹窗系统
│   ├── style.css           # 5 大界面主题、现代微交互设计令牌与自适应排版
│   ├── app.js              # 画布缩放平移、全套主题联动、Diff 确认与热更新控制
│   ├── fishbone.js         # 原生因果鱼骨图引擎 (几何布局器 + SVG 矢量渲染器)
│   ├── fishbone_library.js # 离线模板工坊、分类图块组装与 AI 填充入口
│   ├── fishbone_templates.json # 前后端共用的 7 套成品与 7 类图块
│   ├── floating.html       # 360° 灵动悬浮球与放射轮盘前端舞台
│   ├── floating.css        # 悬浮球 Linear / Raycast 质感样式与动画
│   └── mermaid.min.js      # 本地内嵌打包 Mermaid.js v11.16.0 核心引擎
├── tests/                  # Python 回归测试与前端行为回归测试
├── assets/                 # 软件图标与高分辨率资产
├── demo.md                 # 7 大典型图表示例与完整功能演示文档
├── RELEASE_WINDOWS.md      # Windows 最终用户使用与离线分发指南
├── Start.bat               # 便携启动脚本
├── 启动程序.vbs             # 静默无黑框后台运行引导脚本
├── register_context_menu.bat   # Windows 系统右键菜单注册脚本
└── unregister_context_menu.bat # Windows 系统右键菜单卸载清理脚本
```

---

更新记录见 [RELEASE_NOTES.md](RELEASE_NOTES.md)，鱼骨样式设计见 [FISHBONE_DESIGN_NOTES.md](FISHBONE_DESIGN_NOTES.md)。
