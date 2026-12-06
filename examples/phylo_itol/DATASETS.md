# iTOL 数据集写法教程

这个文件随 `iTOL风格进化树.atmmp` 一起分发。工作台已经覆盖大多数常用可视化操作；本教程只用于高级/批量数据集。

## 1. 可视化操作优先

打开「插件 → iTOL 风格进化树 → 工作台」后，可以直接操作：

- 节点样式：填充/边框/文字颜色、形状、符号、热力图、条纹
- 分支颜色：按注释字段和值设置颜色/线宽
- 高亮：给节点添加背景高亮
- 数据集：COLORSTRIP / HEATMAP / SIMPLEBAR / SYMBOLS / TEXT / BINARY 的节点值表格
- 图例：颜色 + 文字行
- 布局、字体、背景、比例尺、导出

这些操作会写入当前运行中的插件配置，不需要手写数据集。

## 2. 高级数据集 JSON

在「高级 JSON → 数据集 JSON」中可以使用完整字段：

```json
[
  {
    "type": "HEATMAP",
    "label": "耐药性",
    "values": {
      "sample A": 0.2,
      "sample B": 0.8
    },
    "colors": ["#FEE2E2", "#FCA5A5", "#DC2626"],
    "min": 0,
    "max": 1
  },
  {
    "type": "SYMBOLS",
    "label": "耐药标记",
    "values": {
      "sample A": "★",
      "sample B": "●"
    },
    "color": "#DC2626"
  }
]
```

节点键默认使用叶节点标题。重复标题时请改用唯一标题，或在插件配置中使用支持 `id` 的规则。

## 3. 各数据集类型

### COLORSTRIP

```json
{
  "type": "COLORSTRIP",
  "label": "分组",
  "values": {
    "sample A": "#DC2626",
    "sample B": "#0284C7"
  }
}
```

### HEATMAP

```json
{
  "type": "HEATMAP",
  "label": "数值",
  "values": {"sample A": 0.2, "sample B": 0.9},
  "min": 0,
  "max": 1,
  "colors": ["#EFF6FF", "#3B82F6", "#1E3A8A"]
}
```

### SIMPLEBAR

```json
{
  "type": "SIMPLEBAR",
  "label": "丰度",
  "values": {"sample A": 12, "sample B": 35},
  "color": "#0F766E",
  "thickness": 8
}
```

支持多列时可用数组：

```json
"values": {"sample A": [12, 8, 3]}
```

### SYMBOLS

```json
{
  "type": "SYMBOLS",
  "label": "标记",
  "values": {"sample A": "★", "sample B": "●"},
  "color": "#DC2626"
}
```

### TEXT

```json
{
  "type": "TEXT",
  "label": "备注",
  "values": {"sample A": "耐甲氧西林", "sample B": "敏感"}
}
```

### BINARY

```json
{
  "type": "BINARY",
  "label": "是否存在",
  "values": {"sample A": 1, "sample B": 0},
  "color": "#7C3AED"
}
```

## 4. 数据集文件

如果树文件同目录存在：

```text
<树文件名>.annotations.txt
<树文件名>.itol.txt
<树文件名>.datasets.txt
```

插件会自动读取其中的 iTOL `DATASET_*` 块，与可视化配置一起叠加。

## 5. 分支规则/注释规则

高级 JSON 中的节点规则：

```json
[
  {
    "when": {"id": "节点 ID"},
    "style": {
      "fill": "#FEE2E2",
      "border": "#DC2626",
      "text_color": "#7F1D1D",
      "shape": "round",
      "symbol": "★",
      "heatmap": 0.8,
      "stripe": "phylo_stripe"
    }
  }
]
```

分支规则：

```json
[
  {
    "when": {"annotation": {"group": "细菌"}},
    "color": "#DC2626",
    "width": 2.6
  }
]
```

高亮：

```json
[
  {
    "match": {"title": "sample A"},
    "color": "#FEE2E2",
    "opacity": 0.45
  }
]
```

## 6. 说明

- 可视化操作覆盖常用字段；本教程中的完整 JSON 只用于工作台没有提供的组合。
- 本文件只是插件包内的说明，不会被当作插件入口执行，缺少或损坏也不会影响插件加载。
