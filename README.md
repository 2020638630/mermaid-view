# Mermaid Studio (mermaid-view)

<div align="center">

![Mermaid Studio Banner](assets/icon.ico)

### 现代化本地 Markdown & Mermaid 智能可视化创作工作台

面向工程师、架构师与技术文档撰写者的生产力桌面应用。
零外部网络依赖、秒级启动、原生双窗口协同与 AI 赋能。

[![Python Version](https://img.shields.io/badge/Python-3.10%2B%20(Recommended%203.12%2B)-blue.svg)](https://www.python.org/)
[![Mermaid Version](https://img.shields.io/badge/Mermaid.js-v11.16.0-ff69b4.svg)](https://mermaid.js.org/)
[![Platform](https://img.shields.io/badge/Platform-Windows%20x64%20%7C%20Cross--Platform-success.svg)](#)
[![Tests](https://img.shields.io/badge/Tests-43%2F43%20Passed-brightgreen.svg)](#)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](#)

</div>

---

## 🌟 核心特性一览

### 1. 🪟 原生双窗口协同桌面引擎 (v2.0)
- **360° 灵动悬浮球**：常驻桌面边缘的 52px 流线型控制球，支持丝滑指针拖拽与屏幕边缘阻尼磁吸；
- **五大生产力放射轮盘**：轻触悬停即绽放 360° 环形菜单，提供「🖥 工作台」「➕ 新建」「📋 转图」「⚡ AI 极速」「🎨 换肤」一键触发；
- **无白边圆角裁剪**：深度封装 Win32 GDI 物理正圆裁剪 (`CreateEllipticRgn`) 与非阻塞跨线程调用 (`safe_execute_js`)，彻底告别 WebView2 直角白框与多线程挂死；
- **24px 大圆角主工作台**：结合 Win32 DWM 阴影与 0.28s 弹簧放大过渡动效，后台预热秒开。

### 2. 🐟 零依赖【原生因果鱼骨图 (Fishbone / Ishikawa) 渲染引擎】
- **计算几何布局器 + 原生 SVG 矢量渲染器**：零第三方外部依赖，独家支持 ProcessOn 旗舰风（水平脊柱渐变贯穿、鱼尾鱼头楔形微结构、鳃线与鱼眼、微透明剪影水印）与工程骨架风；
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
- **自适应出站代理**：支持独立 HTTP/SOCKS 代理配置，内网穿透直达；
- **两级自愈校验**：AI 生成内容本地先经静态 Lint 过滤，再经前端 `mermaid.parse` 终审；若语法异常则自动触发回炉重修环（最多 2 次自动修复）。

### 6. 🔒 本地文件系统安全读写与外改监听
- **零外部网络泄露**：核心解析、渲染、纠错、文件读写均运行在本地 `127.0.0.1` 安全沙箱；
- **严密白名单防御**：防目录穿越 (`..`) 校验，限制仅访问用户授权目录；
- **毫秒级外改监视**：基于 mtime 轮询感知 VS Code / Typora 等外部编辑器修改并自动刷新画布；内置乐观并发锁防覆盖冲突。

---

## 🚀 快速上手

### 选项 A：Windows 绿色便携包（推荐，秒开免安装）
从 Release 或自行打包获取便携包解压：
1. 双击 `MermaidStudio.exe`（或 `Start.bat`）即可直接运行；
2. 双击 `启动程序.vbs` 可实现**静默无控制台黑框后台运行**；
3. 双击 `register_context_menu.bat` 可在 Windows 任意 `.md` / `.mmd` 文件上**右键直开预览**。

### 选项 B：开发者源码运行
环境需求：Python 3.12+ (Windows / macOS / Linux)

```bash
# 1. 克隆代码仓库
git clone https://github.com/2020638630/mermaid-view.git
cd mermaid-view

# 2. 启动服务 (默认监听 127.0.0.1:8765 并自动唤起客户端)
python md_server.py

# 3. 指定打开本地 Markdown 文件
python md_server.py ./demo.md

# 4. 指定监听端口或允许局域网访问
python md_server.py --port 9000 --host 0.0.0.0
```

---

## 🐟 原生鱼骨图 (Fishbone) 语法范例

在 Markdown 围栏代码块中直接书写：

````markdown
```mermaid
fishbone
  %% style: flagship    <-- 也可指定 engineering 风格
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
- **全格式导出**：点击画布浮动操作栏可直接无损导出 2x 超采样高清 PNG 或矢量 SVG。

---

## 🛠 自动化构建与便携打包

本项目内建一键自动化 PyInstaller 绿色便携打包流水线：

```bash
# 安装 PyInstaller
pip install pyinstaller pywebview

# 一键执行构建（自动清理、编译、资源组装与 ZIP 打包）
python build_exe.py
```

构建交付产物位于 `dist/`：
- `dist/MermaidStudio-Windows-x64/`：完整免安装绿色目录；
- `dist/MermaidStudio-Windows-x64.zip`：便携分发归档（单包仅约 **13.04 MB**）。

---

## 🧪 自动化测试套件

项目拥有完整的单元测试与端到端接口防护，涵盖解析器、语法检查器、文件读写安全沙箱、并发锁与服务端接口：

```bash
python -m unittest discover -s tests -v
```

```text
Ran 43 tests in 1.050s
OK (43/43 tests passing)
```

---

## 📂 项目工程结构

```text
mermaid-view/
├── app_desktop.py          # pywebview 原生桌面双窗口引擎与 Win32 DWM / GDI 深度去白边
├── md_server.py            # 多线程 HTTP 服务端 (ThreadingHTTPServer) 与路由分发
├── md_parser.py            # 零依赖纯 Python Markdown 块级与行内解析器
├── mermaid_lint.py         # Mermaid 语法检测、智能纠错与代码修复自愈引擎
├── file_service.py         # 本地文件沙箱、路径防穿越白名单与乐观并发锁
├── ai_provider.py          # OpenAI 兼容客户端与自愈生成 Prompt 模板
├── config.py               # 本地配置安全读写（API Key 脱敏隔离）
├── build_exe.py            # 绿色便携包自动化打包脚本
├── MermaidStudio.spec      # PyInstaller 打包构建规约
├── static/
│   ├── index.html          # 主工作台结构与毛玻璃模态弹窗系统
│   ├── style.css           # 5 大界面主题、现代微交互设计令牌与自适应排版
│   ├── app.js              # 画布缩放平移、全套主题联动、Diff 确认与热更新控制
│   ├── fishbone.js         # 原生因果鱼骨图引擎 (几何布局器 + SVG 矢量渲染器)
│   ├── floating.html       # 360° 灵动悬浮球与放射轮盘前端舞台
│   ├── floating.css        # 悬浮球 Linear / Raycast 质感样式与动画
│   └── mermaid.min.js      # 本地内嵌打包 Mermaid.js v11.16.0 核心引擎
├── tests/                  # 40 项全量自动化测试套件
├── assets/                 # 软件图标与高分辨率资产
├── demo.md                 # 7 大典型图表示例与完整功能演示文档
├── RELEASE_WINDOWS.md      # Windows 最终用户使用与离线分发指南
├── Start.bat               # 便携启动脚本
├── 启动程序.vbs             # 静默无黑框后台运行引导脚本
├── register_context_menu.bat   # Windows 系统右键菜单注册脚本
└── unregister_context_menu.bat # Windows 系统右键菜单卸载清理脚本
```

---

## 📄 开源许可证

本项目基于 [MIT License](LICENSE) 开源发布，欢迎自由使用、扩展与集成。
