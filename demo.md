# 📊 Mermaid Studio 流程图效果展示

欢迎使用本地 Mermaid Markdown 实时预览与智能辅助工作台！以下提供了 6 个涵盖不同业务场景与图表类型的示例供你体验。

---

## 示例 1：业务认证与安全重试流程图（Flowchart TD）

展示了复合节点形状（体育场形 `([ ])`、圆柱数据库形 `[( )]`、菱形判断 `{ }`）以及分支条件连线。

```mermaid
flowchart TD
    start([用户发起登录请求]) --> auth{"用户名/密码校验"}
    auth -->|"校验通过"| db_token[(签发 JWT 并写入 Redis)]
    db_token --> success([返回 200 成功响应])
    
    auth -->|"密码错误"| inc_fail["失败重试计数器 +1"]
    inc_fail --> check_limit{"连续失败 >= 5 次?"}
    check_limit -->|"是"| lock_account["锁定账号 15 分钟"]
    check_limit -->|"否"| show_err["提示剩余尝试次数"]
    
    lock_account --> notify[发送告警邮件]
    notify --> finish_fail([结束流程])
    show_err --> finish_fail
```

---

## 示例 2：电商下单分布式时序图（Sequence Diagram）

展示客户端、API 网关、订单服务、库存服务与支付中台之间的调用与异步回执。

```mermaid
sequenceDiagram
    autonumber
    actor User as 用户
    participant Gateway as API 网关
    participant Order as 订单中心
    participant Stock as 库存中心
    participant Pay as 支付中台

    User->>Gateway: POST /order/create (创建订单)
    Gateway->>Order: 转发创建请求
    activate Order
    Order->>Stock: 预扣减库存
    alt 库存充足
        Stock-->>Order: 预扣成功
        Order->>Pay: 生成支付预订单
        Pay-->>Order: 返回预支付链接
        Order-->>Gateway: 订单创建成功
        Gateway-->>User: 展示支付二维码
    else 库存不足
        Stock-->>Order: 提示库存售罄
        Order-->>Gateway: 返回 400 库存不足
        Gateway-->>User: 弹窗提示“商品已抢光”
    end
    deactivate Order
```

---

## 示例 3：工单状态机流转图（State Diagram）

展示工单从创建、审核、处理到关闭的生命周期流转。

```mermaid
stateDiagram-v2
    [*] --> 待指派: 用户提交工单
    待指派 --> 处理中: 负责人接单
    待指派 --> 已撤销: 用户自主撤回
    
    state 处理中 {
        [*] --> 调查定位
        调查定位 --> 方案实施: 定位根因
        方案实施 --> 方案验证: 发布修复
        方案验证 --> [*]
    }
    
    处理中 --> 待确认: 提交解决报告
    待确认 --> 已解决: 用户验收通过
    待确认 --> 处理中: 驳回补充材料
    
    已解决 --> [*]: 自动归档
    已撤销 --> [*]
```

---

## 示例 4：电商核心实体关系图（ER Diagram）

展示用户、订单、订单明细与商品之间的关联与基数。

```mermaid
erDiagram
    CUSTOMER ||--o{ ORDER : places
    ORDER ||--|{ ORDER_ITEM : contains
    PRODUCT ||--o{ ORDER_ITEM : ordered_in
    
    CUSTOMER {
        bigint customer_id PK
        string username
        string email
    }
    ORDER {
        bigint order_id PK
        bigint customer_id FK
        decimal total_amount
        string status
    }
    ORDER_ITEM {
        bigint item_id PK
        bigint order_id FK
        bigint product_id FK
        int quantity
        decimal price
    }
    PRODUCT {
        bigint product_id PK
        string product_name
        decimal unit_price
    }
```

---

## 示例 5：微服务领域模型类图与包结构图（Class Diagram & Namespace）

展示 `namespace` 包结构、接口标注（`<<interface>>`）、可见性标记（`+` 公有 / `-` 私有），
以及标准 UML 连线：继承 `<|--`、实现 `<|..`、聚合 `o--`、组合 `*--`、依赖 `..>`、关联 `-->`。

```mermaid
classDiagram
    direction TB

    namespace OrderDomain {
        class OrderService["订单服务"] {
            -IOrderRepository orderRepo
            +createOrder(userId: string, sku: string) Order
            +cancelOrder(orderId: string) bool
        }
        class Order["订单聚合根"] {
            -string orderId
            -OrderStatus status
            +pay() void
            +ship() void
        }
        class OrderItem["订单明细"] {
            -string skuId
            -int quantity
            +subtotal() decimal
        }
        class IOrderRepository["订单仓储接口"] {
            <<interface>>
            +findById(orderId: string) Order
            +save(order: Order) void
        }
        class MemoryOrderRepo["内存仓储实现"] {
            +findById(orderId: string) Order
            +save(order: Order) void
        }
    }

    namespace UserDomain {
        class UserService["用户服务"] {
            -string sessionPrefix
            +login(username: string, password: string) bool
            +getUser(userId: string) User
        }
        class User["用户"] {
            -string userId
            -string username
            +isActive() bool
        }
    }

    class RedisCache["Redis 缓存"] {
        +get(key: string) string
        +set(key: string, value: string) void
    }

    MemoryOrderRepo ..|> IOrderRepository : 实现接口
    OrderService ..> IOrderRepository : 依赖抽象
    OrderService "1" o-- "N" Order : 聚合订单
    Order "1" *-- "N" OrderItem : 组合明细
    UserService --> User : 查询买家
    OrderService ..> UserService : 校验买家状态
    UserService ..> RedisCache : 读写会话缓存
```

---

## 示例 6：系统线上故障因果分析鱼骨导图（Mindmap 6M 因果分析）

以 mindmap 表达鱼骨图：根节点为核心问题「系统线上宕机」，一级分支按
「人、机、料、法、环、测」6M 维度展开，二级分支为具体诱因，
并混合使用圆形 `(( ))`、方形 `[ ]`、圆角 `( )`、爆炸形 `)) ((` 节点形状。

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
      ((日志采集不全))
      事故演练不足
```

---

## 示例 7：专业因果鱼骨图（Fishbone 石川图 · 原生渲染引擎）

本工作室内置零依赖原生鱼骨图渲染引擎：标准鱼头（核心问题卡片）+ 鱼尾 +
56° 斜肋骨 + 中骨水平引线圆点。语法为缩进层级：首行 `fishbone`，
第二行 `title 核心问题`，大骨缩进 2 空格，中骨 4 空格，小骨 6 空格。
可将 `%% style: flagship` 改为 `engineering` 切换为极简工程骨架风。

```mermaid
fishbone
  %% style: flagship
  title 系统线上宕机
  人
    运维操作失误
      夜班值守不足
    未按 SOP 执行
  机
    磁盘写满
    内存溢出
    连接池耗尽
  料
    依赖版本冲突
    配置文件错误
  法
    缺少灰度发布
      无分批放量预案
    回滚方案缺失
  环
    机房网络抖动
    云厂商可用区故障
  测
    监控告警缺失
    日志采集不全
```
