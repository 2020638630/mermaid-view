# 鱼骨图视觉参考与实现

2026-11-12 查看：

- [Canva 鱼骨图素材](https://www.canva.com/graphs/fishbone-diagrams/)：分类色块、明确的问题区域、适合展示的标题层级。
- [Venngage 鱼骨图模板示例](https://venngage.com/blog/create-fishbone-diagram-in-excel/)：上下成对分类、统一配色和适合汇报的信息图排版。
- [Lucidchart 分层原因模板](https://lucid.co/templates/fishbone-diagram-with-sub-causes)：保持分类、主因、细因的阅读层级。

默认 `flagship` 样式采用原生 SVG 实现商务信息图，图标和布局由本项目绘制。6 个分类共用 3 列，分类标题使用实色卡片，问题卡片使用蓝紫配色；主因 16px、细因 14px。`engineering` 保留传统工程骨架。

用户图示预设：`blue-arc` 使用蓝色弧形肋骨与鱼形头尾，`color-nodes` 使用彩色斜骨、圆点节点与圆形问题区。两款均从结构数据生成 SVG，支持任意分类数量、长文字换行和深浅主题；问题区会随内容增加空间。模板的 `style` 属性贯穿前后端序列化、预览、AI 填充和导出。

浏览器按实际字体宽度换行；无 DOM 环境使用保守估宽。预览默认至少 0.85 倍原始尺寸并允许滚动，“适应”显示整图，“阅读”恢复可读比例。SVG 包含字体声明、图形、背景和配色，可独立导出。

验收覆盖全部模板、深浅主题、少分类、长中英文、连续 W/M、内容完整性、上下列对齐及导出边界。在线参考图片只用于视觉对照，发行包使用项目自身的 SVG 渲染代码。
