# 数据血缘可视化平台 (DataLineageViz)

一个基于 React + Flask 的数据血缘可视化Web平台，支持：
- CSV/Excel 文件上传
- 拖拽字段生成柱状图、折线图、散点图
- 自动记录数据操作链路（原始数据 → 筛选 → 分组聚合 → 排序 → 图表）
- 修改原始数据后自动计算影响范围
- D3.js 力导向图展示受影响图表，颜色深浅表示影响程度
- 后端维护数据操作 DAG，每次操作生成新版本节点

## 项目结构

```
a77/
├── backend/          # Flask 后端
├── frontend/         # React 前端
└── README.md
```

## 快速开始

### 启动后端
```bash
cd backend
pip install -r requirements.txt
python app.py
```

### 启动前端
```bash
cd frontend
npm install
npm start
```
