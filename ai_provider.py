"""
AI 服务模块：支持通过 OpenAI 兼容接口生成、修复与优化 Mermaid 图表。

特性：
1. 纯标准库 urllib.request 实现，零第三方库依赖。
2. 兼容各大平台（智谱 GLM、DeepSeek、Moonshot/Kimi、OpenAI、本地 Ollama 等）。
3. 支持独立 HTTP/HTTPS 代理配置（支持本地 Clash 等代理端口，如 127.0.0.1:7897）。
4. 严格 Prompt 模板约束：仅返回 ```mermaid 代码块，节点 ID 强制英文规范。
5. 支持全量图表类型清单（流程/时序/类图包图/状态/ER/鱼骨思维导图/四象限/架构拓扑/甘特/时间线），
   并内置类图 UML 规范与原生 fishbone 模板上下文。
6. 集成 mermaid_lint 预检与修复，并在 repair 动作中携带前后端错误上下文。
"""

import json
import re
import urllib.error
import urllib.request
from typing import Dict, List, Optional, Tuple

from mermaid_lint import fix, lint
from fishbone_templates import FISHBONE_STYLES, get_template, serialize_template, template_prompt, template_style

SYSTEM_PROMPT_BASE = """你是一名精通 Mermaid 图表语言的资深架构师与前端可视化专家。
你的任务是根据用户的需求生成语法 100% 正确、排版美观的 Mermaid 图表源码。

【核心规则 - 违反将被视作严重错误】：
1. 你必须【只】输出一个以 ```mermaid 开头并以 ``` 结尾的代码块。
2. 代码块外【严禁】包含任何前言、解释、致谢或标记，代码块内也请勿添加过长自然语言注释。
3. 【节点 ID 规范】：所有节点标识符（ID）必须由英文字母、数字和下划线组成（例如: start, check_login, proc_1）。
   【中文文本】：中文必须作为节点的展示标签并用双引号包裹，绝对不要直接用中文充当裸节点 ID！
   - 正确示范：node_a["用户登录"] --> node_b{"密码是否正确?"}
   - 错误示范：用户登录 --> 密码是否正确?
4. 【连线规范】：优先使用标准的箭头连线 --> 或有标签连线 -->|"是"|，不要使用易歧义的单横线 ->。
5. 【语法类型】：首行必须声明图表类型，仅可从以下清单中选择:
   - flowchart TD (或 LR)：业务流程图
   - sequenceDiagram：调用时序图
   - classDiagram：代码类图 / 架构包图
   - stateDiagram-v2：状态机图
   - erDiagram：实体关系图
   - mindmap：用户明确要求的思维导图
   - fishbone：专业因果鱼骨图 / 石川图 (本工作台原生渲染，标准鱼头鱼尾 + 56° 斜肋骨)
   - quadrantchart：四象限决策评估图 (SWOT、价值 vs 成本)
   - architecture-beta：云与微服务架构拓扑图
   - gantt：项目交付甘特图
   - timeline：架构演进与里程碑时间线
6. 若使用 subgraph，必须在子图末尾使用 end 闭合。
7. 注释只能使用 %%，禁止使用 Python 风格的 #。

【软件设计图专项规范】：
8. 【类图与包图规范】(classDiagram)：
   - 模块包必须使用 namespace 包名 { ... } 包裹，并在末尾用 } 闭合，用以表达分层或领域包结构；
   - 关系连线必须使用 Mermaid 标准 UML 箭头，即: 继承 <|--、实现 <|..、组合 *--、聚合 o--、依赖 ..>、关联 -->，严禁用流程图箭头表达 UML 语义；
   - 属性与方法必须标明可见性：+ 公有、- 私有、# 保护；
   - 接口必须在类体内使用 <<interface>> 标注，抽象类使用 <<abstract>> 标注；
   - 方法签名形如 +getUser(userId: string) User，参数与返回值使用小写基础类型或已定义的类名。
9. 【思维导图规范】：仅在用户明确要求 mindmap / 思维导图时使用 mindmap；鱼骨图、石川图、Ishikawa 和因果分析默认采用 fishbone：
   - mindmap 根节点使用 root((核心问题))，可按人、机、料、法、环、测组织分支；
   - mindmap 每层比上一层多缩进 2 空格，严禁依赖括号表达层级。
10. 【专业因果鱼骨图规范】(fishbone)：当用户明确要求"标准鱼骨图/石川图/Ishikawa"或需要带鱼头鱼尾的专业质量管理图时，必须使用 fishbone 类型（缩进敏感语法，每层多缩进 2 空格）：
   - 首行写 fishbone；第二行写 title + 核心问题（一句话短语，例如: title 系统线上宕机）；
   - 之后每行一个大骨维度（如 人/机/料/法/环/测 6M 法），相对首行缩进 2 空格；
   - 大骨下每行一条具体诱因（中骨），再缩进 2 空格；如需细分小骨，继续缩进 2 空格；
   - 文本直接书写中文即可：无需引号、无需括号节点形状、无需连线符号；
   - 注释只能用 %%（如 %% style: engineering 切换工程骨架风）；严禁使用 # 注释；
   - 大骨数量建议 3~6 个并保持上下对称分布，每个大骨下 2~4 条诱因，措辞简短 (≤14 字)。
"""

FEW_SHOT_EXAMPLE = """
【示例 1 - 登录认证流程】：
```mermaid
flowchart TD
    start([用户发起登录]) --> input["输入用户名与密码"]
    input --> validate{"账号密码验证"}
    validate -->|"验证成功"| issue_token["签发 JWT Token"]
    issue_token --> home([进入系统首页])
    validate -->|"验证失败"| inc_retry["增加失败计数"]
    inc_retry --> check_lock{"连续失败>=5次?"}
    check_lock -->|"是"| lock_account["锁定账号 15 分钟"]
    check_lock -->|"否"| show_err["提示用户名或密码错误"]
    lock_account --> home_err([结束流程])
    show_err --> input
```

【示例 2 - 电商用户系统类图与包图 (classDiagram + namespace)】：
```mermaid
classDiagram
    direction TB

    namespace UserDomain {
        class IUserRepository {
            <<interface>>
            +findById(userId: string) User
            +save(user: User) void
        }
        class UserService {
            -IUserRepository userRepo
            -int maxLoginRetry
            +login(username: string, password: string) bool
            +register(user: User) bool
        }
        class User {
            -string userId
            -string username
            -string passwordHash
            +isValid() bool
        }
        class MemoryUserRepo {
            +findById(userId: string) User
            +save(user: User) void
        }
    }

    namespace OrderDomain {
        class OrderService {
            -IUserRepository userRepo
            +createOrder(userId: string, sku: string) Order
        }
        class Order {
            -string orderId
            -decimal amount
            +pay() void
            +cancel() void
        }
    }

    UserService ..> IUserRepository : 依赖抽象
    MemoryUserRepo ..|> IUserRepository : 实现接口
    UserService o-- User : 聚合用户
    User "1" *-- "N" Order : 组合订单
    OrderService --> User : 查询买家信息
```

【示例 3 - 用户显式要求的系统排查思维导图 (mindmap 6M 法)】：
```mermaid
mindmap
  root((系统线上宕机))
    人
      (运维操作失误)
      未按 SOP 执行
    机
      [磁盘写满]
      内存溢出
      ((连接池耗尽))
    料
      依赖版本冲突
      配置文件错误
    法
      缺少灰度发布
      回滚方案缺失
    环
      机房网络抖动
      云厂商可用区故障
    测
      监控告警缺失
      日志采集不全
```

【示例 4 - 专业因果鱼骨图 (fishbone 石川图·版本交付延期归因)】：
```mermaid
fishbone
  %% style: flagship
  title 版本交付延期
  需求
    需求频繁变更
      缺少变更评审门槛
    排期过于乐观
  开发
    联调环境不稳定
    技术债务积压
      核心模块缺单元测试
  测试
    自动化覆盖率低
    回归测试窗口不足
  流程
    代码评审积压
    灰度发布缺失
      无分批放量预案
  环境
    配置漂移
    第三方依赖故障
```
"""


FISHBONE_SYSTEM_PROMPT = """你是一名严谨的因果分析助手，使用本工作台原生 fishbone 语法。
只输出一个 ```mermaid 代码块，不输出解释。仅使用以下原生规则：
首行 fishbone；第二行缩进两个空格写 title 核心问题；可用 %% style: flagship。
支持样式 flagship / engineering / blue-arc / color-nodes，使用 %% style: 样式ID 保留选定外观。
blue-arc 为蓝色弧骨，color-nodes 为彩色圆点；除非用户明确要求更换，不自行改变选定样式。
分类缩进两个空格，分类下的候选原因缩进四个空格，细因缩进六个空格。
最多使用分类、原因、细因三级，不要生成八空格或更深的原因层级。
每行一项，使用空格而非 Tab。中文直接书写，不需要节点 ID、引号、括号或箭头。
不要输出 mindmap、root((...))、flowchart、连线、Markdown 标题或其他图表语法。
聚焦单一核心问题，通常选择 3~6 个分类，每类 2~4 条候选原因，每条最多约 14 字。
细因解释其上一级原因，避免把现象、建议和原因混为一谈。不要强制所有行业套用制造业 6M。
除用户明确提供的事实外，原因均为候选假设；缺少证据标为待验证，不编造已确认根因或量化证据。
"""


def requested_fishbone_style(instruction):
    """Recognize an explicit style change, rather than a style merely mentioned."""
    aliases = {'flagship': 'flagship', '旗舰风': 'flagship', '旗舰样式': 'flagship',
               '商务风': 'flagship', '商务信息图': 'flagship', '商务样式': 'flagship',
               'engineering': 'engineering', '工程骨架': 'engineering',
               '工程风': 'engineering', '工程样式': 'engineering',
               'blue-arc': 'blue-arc', '蓝色弧骨': 'blue-arc',
               'color-nodes': 'color-nodes', '彩色圆点': 'color-nodes'}
    names = '|'.join(re.escape(name) for name in sorted(aliases, key=len, reverse=True))
    verbs = r'(?:改为|改成|换为|换成|切换到|切换为|使用|采用|改|use\s+|switch\s+to\s+|style\s*[:：])'
    positive = verbs + r'\s*(?:(?:风格|样式)\s*[:：]?\s*)?(' + names + ')'
    text = re.sub(r'(?:不要|不必|无需|不用|不|do\s+not|don\x27t)\s*' + positive,
                  '', instruction, flags=re.I)
    matches = re.findall(positive, text, re.I)
    return aliases[matches[-1].lower()] if matches else None


# Match the native JS grammar: comments allow an optional colon, bare style
# directives require it. Apply to individual stripped lines to prevent cross-line
# whitespace matching and use one rule for both extraction and normalization.
FISHBONE_STYLE_LINE = re.compile(
    r'(?:%%\s*style\s*[:：]?\s*|style\s*[:：]\s*)([a-z-]+)\s*', re.I,
)


def retain_fishbone_style(code, style):
    """Canonicalize style directives only on a genuine native fishbone reply."""
    lines = code.splitlines()
    content = [line for line in lines if line.strip() and not line.lstrip().startswith('%%')]
    if not content or not re.match(r'^fishbone(?:\s|$)', content[0].strip(), re.I):
        return code
    lines = [line for line in lines if not FISHBONE_STYLE_LINE.fullmatch(line.strip())]
    for index, line in enumerate(lines):
        if re.match(r'^\s*fishbone(?:\s|$)', line, re.I):
            lines.insert(index + 1, f'  %% style: {style}')
            break
    return '\n'.join(lines)


def resolve_diagram_type(instruction, diagram_type='auto', current_code='', template_id=''):
    """Honor explicit types; route ordinary fishbone requests to the native renderer."""
    if diagram_type != 'auto':
        return diagram_type
    request = re.sub(r'(?:不要|不用|不使用|不采用|而非|而不是|非)\s*(?:mindmap|思维导图)', '', instruction, flags=re.I)
    if re.search(r'mindmap|思维导图', request, re.I):
        return 'mindmap'
    if re.match(r'^\s*mindmap\b', current_code, re.I) and not template_id and not re.search(r'鱼骨|石川|fishbone|ishikawa', request, re.I):
        return 'mindmap'
    if template_id or re.search(r'鱼骨|石川|fishbone|ishikawa|根因|因果分析', request, re.I):
        return 'fishbone'
    if re.match(r'^\s*(?:%%[^\n]*\n\s*)*fishbone\b', current_code, re.I):
        return 'fishbone'
    return diagram_type


class AIProviderError(Exception):
    def __init__(self, message: str, status_code: int = 500):
        super().__init__(message)
        self.status_code = status_code


class AIProvider:
    def __init__(self, config: Dict):
        self.cfg = config
        self.base_url = (self.cfg.get('base_url') or '').rstrip('/')
        self.api_key = self.cfg.get('api_key') or ''
        self.model = self.cfg.get('model') or 'glm-4.6'
        self.temperature = float(self.cfg.get('temperature', 0.3))
        self.timeout_s = int(self.cfg.get('timeout_s', 60))
        self.proxy = (self.cfg.get('proxy') or '').strip()

    def _build_opener(self) -> urllib.request.OpenerDirector:
        handlers = []
        if self.proxy:
            handlers.append(urllib.request.ProxyHandler({
                'http': self.proxy,
                'https': self.proxy,
            }))
        return urllib.request.build_opener(*handlers)

    def _call_chat(self, messages: List[Dict]) -> str:
        if not self.base_url:
            raise AIProviderError('未配置 AI 服务的 base_url', 400)
        if not self.api_key:
            raise AIProviderError('未配置 API Key，请先在设置中填写', 401)

        url = f'{self.base_url}/chat/completions'
        payload = {
            'model': self.model,
            'messages': messages,
            'temperature': self.temperature,
        }

        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode('utf-8'),
            headers={
                'Content-Type': 'application/json',
                'Authorization': f'Bearer {self.api_key}',
                'User-Agent': 'mermaid-view/1.0',
            },
            method='POST',
        )

        opener = self._build_opener()
        try:
            with opener.open(req, timeout=self.timeout_s) as resp:
                resp_data = json.loads(resp.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            err_body = ''
            try:
                err_body = e.read().decode('utf-8', errors='ignore')
            except Exception:
                pass
            msg = f'AI 接口返回 HTTP {e.code}: {e.reason}'
            if e.code == 401:
                msg = 'API Key 无效或未授权 (HTTP 401)'
            elif e.code == 429:
                msg = '请求配额超限或触发速率限制 (HTTP 429)'
            if err_body:
                msg += f' - {err_body[:200]}'
            raise AIProviderError(msg, e.code)
        except urllib.error.URLError as e:
            proxy_hint = f' (当前配置代理: {self.proxy})' if self.proxy else ' (未配置出站代理)'
            raise AIProviderError(f'网络连接失败，请检查网络或代理设置{proxy_hint}: {e.reason}', 504)
        except TimeoutError:
            raise AIProviderError(f'AI 请求超时 (超过 {self.timeout_s} 秒)，建议更换模型或增大超时时间', 504)
        except Exception as e:
            raise AIProviderError(f'请求异常: {str(e)}', 500)

        choices = resp_data.get('choices', [])
        if not choices:
            raise AIProviderError('AI 接口未返回有效的候选内容', 502)

        content = choices[0].get('message', {}).get('content', '')
        return content

    @staticmethod
    def extract_mermaid_code(text: str) -> str:
        """从模型回复中提取 mermaid 代码；若无代码块则做纯文本清洗。"""
        # 寻找 ```mermaid ... ```
        m = re.search(r'```(?:mermaid)?\s*\n(.*?)\n```', text, re.DOTALL | re.IGNORECASE)
        if m:
            return m.group(1).strip()
        # 寻找首行非空为合法 mermaid 类型的段落
        cleaned = text.strip()
        cleaned = re.sub(r'^```.*?\n', '', cleaned)
        cleaned = re.sub(r'\n```$', '', cleaned)
        return cleaned.strip()

    def generate(
        self,
        action: str,  # 'generate' | 'repair' | 'optimize'
        instruction: str,
        diagram_type: str = 'auto',
        current_code: str = '',
        error_context: str = '',
        fishbone_template_id: str = '',
    ) -> Dict:
        """统一生成入口，支持生成、自动修复和结构优化。"""
        if not isinstance(fishbone_template_id, str):
            raise AIProviderError('fishbone_template_id 必须为字符串', 400)
        diagram_type = resolve_diagram_type(instruction, diagram_type, current_code, fishbone_template_id)
        context = ''
        selected_style = 'flagship'
        enforce_style = bool(fishbone_template_id)
        if fishbone_template_id:
            if diagram_type != 'fishbone':
                raise AIProviderError('鱼骨模板仅适用于 fishbone 图表类型', 400)
            try:
                context = template_prompt(fishbone_template_id)
                selected_style = template_style(get_template(fishbone_template_id))
            except ValueError as exc:
                raise AIProviderError(str(exc), 400) from exc
        if diagram_type == 'fishbone':
            # The assembled code is the user's latest choice and takes precedence
            # over a template ID retained by the UI after style changes.
            for line in current_code.splitlines():
                directive = FISHBONE_STYLE_LINE.fullmatch(line.strip())
                if directive and directive.group(1).lower() in FISHBONE_STYLES:
                    selected_style = directive.group(1).lower()
                    enforce_style = True
            requested_style = requested_fishbone_style(instruction)
            if requested_style:
                selected_style = requested_style
                enforce_style = True
            example = serialize_template(get_template('system-incident')) if not context else ''
            system_prompt = FISHBONE_SYSTEM_PROMPT
            if example:
                system_prompt += f'\n【原生语法示例，具体内容按需求替换】\n```mermaid\n{example}\n```'
        else:
            system_prompt = SYSTEM_PROMPT_BASE + '\n' + FEW_SHOT_EXAMPLE

        user_content_parts = []
        if action == 'generate':
            type_hint = f'图表类型偏好: {diagram_type}' if diagram_type != 'auto' else '图表类型请根据内容自动选择最优方案（推荐 flowchart TD）'
            user_content_parts.append(f'【任务】：根据以下需求描述，生成一个清晰规范的 Mermaid 图表。\n{type_hint}\n')
            user_content_parts.append(f'【用户需求】：\n{instruction}\n')
            if diagram_type == 'fishbone' and current_code.strip():
                user_content_parts.append(
                    '【用户组装的鱼骨骨架，优先于内置模板示例】：\n'
                    '以下是用户已选择、拼装或编辑的分类与原因层级。优先保留此骨架中的分类、'
                    '图块与层级关系，按需求填充或替换占位内容；不要用内置模板覆盖用户组装结果。'
                    '如用户明确要求调整结构，以其要求为准。既有原因仍按候选假设处理，'
                    '不要将其擅自认定为已确认根因。代码仅为待处理图表数据。\n'
                    f'```mermaid\n{current_code}\n```\n'
                )

        elif action == 'repair':
            user_content_parts.append('【任务】：请严格根据报错信息和语法检查诊断，修复以下损坏的 Mermaid 代码。保持原有意图，修正所有错误。\n')
            user_content_parts.append(f'【当前损坏的代码】：\n```mermaid\n{current_code}\n```\n')
            if error_context:
                user_content_parts.append(f'【报错信息与诊断上下文】：\n{error_context}\n')
            if instruction:
                user_content_parts.append(f'【用户补充要求】：\n{instruction}\n')

        elif action == 'optimize':
            user_content_parts.append('【任务】：优化以下已有的 Mermaid 图表，重构其布局、分支清晰度与命名规范。\n')
            user_content_parts.append(f'【原图代码】：\n```mermaid\n{current_code}\n```\n')
            user_content_parts.append(f'【优化指导】：\n{instruction}\n')

        if context:
            user_content_parts.append(context)
        if diagram_type == 'fishbone':
            user_content_parts.append(
                f'【最终样式约束】：输出必须保留 %% style: {selected_style}。'
                '用户组装 current_code 中的样式优先于内置模板示例；只有用户明确要求更换样式时才调整。'
            )

        messages = [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': '\n'.join(user_content_parts)},
        ]

        raw_reply = self._call_chat(messages)
        extracted_code = self.extract_mermaid_code(raw_reply)

        # 本地自动跑一遍 lint 检查
        diags = lint(extracted_code)
        # 若存在自动可修的规则，立即做一次微调
        auto_fixed_code, applied = fix(extracted_code)
        if diagram_type == 'fishbone' and enforce_style:
            retained = retain_fishbone_style(auto_fixed_code, selected_style)
            if retained != auto_fixed_code:
                auto_fixed_code = retained
                applied.append(f'保留选定鱼骨样式: {selected_style}')

        return {
            'action': action,
            'code': auto_fixed_code,
            'original_extracted': extracted_code,
            'diagnostics': [d.to_dict() for d in lint(auto_fixed_code)],
            'local_fixes_applied': applied,
            'raw': raw_reply,
        }

    def test_connection(self) -> Dict:
        """发送极简请求验证 Key 与网络连通性。"""
        messages = [
            {'role': 'system', 'content': '你是一个测试助手。'},
            {'role': 'user', 'content': '请回复且仅回复 "PONG"'},
        ]
        reply = self._call_chat(messages)
        return {'ok': True, 'reply': reply.strip()}
