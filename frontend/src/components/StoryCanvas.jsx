import React, { useState, useCallback, useMemo, useRef, useEffect } from 'react';
import ReactFlow, {
  Background,
  Controls,
  MiniMap,
  addEdge,
  applyNodeChanges,
  applyEdgeChanges,
  Handle,
  Position,
  useNodesState,
  useEdgesState,
  MarkerType,
} from 'reactflow';
import 'reactflow/dist/style.css';
import {
  Layout,
  Button,
  Space,
  Typography,
  Input,
  Card,
  Tabs,
  List,
  Avatar,
  Tag,
  ColorPicker,
  Slider,
  Switch,
  Select,
  message,
  Drawer,
  Tooltip,
  Divider,
  Empty,
  Modal,
  Form,
  Upload,
} from 'antd';
import {
  PlusOutlined,
  FileTextOutlined,
  PictureOutlined,
  BarChartOutlined,
  LineChartOutlined,
  DeleteOutlined,
  LinkOutlined,
  DownloadOutlined,
  SaveOutlined,
  ArrowLeftOutlined,
  SettingOutlined,
  PlayCircleOutlined,
  FilterOutlined,
  UndoOutlined,
  EditOutlined,
} from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import html2canvas from 'html2canvas';
import { jsPDF } from 'jspdf';

import {
  getStory,
  updateStory,
  addStoryNode,
  updateStoryNode,
  deleteStoryNode,
  batchUpdateStoryNodes,
  addStoryEdge,
  updateStoryEdge,
  deleteStoryEdge,
  computeLinkedFilters,
  generateChart,
  listCharts,
} from '../services/api.js';

const { Header, Sider, Content } = Layout;
const { Title, Text } = Typography;
const { Option } = Select;

// ============================================================
//  自定义节点：文本节点
// ============================================================
const TextNode = ({ data, selected }) => {
  const { label, content, font_size = 14, font_weight = 'normal',
    text_color = '#333', background_color = 'transparent', onClick } = data;

  return (
    <div
      style={{
        padding: '8px 12px',
        background: background_color || 'transparent',
        color: text_color,
        fontSize: font_size,
        fontWeight: font_weight,
        borderRadius: 6,
        border: selected ? '2px solid #1890ff' : '1px solid #e8e8e8',
        cursor: 'pointer',
        minWidth: 80,
        minHeight: 30,
        background: '#fff',
        boxShadow: '0 1px 4px rgba(0,0,0,0.08)',
      }}
      onClick={(e) => { e.stopPropagation(); onClick && onClick(); }}
      className="story-text-node"
    >
      <Handle type="target" position={Position.Left} style={{ opacity: 0 }} />
      {content || label || '文本节点'}
      <Handle type="source" position={Position.Right} style={{ opacity: 0 }} />
    </div>
  );
};

// ============================================================
//  自定义节点：图片节点
// ============================================================
const ImageNode = ({ data, selected }) => {
  const { image_url, image_fit = 'cover', label, onClick } = data;

  return (
    <div
      style={{
        width: '100%',
        height: '100%',
        borderRadius: 8,
        overflow: 'hidden',
        border: selected ? '2px solid #1890ff' : '1px solid #e8e8e8',
        boxShadow: '0 1px 4px rgba(0,0,0,0.08)',
        background: '#fafafa',
        cursor: 'pointer',
        position: 'relative',
      }}
      onClick={(e) => { e.stopPropagation(); onClick && onClick(); }}
      className="story-image-node"
    >
      <Handle type="target" position={Position.Left} style={{ opacity: 0 }} />
      {image_url ? (
        <img
          src={image_url}
          alt={label || ''}
          style={{
            width: '100%',
            height: '100%',
            objectFit: image_fit,
            display: 'block',
          }}
        />
      ) : (
        <div style={{
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          height: '100%', color: '#aaa', fontSize: 12,
        }}>
          <PictureOutlined style={{ fontSize: 24, marginRight: 6 }} />
          点击添加图片
        </div>
      )}
      {label && (
        <div style={{
          position: 'absolute', bottom: 0, left: 0, right: 0,
          padding: '4px 8px', background: 'rgba(0,0,0,0.5)',
          color: '#fff', fontSize: 12,
        }}>{label}</div>
      )}
      <Handle type="source" position={Position.Right} style={{ opacity: 0 }} />
    </div>
  );
};

// ============================================================
//  自定义节点：图表节点
// ============================================================
const ChartNode = ({ data, selected }) => {
  const { chart_config, chart_data, label, is_linked, onClick, loading } = data;

  const option = useMemo(() => {
    if (!chart_data) return { title: { text: '加载中...', left: 'center', top: 'center', textStyle: { fontSize: 12, color: '#ccc' } } };
    try {
      return _buildEChartsOption(chart_data, chart_config);
    } catch (e) {
      return { title: { text: '图表数据错误', left: 'center' } };
    }
  }, [chart_data, chart_config]);

  return (
    <div
      style={{
        width: '100%',
        height: '100%',
        borderRadius: 8,
        overflow: 'hidden',
        border: selected ? '2px solid #1890ff' : (is_linked ? '2px solid #52c41a' : '1px solid #e8e8e8'),
        boxShadow: is_linked ? '0 2px 12px rgba(82, 196, 26, 0.3)' : '0 1px 4px rgba(0,0,0,0.08)',
        background: '#fff',
        cursor: 'pointer',
        position: 'relative',
        padding: 4,
        transition: 'all 0.3s',
      }}
      onClick={(e) => { e.stopPropagation(); onClick && onClick(); }}
      className="story-chart-node"
    >
      <Handle type="target" position={Position.Left} style={{ opacity: 0 }} />
      <div style={{ height: '100%', width: '100%' }}>
        {loading ? (
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%', color: '#999', fontSize: 12 }}>
            加载中...
          </div>
        ) : (
          <ReactECharts
            option={option}
            style={{ height: '100%', width: '100%' }}
            opts={{ renderer: 'svg' }}
          />
        )}
      </div>
      {label && (
        <div style={{
          position: 'absolute', top: 6, left: 6, right: 6,
          fontSize: 12, fontWeight: 600, color: '#333',
        }}>{label}</div>
      )}
      <Handle type="source" position={Position.Right} style={{ opacity: 0 }} />
    </div>
  );
};

// ECharts配置生成（简化版）
function _buildEChartsOption(chartData, config) {
  if (!chartData || !chartData.data || chartData.data.length === 0) {
    return { title: { text: '暂无数据', left: 'center', top: 'center', textStyle: { fontSize: 11, color: '#aaa' } } };
  }

  const records = chartData.data;
  const chartType = config?.chart_type || 'bar';
  const xField = config?.x_field || (config?.x_fields && config.x_fields[0]);
  const yFields = config?.y_fields || [];
  const groupBy = config?.group_by || [];

  const option = {
    grid: { left: 40, right: 20, top: 30, bottom: 30 },
    tooltip: { trigger: 'item' },
  };

  if (groupBy && groupBy.length > 0 && yFields.length > 0) {
    const groupField = groupBy[0];
    const groups = [...new Set(records.map(r => r[groupField]))].filter(Boolean);
    const xCats = xField ? [...new Set(records.map(r => r[xField]))].filter(Boolean) : groups;
    const series = [];
    const aggSuffix = config?.aggregations ? Object.values(config.aggregations)[0] : 'sum';

    if (xField) {
      groups.forEach(grp => {
        yFields.forEach(yf => {
          const sName = `${grp}-${yf}`;
          const sData = xCats.map(xc => {
            const row = records.find(r => r[xField] === xc && r[groupField] === grp);
            if (!row) return null;
            const vk = `${yf}_${aggSuffix}`;
            return row[vk] != null ? row[vk] : (row[yf] != null ? row[yf] : null);
          });
          if (sData.some(v => v != null)) {
            series.push({ name: sName, type: chartType === 'scatter' ? 'scatter' : 'bar', data: sData });
          }
        });
      });
    }

    return {
      ...option,
      legend: { data: series.map(s => s.name), top: 0, textStyle: { fontSize: 10 } },
      xAxis: { type: 'category', data: xCats, axisLabel: { fontSize: 10 } },
      yAxis: { type: 'value', axisLabel: { fontSize: 10 } },
      series,
    };
  }

  if (xField && yFields.length > 0) {
    const labels = records.map(r => r[xField]);
    const aggSuffix = config?.aggregations ? Object.values(config.aggregations)[0] : null;
    const series = yFields.map(yf => {
      const vk = aggSuffix ? `${yf}_${aggSuffix}` : yf;
      return {
        name: yf,
        type: chartType === 'line' ? 'line' : (chartType === 'scatter' ? 'scatter' : 'bar'),
        data: records.map(r => (r[vk] != null ? r[vk] : r[yf])),
        smooth: chartType === 'line',
      };
    });
    return {
      ...option,
      legend: { data: yFields, top: 0, textStyle: { fontSize: 10 } },
      xAxis: { type: 'category', data: labels, axisLabel: { fontSize: 10 } },
      yAxis: { type: 'value', axisLabel: { fontSize: 10 } },
      series,
    };
  }

  const keys = Object.keys(records[0] || {});
  return {
    ...option,
    series: [{ type: 'bar', data: records.slice(0, 20).map((r, i) => r[keys[1]] || 0) }],
  };
}

const nodeTypes = {
  text: TextNode,
  image: ImageNode,
  chart: ChartNode,
};

// ============================================================
//  主组件：故事线画布编辑器
// ============================================================
export default function StoryCanvas({ story: initialStory, charts, dataset, onBack, onSave }) {
  const [story, setStory] = useState(initialStory);
  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [selectedType, setSelectedType] = useState(null); // node | edge
  const [chartMap, setChartMap] = useState({});
  const [chartDataMap, setChartDataMap] = useState({}); // chart_id -> {config, data}
  const [chartPickerOpen, setChartPickerOpen] = useState(false);
  const [linkedNodeId, setLinkedNodeId] = useState(null); // 当前激活的联动节点
  const [isEditing, setIsEditing] = useState(true);
  const [siderTab, setSiderTab] = useState('library'); // library | settings | links
  const [saving, setSaving] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [availableCharts, setAvailableCharts] = useState([]);
  const canvasRef = useRef(null);
  const reactFlowWrapper = useRef(null);

  // 加载故事线数据
  useEffect(() => {
    if (!initialStory || !initialStory.id) return;
    _loadStoryData(initialStory.id);
  }, [initialStory?.id]);

  // 加载可用图表列表
  useEffect(() => {
    const fetchCharts = async () => {
      try {
        const list = await listCharts();
        setAvailableCharts(list || []);
        const map = {};
        (list || []).forEach(c => { map[c.chart_id] = c; });
        setChartMap(map);
      } catch (e) {
        console.warn('加载图表列表失败:', e);
      }
    };
    fetchCharts();
  }, [dataset?.id]);

  const _loadStoryData = async (sid) => {
    try {
      const s = await getStory(sid);
      setStory(s);
      // 转换为 react-flow 格式
      const rfNodes = (s.nodes || []).map(n => _storyNodeToRF(n));
      const rfEdges = (s.edges || []).map(e => _storyEdgeToRF(e));
      setNodes(rfNodes);
      setEdges(rfEdges);

      // 预加载所有图表的数据
      const chartNodes = (s.nodes || []).filter(n => n.node_type === 'chart' && n.chart_id);
      const cmap = {};
      const promises = chartNodes.map(async (node) => {
        try {
          const chartInfo = chartMap[node.chart_id] || {};
          const cfg = {
            chart_type: chartInfo.chart_type,
            x_field: chartInfo.x_field,
            y_fields: chartInfo.y_fields || [],
            group_by: chartInfo.group_by || [],
            aggregations: chartInfo.aggregations || {},
            filters: chartInfo.filters || [],
            sort: chartInfo.sort || [],
          };
          const result = await generateChart({
            dataset_id: s.dataset_id || dataset?.id || '',
            config: cfg,
          });
          cmap[node.chart_id] = {
            config: cfg,
            data: result.chart_data_raw?.data || result.chartData || [],
            raw_data: result.chart_data_raw,
          };
        } catch (e) {
          console.warn('加载图表失败:', node.chart_id, e);
        }
      });
      await Promise.all(promises);
      setChartDataMap(cmap);
    } catch (e) {
      console.error('加载故事线失败:', e);
      message.error('加载故事线失败');
    }
  };

  // StoryNode → ReactFlow Node
  const _storyNodeToRF = (n) => {
    const chartData = n.chart_id ? chartDataMap[n.chart_id] : null;
    return {
      id: n.id,
      type: n.node_type,
      position: { x: n.position?.x || 0, y: n.position?.y || 0 },
      data: {
        label: n.label,
        content: n.content,
        font_size: n.font_size,
        font_weight: n.font_weight,
        text_color: n.text_color,
        background_color: n.background_color,
        image_url: n.image_url,
        image_fit: n.image_fit,
        chart_id: n.chart_id,
        chart_config: chartData?.config,
        chart_data: chartData?.raw_data,
        is_linked: linkedNodeId && _isNodeLinked(n.id),
        onClick: () => _handleNodeClick(n.id),
      },
      style: {
        width: n.size?.width || 320,
        height: n.size?.height || 240,
      },
      zIndex: n.z_index || 1,
    };
  };

  // StoryEdge → ReactFlow Edge
  const _storyEdgeToRF = (e) => ({
    id: e.id,
    source: e.source,
    target: e.target,
    label: e.label,
    animated: e.animated,
    style: {
      stroke: e.color || '#1890ff',
      strokeWidth: e.stroke_width || 2,
    },
    type: e.line_type === 'straight' ? 'straight' : 'default',
    markerEnd: {
      type: MarkerType.ArrowClosed,
      color: e.color || '#1890ff',
    },
    data: {
      filters: e.filters || [],
      filter_mode: e.filter_mode,
    },
  });

  // 判断节点是否在联动链路上
  const _isNodeLinked = (nodeId) => {
    if (!linkedNodeId) return false;
    if (nodeId === linkedNodeId) return true;
    return edges.some(e => e.source === linkedNodeId && e.target === nodeId);
  };

  // 节点点击 → 触发联动筛选
  const _handleNodeClick = async (nodeId) => {
    if (!isEditing) {
      // 演示模式 → 触发联动筛选
      try {
        setLinkedNodeId(nodeId);
        const result = await computeLinkedFilters(story.id, nodeId);
        console.log('联动筛选结果:', result);

        // 对每个 target 图表应用筛选，重新加载数据
        const newChartData = { ...chartDataMap };
        const promises = (result.targets || []).map(async (t) => {
          try {
            const node = nodes.find(n => n.id === t.node_id);
            if (!node || !t.chart_id) return;
            const baseCfg = chartDataMap[t.chart_id]?.config || {};
            const mergedFilters = [
              ...(baseCfg.filters || []),
              ...(t.filters || []),
            ];
            const newCfg = { ...baseCfg, filters: mergedFilters };
            const r = await generateChart({
              dataset_id: dataset?.id || story.dataset_id || '',
              config: newCfg,
            });
            newChartData[t.chart_id] = {
              config: newCfg,
              data: r.chart_data_raw?.data,
              raw_data: r.chart_data_raw,
            };
          } catch (e) {
            console.warn('联动刷新图表失败:', t, e);
          }
        });
        await Promise.all(promises);
        setChartDataMap(newChartData);

        // 更新 node 数据（强制重渲染）
        setNodes(prev => prev.map(n => {
          if (n.type !== 'chart') return n;
          const chartId = n.data?.chart_id;
          const cd = newChartData[chartId];
          if (!cd) return n;
          return {
            ...n,
            data: {
              ...n.data,
              chart_config: cd.config,
              chart_data: cd.raw_data,
              is_linked: _isNodeLinked(n.id),
            },
          };
        }));

        message.success(`联动筛选：影响 ${result.target_count} 个图表`);
      } catch (e) {
        console.error('联动筛选失败:', e);
        message.warn('联动筛选失败');
      }
    } else {
      setSelectedId(nodeId);
      setSelectedType('node');
      setSiderTab('settings');
    }
  };

  // 连线
  const onConnect = useCallback(async (params) => {
    if (!isEditing) return;
    try {
      const newEdge = await addStoryEdge(story.id, {
        source: params.source,
        target: params.target,
        label: '',
        animated: false,
        color: '#1890ff',
        line_type: 'bezier',
        filters: [],
        filter_mode: 'append',
      });
      setEdges((eds) => addEdge(_storyEdgeToRF(newEdge), eds));
      message.success('连线已添加，请在右侧配置联动筛选');
      setSelectedId(newEdge.id);
      setSelectedType('edge');
      setSiderTab('links');
    } catch (e) {
      message.error('添加连线失败');
    }
  }, [story?.id, isEditing]);

  // 节点拖拽结束 → 保存位置
  const onNodeDragStop = useCallback((_, node) => {
    // 批量更新可以做防抖
    _debounceSaveNodes();
  }, []);

  const _debounceSaveNodes = useMemo(() => {
    let timer = null;
    return () => {
      if (timer) clearTimeout(timer);
      timer = setTimeout(async () => {
        if (!story?.id) return;
        try {
          const nodeData = nodes.map(n => ({
            id: n.id,
            position: n.position,
            size: { width: n.style?.width || 320, height: n.style?.height || 240 },
          }));
          await batchUpdateStoryNodes(story.id, nodeData);
        } catch (e) {
          console.warn('批量保存节点位置失败:', e);
        }
      }, 500);
    };
  }, [nodes, story?.id]);

  // 添加节点
  const addNode = async (nodeType, extraData = {}) => {
    if (!story?.id) return;
    try {
      const pos = { x: 100 + Math.random() * 200, y: 100 + Math.random() * 200 };
      const node = await addStoryNode(story.id, {
        node_type: nodeType,
        position: pos,
        label: extraData.label || (nodeType === 'chart' ? '图表' : (nodeType === 'text' ? '文本' : '图片')),
        ...extraData,
      });
      setNodes(prev => [...prev, _storyNodeToRF(node)]);
      setSelectedId(node.id);
      setSelectedType('node');

      // 如果是图表节点，加载图表数据
      if (nodeType === 'chart' && node.chart_id) {
        try {
          const chartInfo = chartMap[node.chart_id] || {};
          const cfg = {
            chart_type: chartInfo.chart_type,
            x_field: chartInfo.x_field,
            y_fields: chartInfo.y_fields || [],
            group_by: chartInfo.group_by || [],
            aggregations: chartInfo.aggregations || {},
            filters: chartInfo.filters || [],
            sort: chartInfo.sort || [],
          };
          const result = await generateChart({
            dataset_id: dataset?.id || story.dataset_id || '',
            config: cfg,
          });
          setChartDataMap(prev => ({
            ...prev,
            [node.chart_id]: {
              config: cfg,
              data: result.chart_data_raw?.data,
              raw_data: result.chart_data_raw,
            },
          }));
        } catch (e) {
          console.warn('加载图表数据失败:', e);
        }
      }

      message.success('节点已添加');
    } catch (e) {
      message.error('添加节点失败');
    }
  };

  // 删除选中元素
  const deleteSelected = async () => {
    if (!selectedId) return;
    try {
      if (selectedType === 'node') {
        await deleteStoryNode(story.id, selectedId);
        setNodes(prev => prev.filter(n => n.id !== selectedId));
        setEdges(prev => prev.filter(e => e.source !== selectedId && e.target !== selectedId));
      } else if (selectedType === 'edge') {
        await deleteStoryEdge(story.id, selectedId);
        setEdges(prev => prev.filter(e => e.id !== selectedId));
      }
      setSelectedId(null);
      setSelectedType(null);
      message.success('已删除');
    } catch (e) {
      message.error('删除失败');
    }
  };

  // 更新节点属性
  const updateNodeData = async (nodeId, data) => {
    try {
      const updated = await updateStoryNode(story.id, nodeId, data);
      setNodes(prev => prev.map(n => n.id === nodeId ? _storyNodeToRF(updated) : n));
    } catch (e) {
      message.error('更新失败');
    }
  };

  // 更新连线属性
  const updateEdgeData = async (edgeId, data) => {
    try {
      const updated = await updateStoryEdge(story.id, edgeId, data);
      setEdges(prev => prev.map(e => e.id === edgeId ? _storyEdgeToRF(updated) : e));
    } catch (e) {
      message.error('更新失败');
    }
  };

  // 保存整个故事线
  const saveStory = async () => {
    setSaving(true);
    try {
      await updateStory(story.id, {
        title: story.title,
        description: story.description,
      });
      message.success('保存成功');
      if (onSave) onSave();
    } catch (e) {
      message.error('保存失败');
    } finally {
      setSaving(false);
    }
  };

  // 导出 PDF
  const exportPDF = async () => {
    if (!reactFlowWrapper.current) return;
    setExporting(true);
    try {
      const canvas = await html2canvas(reactFlowWrapper.current, {
        scale: 2,
        useCORS: true,
        allowTaint: true,
        backgroundColor: '#f5f7fa',
      });
      const imgData = canvas.toDataURL('image/png');

      const pdf = new jsPDF({
        orientation: canvas.width > canvas.height ? 'landscape' : 'portrait',
        unit: 'px',
        format: [canvas.width, canvas.height],
      });
      pdf.addImage(imgData, 'PNG', 0, 0, canvas.width, canvas.height);
      pdf.save(`${story.title || 'story'}.pdf`);
      message.success('PDF 导出成功');
    } catch (e) {
      console.error('导出PDF失败:', e);
      message.error('导出PDF失败: ' + e.message);
    } finally {
      setExporting(false);
    }
  };

  // 重置联动
  const resetLink = async () => {
    setLinkedNodeId(null);
    // 重新加载所有图表原始数据
    await _loadStoryData(story.id);
    message.info('已重置联动筛选');
  };

  const selectedNode = nodes.find(n => n.id === selectedId);
  const selectedEdge = edges.find(e => e.id === selectedId);

  return (
    <Layout style={{ height: '100%', background: '#fff' }}>
      <Header style={{
        background: '#fff',
        borderBottom: '1px solid #f0f0f0',
        padding: '0 16px',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        height: 56,
      }}>
        <Space>
          <Button icon={<ArrowLeftOutlined />} onClick={onBack}>返回</Button>
          <Input
            value={story?.title || ''}
            onChange={(e) => setStory(s => ({ ...s, title: e.target.value }))}
            style={{ width: 280, fontSize: 16, fontWeight: 600 }}
            bordered={false}
          />
          <Tag color={isEditing ? 'blue' : 'green'}>
            {isEditing ? '编辑模式' : '演示模式'}
          </Tag>
        </Space>
        <Space>
          {!isEditing && (
            <Button icon={<UndoOutlined />} onClick={resetLink}>重置联动</Button>
          )}
          <Button
            type={isEditing ? 'default' : 'primary'}
            icon={isEditing ? <PlayCircleOutlined /> : <EditOutlined />}
            onClick={() => setIsEditing(!isEditing)}
          >
            {isEditing ? '进入演示模式' : '返回编辑'}
          </Button>
          <Button icon={<DownloadOutlined />} onClick={exportPDF} loading={exporting}>
            导出 PDF
          </Button>
          <Button type="primary" icon={<SaveOutlined />} onClick={saveStory} loading={saving}>
            保存
          </Button>
        </Space>
      </Header>

      <Layout>
        {isEditing && (
          <Sider width={240} theme="light" style={{ borderRight: '1px solid #f0f0f0' }}>
            <Tabs
              activeKey={siderTab}
              onChange={setSiderTab}
              size="small"
              items={[
                {
                  key: 'library',
                  label: <span><PlusOutlined /> 组件库</span>,
                  children: (
                    <div style={{ padding: 12 }}>
                      <Text type="secondary" style={{ fontSize: 12 }}>拖拽到画布添加节点</Text>
                      <Divider style={{ margin: '12px 0' }} />
                      <Space direction="vertical" style={{ width: '100%' }} size="small">
                        <Button
                          block
                          icon={<FileTextOutlined />}
                          onClick={() => addNode('text', { content: '双击编辑文字', font_size: 16, font_weight: 'bold' })}
                        >
                          添加标题
                        </Button>
                        <Button
                          block
                          icon={<FileTextOutlined />}
                          onClick={() => addNode('text', { content: '这是一段说明文字...', font_size: 13 })}
                        >
                          添加文本
                        </Button>
                        <Button
                          block
                          icon={<BarChartOutlined />}
                          onClick={() => setChartPickerOpen(true)}
                        >
                          添加图表
                        </Button>
                        <Button
                          block
                          icon={<PictureOutlined />}
                          onClick={() => addNode('image', { label: '图片' })}
                        >
                          添加图片
                        </Button>
                      </Space>

                      <Divider style={{ margin: '20px 0 12px' }} />
                      <Text type="secondary" style={{ fontSize: 12 }}>提示：</Text>
                      <ul style={{ fontSize: 12, color: '#888', paddingLeft: 16, lineHeight: 1.8 }}>
                        <li>拖拽节点右下角可调整大小</li>
                        <li>从节点边缘拖出可创建连线</li>
                        <li>连线可绑定筛选条件</li>
                        <li>演示模式下点击触发联动</li>
                      </ul>
                    </div>
                  ),
                },
                {
                  key: 'settings',
                  label: <span><SettingOutlined /> 属性</span>,
                  children: selectedId && selectedType === 'node' && selectedNode ? (
                    <div style={{ padding: 12 }}>
                      <Text strong>节点属性</Text>
                      <Divider style={{ margin: '8px 0' }} />
                      {selectedNode.type === 'text' && (
                        <Space direction="vertical" style={{ width: '100%' }} size="middle">
                          <div>
                            <Text type="secondary" style={{ fontSize: 12 }}>文本内容</Text>
                            <Input.TextArea
                              value={selectedNode.data.content || ''}
                              rows={4}
                              onChange={(e) => {
                                const v = e.target.value;
                                setNodes(prev => prev.map(n =>
                                  n.id === selectedId ? { ...n, data: { ...n.data, content: v } } : n
                                ));
                              }}
                              onBlur={(e) => updateNodeData(selectedId, { content: e.target.value })}
                            />
                          </div>
                          <div>
                            <Text type="secondary" style={{ fontSize: 12 }}>字体大小</Text>
                            <Slider
                              min={10}
                              max={48}
                              value={selectedNode.data.font_size || 14}
                              onChange={(v) => {
                                setNodes(prev => prev.map(n =>
                                  n.id === selectedId ? { ...n, data: { ...n.data, font_size: v } } : n
                                ));
                              }}
                              onChangeComplete={(v) => updateNodeData(selectedId, { font_size: v })}
                            />
                          </div>
                          <div>
                            <Text type="secondary" style={{ fontSize: 12 }}>加粗</Text>
                            <Switch
                              checked={selectedNode.data.font_weight === 'bold'}
                              onChange={(v) => {
                                const w = v ? 'bold' : 'normal';
                                setNodes(prev => prev.map(n =>
                                  n.id === selectedId ? { ...n, data: { ...n.data, font_weight: w } } : n
                                ));
                                updateNodeData(selectedId, { font_weight: w });
                              }}
                            />
                          </div>
                          <div>
                            <Text type="secondary" style={{ fontSize: 12 }}>文字颜色</Text>
                            <ColorPicker
                              value={selectedNode.data.text_color || '#333'}
                              onChange={(c) => {
                                setNodes(prev => prev.map(n =>
                                  n.id === selectedId ? { ...n, data: { ...n.data, text_color: c.toHexString() } } : n
                                ));
                              }}
                              onChangeComplete={(c) => updateNodeData(selectedId, { text_color: c.toHexString() })}
                              showText
                            />
                          </div>
                        </Space>
                      )}
                      {selectedNode.type === 'image' && (
                        <Space direction="vertical" style={{ width: '100%' }} size="middle">
                          <div>
                            <Text type="secondary" style={{ fontSize: 12 }}>图片链接</Text>
                            <Input
                              value={selectedNode.data.image_url || ''}
                              onChange={(e) => {
                                const v = e.target.value;
                                setNodes(prev => prev.map(n =>
                                  n.id === selectedId ? { ...n, data: { ...n.data, image_url: v } } : n
                                ));
                              }}
                              onBlur={(e) => updateNodeData(selectedId, { image_url: e.target.value })}
                              placeholder="请输入图片URL"
                            />
                          </div>
                          <div>
                            <Text type="secondary" style={{ fontSize: 12 }}>填充方式</Text>
                            <Select
                              value={selectedNode.data.image_fit || 'cover'}
                              style={{ width: '100%' }}
                              onChange={(v) => {
                                setNodes(prev => prev.map(n =>
                                  n.id === selectedId ? { ...n, data: { ...n.data, image_fit: v } } : n
                                ));
                                updateNodeData(selectedId, { image_fit: v });
                              }}
                            >
                              <Option value="cover">覆盖</Option>
                              <Option value="contain">包含</Option>
                              <Option value="fill">拉伸</Option>
                            </Select>
                          </div>
                        </Space>
                      )}
                      {selectedNode.type === 'chart' && (
                        <div>
                          <p style={{ fontSize: 12, color: '#888' }}>图表ID: {selectedNode.data.chart_id}</p>
                          <p style={{ fontSize: 12, color: '#888' }}>
                            类型: {chartMap[selectedNode.data.chart_id]?.chart_type || 'chart'}
                          </p>
                        </div>
                      )}
                      <Divider />
                      <Button
                        danger
                        block
                        icon={<DeleteOutlined />}
                        onClick={deleteSelected}
                      >
                        删除节点
                      </Button>
                    </div>
                  ) : (
                    <div style={{ padding: 20, textAlign: 'center', color: '#999', fontSize: 12 }}>
                      点击选中节点以编辑属性
                    </div>
                  ),
                },
                {
                  key: 'links',
                  label: <span><LinkOutlined /> 连线</span>,
                  children: selectedId && selectedType === 'edge' && selectedEdge ? (
                    <EdgeSettings
                      edge={selectedEdge}
                      onChange={(data) => updateEdgeData(selectedId, data)}
                      onDelete={deleteSelected}
                      fields={dataset?.columns?.map(c => c.name) || []}
                    />
                  ) : (
                    <div style={{ padding: 20, textAlign: 'center', color: '#999', fontSize: 12 }}>
                      点击连线以配置筛选条件
                    </div>
                  ),
                },
              ]}
            />
          </Sider>
        )}

        <Content ref={reactFlowWrapper} style={{ position: 'relative' }}>
          <div style={{ width: '100%', height: '100%' }} ref={canvasRef}>
            <ReactFlow
              nodes={nodes}
              edges={edges}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onConnect={onConnect}
              onNodeDragStop={onNodeDragStop}
              onPaneClick={() => { setSelectedId(null); setSelectedType(null); }}
              nodeTypes={nodeTypes}
              fitView
              style={{ background: '#f5f7fa' }}
              minZoom={0.2}
              maxZoom={2}
              nodesDraggable={isEditing}
              nodesConnectable={isEditing}
              elementsSelectable={isEditing}
            >
              <Background color="#ddd" gap={20} />
              <Controls />
              <MiniMap pannable zoomable />
            </ReactFlow>
          </div>
        </Content>
      </Layout>

      <ChartPickerModal
        open={chartPickerOpen}
        charts={availableCharts}
        onCancel={() => setChartPickerOpen(false)}
        onSelect={(chart) => {
          addNode('chart', {
            chart_id: chart.chart_id,
            label: chart.title || '图表',
            size: { width: 400, height: 300 },
          });
          setChartPickerOpen(false);
        }}
      />
    </Layout>
  );
}

// ============================================================
//  连线设置面板（筛选条件配置）
// ============================================================
function EdgeSettings({ edge, onChange, onDelete, fields }) {
  const [filters, setFilters] = useState(edge.data?.filters || []);
  const [label, setLabel] = useState(edge.label || '');
  const [color, setColor] = useState(edge.style?.stroke || '#1890ff');
  const [animated, setAnimated] = useState(edge.animated || false);
  const [filterMode, setFilterMode] = useState(edge.data?.filter_mode || 'append');

  const addFilter = () => {
    const newFilters = [...filters, { column: '', operator: 'eq', value: '' }];
    setFilters(newFilters);
    onChange({ filters: newFilters });
  };

  const updateFilter = (idx, key, value) => {
    const newFilters = [...filters];
    newFilters[idx] = { ...newFilters[idx], [key]: value };
    setFilters(newFilters);
    onChange({ filters: newFilters });
  };

  const removeFilter = (idx) => {
    const newFilters = filters.filter((_, i) => i !== idx);
    setFilters(newFilters);
    onChange({ filters: newFilters });
  };

  const sampleFields = fields.length > 0 ? fields : ['地区', '月份', '产品', '销售额', '利润', '订单数'];

  return (
    <div style={{ padding: 12 }}>
      <Text strong>连线设置</Text>
      <Divider style={{ margin: '8px 0' }} />

      <Space direction="vertical" style={{ width: '100%' }} size="middle">
        <div>
          <Text type="secondary" style={{ fontSize: 12 }}>连线标签</Text>
          <Input
            value={label}
            onChange={(e) => { setLabel(e.target.value); onChange({ label: e.target.value }); }}
            placeholder="如：筛选华东地区"
          />
        </div>
        <div>
          <Text type="secondary" style={{ fontSize: 12 }}>颜色</Text>
          <ColorPicker
            value={color}
            onChange={(c) => {
              setColor(c.toHexString());
              onChange({ color: c.toHexString() });
            }}
            showText
          />
        </div>
        <div>
          <Text type="secondary" style={{ fontSize: 12 }}>动画效果</Text>
          <Switch
            checked={animated}
            onChange={(v) => { setAnimated(v); onChange({ animated: v }); }}
          />
        </div>
        <div>
          <Text type="secondary" style={{ fontSize: 12 }}>筛选模式</Text>
          <Select
            value={filterMode}
            style={{ width: '100%' }}
            onChange={(v) => { setFilterMode(v); onChange({ filter_mode: v }); }}
          >
            <Option value="append">追加（叠加）</Option>
            <Option value="replace">替换（覆盖原有筛选）</Option>
          </Select>
        </div>
      </Space>

      <Divider />
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <Text strong>筛选条件 ({filters.length})</Text>
        <Button size="small" type="primary" icon={<PlusOutlined />} onClick={addFilter}>
          添加
        </Button>
      </div>

      {filters.length === 0 && (
        <div style={{ textAlign: 'center', padding: 20, color: '#aaa', fontSize: 12 }}>
          <FilterOutlined style={{ fontSize: 24, marginBottom: 8 }} />
          <div>暂无筛选条件</div>
          <div style={{ fontSize: 11, marginTop: 4 }}>点击添加，设置联动规则</div>
        </div>
      )}

      {filters.map((f, idx) => (
        <Card key={idx} size="small" style={{ marginTop: 8, borderRadius: 4 }}>
          <Space direction="vertical" style={{ width: '100%' }} size="small">
            <Select
              value={f.column}
              style={{ width: '100%' }}
              placeholder="选择字段"
              onChange={(v) => updateFilter(idx, 'column', v)}
              showSearch
            >
              {sampleFields.map(fld => (
                <Option key={fld} value={fld}>{fld}</Option>
              ))}
            </Select>
            <Select
              value={f.operator}
              style={{ width: '100%' }}
              onChange={(v) => updateFilter(idx, 'operator', v)}
            >
              <Option value="eq">等于</Option>
              <Option value="neq">不等于</Option>
              <Option value="gt">大于</Option>
              <Option value="gte">大于等于</Option>
              <Option value="lt">小于</Option>
              <Option value="lte">小于等于</Option>
              <Option value="contains">包含</Option>
              <Option value="in">包含于</Option>
            </Select>
            <Input
              value={f.value}
              placeholder="值"
              onChange={(e) => updateFilter(idx, 'value', e.target.value)}
            />
            <Button
              size="small"
              danger
              type="text"
              icon={<DeleteOutlined />}
              onClick={() => removeFilter(idx)}
              style={{ alignSelf: 'flex-end' }}
            >
              删除
            </Button>
          </Space>
        </Card>
      ))}

      <Divider />
      <Button danger block icon={<DeleteOutlined />} onClick={onDelete}>
        删除连线
      </Button>
    </div>
  );
}

// ============================================================
//  图表选择弹窗
// ============================================================
function ChartPickerModal({ open, charts, onCancel, onSelect }) {
  return (
    <Modal
      title="选择图表"
      open={open}
      onCancel={onCancel}
      footer={null}
      width={600}
    >
      {charts.length === 0 ? (
        <Empty description="还没有创建图表，请先在数据管理页创建" />
      ) : (
        <List
          grid={{ gutter: 12, column: 2 }}
          dataSource={charts}
          renderItem={(chart) => (
            <List.Item>
              <Card
                hoverable
                size="small"
                onClick={() => onSelect(chart)}
                style={{ cursor: 'pointer' }}
              >
                <Card.Meta
                  avatar={
                    <Avatar
                      icon={chart.chart_type === 'line' ? <LineChartOutlined /> : <BarChartOutlined />}
                      style={{ background: '#e6f7ff', color: '#1890ff' }}
                    />
                  }
                  title={chart.title || chart.chart_id}
                  description={
                    <Space size={4}>
                      <Tag color="blue">{chart.chart_type}</Tag>
                      <span style={{ fontSize: 12, color: '#999' }}>
                        {chart.data_row_count || 0} 行数据
                      </span>
                    </Space>
                  }
                />
              </Card>
            </List.Item>
          )}
        />
      )}
    </Modal>
  );
}
