import React, { useEffect, useRef, useState } from 'react';
import * as d3 from 'd3';
import { Card, Typography, Tag, Empty, Tooltip, Button, Space } from 'antd';
import { ZoomInOutlined, ZoomOutOutlined, ReloadOutlined, InfoCircleOutlined } from '@ant-design/icons';

const { Title, Text } = Typography;

const NODE_COLORS = {
  dataset: '#1890ff',
  filter: '#fa8c16',
  aggregate: '#52c41a',
  sort: '#722ed1',
  chart: '#f5222d',
  field: '#13c2c2',
  transform: '#eb2f96'
};

const NODE_SHAPES = {
  dataset: 'rect',
  filter: 'diamond',
  aggregate: 'triangle',
  sort: 'circle',
  chart: 'circle',
  field: 'hexagon',
  transform: 'pentagon'
};

const NODE_LABELS = {
  dataset: '原始数据',
  filter: '筛选',
  aggregate: '聚合',
  sort: '排序',
  chart: '图表',
  field: '字段',
  transform: '转换'
};

const getImpactColor = (score) => {
  if (score === undefined || score === null) return null;
  const s = Math.max(0, Math.min(1, score));
  return d3.interpolateRdYlGn(1 - s);
};

const drawNodeShape = (selection, d, size) => {
  const type = d.type || 'dataset';
  const shape = NODE_SHAPES[type] || 'circle';
  const color = d._impactColor || NODE_COLORS[type] || '#999';

  selection.selectAll('*').remove();

  const g = selection.append('g');

  switch (shape) {
    case 'rect': {
      g.append('rect')
        .attr('x', -size * 0.8)
        .attr('y', -size * 0.5)
        .attr('width', size * 1.6)
        .attr('height', size)
        .attr('rx', 4)
        .attr('ry', 4)
        .attr('fill', color)
        .attr('stroke', d._highlighted ? '#faad14' : '#fff')
        .attr('stroke-width', d._highlighted ? 3 : 2);
      break;
    }
    case 'diamond': {
      g.append('polygon')
        .attr('points', `0,${-size} ${size * 0.9},0 0,${size} ${-size * 0.9},0`)
        .attr('fill', color)
        .attr('stroke', d._highlighted ? '#faad14' : '#fff')
        .attr('stroke-width', d._highlighted ? 3 : 2);
      break;
    }
    case 'triangle': {
      g.append('polygon')
        .attr('points', `0,${-size * 1.1} ${size * 1.1},${size * 0.8} ${-size * 1.1},${size * 0.8}`)
        .attr('fill', color)
        .attr('stroke', d._highlighted ? '#faad14' : '#fff')
        .attr('stroke-width', d._highlighted ? 3 : 2);
      break;
    }
    case 'hexagon': {
      const hexSize = size * 0.95;
      const points = [];
      for (let i = 0; i < 6; i++) {
        const angle = (Math.PI / 3) * i - Math.PI / 2;
        points.push(`${hexSize * Math.cos(angle)},${hexSize * Math.sin(angle)}`);
      }
      g.append('polygon')
        .attr('points', points.join(' '))
        .attr('fill', color)
        .attr('stroke', d._highlighted ? '#faad14' : '#fff')
        .attr('stroke-width', d._highlighted ? 3 : 2);
      break;
    }
    case 'pentagon': {
      const pSize = size * 0.95;
      const points = [];
      for (let i = 0; i < 5; i++) {
        const angle = (2 * Math.PI / 5) * i - Math.PI / 2;
        points.push(`${pSize * Math.cos(angle)},${pSize * Math.sin(angle)}`);
      }
      g.append('polygon')
        .attr('points', points.join(' '))
        .attr('fill', color)
        .attr('stroke', d._highlighted ? '#faad14' : '#fff')
        .attr('stroke-width', d._highlighted ? 3 : 2);
      break;
    }
    case 'circle':
    default: {
      g.append('circle')
        .attr('r', size * 0.95)
        .attr('fill', color)
        .attr('stroke', d._highlighted ? '#faad14' : '#fff')
        .attr('stroke-width', d._highlighted ? 3 : 2);
      break;
    }
  }

  return g;
};

const buildMockData = () => {
  const nodes = [
    { id: 'dataset_1', type: 'dataset', label: '原始CSV数据', details: 'sales_data_2024.csv, 1000行 x 8列' },
    { id: 'field_region', type: 'field', label: 'region', details: '字段: 地区, string类型' },
    { id: 'field_sales', type: 'field', label: 'sales_amount', details: '字段: 销售金额, number类型' },
    { id: 'field_date', type: 'field', label: 'order_date', details: '字段: 订单日期, date类型' },
    { id: 'filter_1', type: 'filter', label: '筛选: 2024年', details: 'order_date >= 2024-01-01' },
    { id: 'agg_1', type: 'aggregate', label: '聚合: sum(sales)', details: '按 region 分组, 求和 sales_amount' },
    { id: 'sort_1', type: 'sort', label: '排序: 降序', details: '按 sales_amount 降序排列' },
    { id: 'chart_1', type: 'chart', label: '销售柱状图', details: 'Bar Chart: X=region, Y=sales_amount' },
    { id: 'agg_2', type: 'aggregate', label: '聚合: 按月', details: '按月份分组, 求和 sales_amount' },
    { id: 'chart_2', type: 'chart', label: '趋势折线图', details: 'Line Chart: 时间序列分析' },
    { id: 'chart_3', type: 'chart', label: '散点图', details: 'Scatter: 相关性分析' }
  ];

  const links = [
    { source: 'dataset_1', target: 'field_region' },
    { source: 'dataset_1', target: 'field_sales' },
    { source: 'dataset_1', target: 'field_date' },
    { source: 'field_date', target: 'filter_1' },
    { source: 'filter_1', target: 'agg_1' },
    { source: 'field_region', target: 'agg_1' },
    { source: 'field_sales', target: 'agg_1' },
    { source: 'agg_1', target: 'sort_1' },
    { source: 'sort_1', target: 'chart_1' },
    { source: 'filter_1', target: 'agg_2' },
    { source: 'field_date', target: 'agg_2' },
    { source: 'field_sales', target: 'agg_2' },
    { source: 'agg_2', target: 'chart_2' },
    { source: 'field_sales', target: 'chart_3' },
    { source: 'field_region', target: 'chart_3' }
  ];

  return { nodes, links };
};

export default function LineageGraph({ data, impactResults }) {
  const svgRef = useRef(null);
  const containerRef = useRef(null);
  const [dimensions, setDimensions] = useState({ width: 800, height: 600 });
  const [selectedNode, setSelectedNode] = useState(null);
  const [hasImpact, setHasImpact] = useState(false);
  const zoomRef = useRef(null);
  const gRef = useRef(null);

  useEffect(() => {
    setHasImpact(impactResults && Object.keys(impactResults).length > 0);
  }, [impactResults]);

  useEffect(() => {
    const updateSize = () => {
      if (containerRef.current) {
        const rect = containerRef.current.getBoundingClientRect();
        setDimensions({
          width: Math.max(rect.width - 48, 600),
          height: Math.max(rect.height - 120, 400)
        });
      }
    };
    updateSize();
    window.addEventListener('resize', updateSize);
    return () => window.removeEventListener('resize', updateSize);
  }, []);

  useEffect(() => {
    if (!svgRef.current || !dimensions.width) return;

    const graphData = (data && data.nodes && data.nodes.length > 0)
      ? data
      : buildMockData();

    const { nodes: rawNodes, links: rawLinks } = graphData;

    const nodes = rawNodes.map(n => {
      const impactScore = impactResults?.[n.id];
      return {
        ...n,
        _impactScore: impactScore,
        _impactColor: getImpactColor(impactScore),
        _highlighted: false
      };
    });

    const links = rawLinks.map(l => ({ ...l }));

    const width = dimensions.width;
    const height = dimensions.height;

    d3.select(svgRef.current).selectAll('*').remove();

    const svg = d3.select(svgRef.current)
      .attr('width', width)
      .attr('height', height)
      .style('background', '#fafafa')
      .style('border-radius', 8);

    const defs = svg.append('defs');

    defs.append('marker')
      .attr('id', 'arrowhead')
      .attr('viewBox', '-0 -5 10 10')
      .attr('refX', 28)
      .attr('refY', 0)
      .attr('orient', 'auto')
      .attr('markerWidth', 6)
      .attr('markerHeight', 6)
      .append('path')
      .attr('d', 'M0,-5L10,0L0,5')
      .attr('fill', '#999');

    defs.append('marker')
      .attr('id', 'arrowhead-highlight')
      .attr('viewBox', '-0 -5 10 10')
      .attr('refX', 28)
      .attr('refY', 0)
      .attr('orient', 'auto')
      .attr('markerWidth', 6)
      .attr('markerHeight', 6)
      .append('path')
      .attr('d', 'M0,-5L10,0L0,5')
      .attr('fill', '#faad14');

    const zoom = d3.zoom()
      .scaleExtent([0.2, 3])
      .on('zoom', (event) => {
        if (gRef.current) {
          gRef.current.attr('transform', event.transform);
        }
      });

    zoomRef.current = zoom;
    svg.call(zoom);

    const g = svg.append('g').attr('class', 'everything');
    gRef.current = g;

    const nodeMap = new Map(nodes.map(n => [n.id, n]));

    const simulation = d3.forceSimulation(nodes)
      .force('link', d3.forceLink(links).id(d => d.id).distance(100).strength(0.6))
      .force('charge', d3.forceManyBody().strength(-400))
      .force('center', d3.forceCenter(width / 2, height / 2))
      .force('collision', d3.forceCollide().radius(50));

    const link = g.append('g')
      .attr('class', 'links')
      .selectAll('line')
      .data(links)
      .join('line')
      .attr('stroke', '#bbb')
      .attr('stroke-opacity', 0.6)
      .attr('stroke-width', 1.5)
      .attr('marker-end', 'url(#arrowhead)');

    const node = g.append('g')
      .attr('class', 'nodes')
      .selectAll('g')
      .data(nodes)
      .join('g')
      .attr('class', 'node-group')
      .style('cursor', 'pointer');

    node.each(function(d) {
      const size = d.type === 'dataset' ? 28 : d.type === 'chart' ? 24 : 20;
      drawNodeShape(d3.select(this), d, size);
    });

    const labels = g.append('g')
      .attr('class', 'labels')
      .selectAll('text')
      .data(nodes)
      .join('text')
      .text(d => d.label)
      .attr('text-anchor', 'middle')
      .attr('dy', d => {
        const type = d.type || 'dataset';
        const shape = NODE_SHAPES[type] || 'circle';
        return shape === 'triangle' ? 42 : 38;
      })
      .attr('font-size', 11)
      .attr('font-weight', 500)
      .attr('fill', '#333')
      .attr('pointer-events', 'none')
      .each(function(d) {
        if (d._impactScore !== undefined && d._impactScore !== null) {
          d3.select(this)
            .append('tspan')
            .attr('x', 0)
            .attr('dy', 14)
            .attr('font-size', 10)
            .attr('fill', '#d4380d')
            .attr('font-weight', 600)
            .text(`⚠ ${(d._impactScore * 100).toFixed(0)}%`);
        }
      });

    const tooltip = d3.select('body')
      .append('div')
      .attr('class', 'lineage-tooltip')
      .style('position', 'absolute')
      .style('padding', '10px 14px')
      .style('background', 'rgba(0,0,0,0.85)')
      .style('color', '#fff')
      .style('border-radius', 6)
      .style('font-size', 12)
      .style('pointer-events', 'none')
      .style('opacity', 0)
      .style('z-index', 9999)
      .style('box-shadow', '0 4px 12px rgba(0,0,0,0.3)')
      .style('max-width', 280);

    node.on('mouseover', function(event, d) {
      tooltip
        .html(`
          <div style="font-weight:600;margin-bottom:6px;color:#faad14">${d.label}</div>
          <div style="color:#ccc">类型: ${NODE_LABELS[d.type] || d.type}</div>
          ${d._impactScore !== undefined && d._impactScore !== null ? `<div style="color:#ff4d4f;margin-top:4px">影响分数: ${(d._impactScore * 100).toFixed(1)}%</div>` : ''}
          ${d.details ? `<div style="color:#aaa;margin-top:4px;white-space:pre-wrap">${d.details}</div>` : ''}
          <div style="color:#666;margin-top:6px;font-size:10px">点击高亮上下游链路</div>
        `)
        .style('left', (event.pageX + 15) + 'px')
        .style('top', (event.pageY - 10) + 'px')
        .transition()
        .duration(200)
        .style('opacity', 1);
    })
    .on('mousemove', function(event) {
      tooltip
        .style('left', (event.pageX + 15) + 'px')
        .style('top', (event.pageY - 10) + 'px');
    })
    .on('mouseout', function() {
      tooltip.transition().duration(300).style('opacity', 0);
    })
    .on('click', function(event, d) {
      event.stopPropagation();
      const linkMapSource = new Map();
      const linkMapTarget = new Map();
      links.forEach(l => {
        const sId = typeof l.source === 'object' ? l.source.id : l.source;
        const tId = typeof l.target === 'object' ? l.target.id : l.target;
        if (!linkMapSource.has(sId)) linkMapSource.set(sId, []);
        linkMapSource.get(sId).push(tId);
        if (!linkMapTarget.has(tId)) linkMapTarget.set(tId, []);
        linkMapTarget.get(tId).push(sId);
      });

      const highlightIds = new Set([d.id]);
      const queue = [d.id];
      while (queue.length) {
        const cur = queue.shift();
        (linkMapSource.get(cur) || []).forEach(id => {
          if (!highlightIds.has(id)) { highlightIds.add(id); queue.push(id); }
        });
      }
      const queue2 = [d.id];
      while (queue2.length) {
        const cur = queue2.shift();
        (linkMapTarget.get(cur) || []).forEach(id => {
          if (!highlightIds.has(id)) { highlightIds.add(id); queue2.push(id); }
        });
      }

      nodes.forEach(n => { n._highlighted = highlightIds.has(n.id); });
      setSelectedNode(d);

      node.each(function(n) {
        const size = n.type === 'dataset' ? 28 : n.type === 'chart' ? 24 : 20;
        drawNodeShape(d3.select(this), n, size);
        d3.select(this).style('opacity', highlightIds.has(n.id) ? 1 : 0.25);
      });

      labels.style('opacity', n => highlightIds.has(n.id) ? 1 : 0.25);

      link.attr('stroke', l => {
        const sId = typeof l.source === 'object' ? l.source.id : l.source;
        const tId = typeof l.target === 'object' ? l.target.id : l.target;
        return (highlightIds.has(sId) && highlightIds.has(tId)) ? '#faad14' : '#ddd';
      })
      .attr('stroke-width', l => {
        const sId = typeof l.source === 'object' ? l.source.id : l.source;
        const tId = typeof l.target === 'object' ? l.target.id : l.target;
        return (highlightIds.has(sId) && highlightIds.has(tId)) ? 3 : 1;
      })
      .attr('stroke-opacity', l => {
        const sId = typeof l.source === 'object' ? l.source.id : l.source;
        const tId = typeof l.target === 'object' ? l.target.id : l.target;
        return (highlightIds.has(sId) && highlightIds.has(tId)) ? 1 : 0.3;
      })
      .attr('marker-end', l => {
        const sId = typeof l.source === 'object' ? l.source.id : l.source;
        const tId = typeof l.target === 'object' ? l.target.id : l.target;
        return (highlightIds.has(sId) && highlightIds.has(tId)) ? 'url(#arrowhead-highlight)' : 'url(#arrowhead)';
      });
    });

    svg.on('click', () => {
      nodes.forEach(n => { n._highlighted = false; });
      setSelectedNode(null);

      node.each(function(n) {
        const size = n.type === 'dataset' ? 28 : n.type === 'chart' ? 24 : 20;
        drawNodeShape(d3.select(this), n, size);
        d3.select(this).style('opacity', 1);
      });

      labels.style('opacity', 1);

      link
        .attr('stroke', '#bbb')
        .attr('stroke-opacity', 0.6)
        .attr('stroke-width', 1.5)
        .attr('marker-end', 'url(#arrowhead)');
    });

    const drag = d3.drag()
      .on('start', (event, d) => {
        if (!event.active) simulation.alphaTarget(0.3).restart();
        d.fx = d.x;
        d.fy = d.y;
      })
      .on('drag', (event, d) => {
        d.fx = event.x;
        d.fy = event.y;
      })
      .on('end', (event, d) => {
        if (!event.active) simulation.alphaTarget(0);
        d.fx = null;
        d.fy = null;
      });

    node.call(drag);

    simulation.on('tick', () => {
      link
        .attr('x1', d => {
          const s = typeof d.source === 'object' ? d.source : nodeMap.get(d.source);
          const t = typeof d.target === 'object' ? d.target : nodeMap.get(d.target);
          if (!s || !t) return 0;
          const dx = t.x - s.x;
          const dy = t.y - s.y;
          const dist = Math.sqrt(dx * dx + dy * dy) || 1;
          const offset = 25;
          return s.x + (dx / dist) * offset;
        })
        .attr('y1', d => {
          const s = typeof d.source === 'object' ? d.source : nodeMap.get(d.source);
          const t = typeof d.target === 'object' ? d.target : nodeMap.get(d.target);
          if (!s || !t) return 0;
          const dx = t.x - s.x;
          const dy = t.y - s.y;
          const dist = Math.sqrt(dx * dx + dy * dy) || 1;
          const offset = 25;
          return s.y + (dy / dist) * offset;
        })
        .attr('x2', d => {
          const s = typeof d.source === 'object' ? d.source : nodeMap.get(d.source);
          const t = typeof d.target === 'object' ? d.target : nodeMap.get(d.target);
          if (!s || !t) return 0;
          const dx = t.x - s.x;
          const dy = t.y - s.y;
          const dist = Math.sqrt(dx * dx + dy * dy) || 1;
          const offset = 28;
          return t.x - (dx / dist) * offset;
        })
        .attr('y2', d => {
          const s = typeof d.source === 'object' ? d.source : nodeMap.get(d.source);
          const t = typeof d.target === 'object' ? d.target : nodeMap.get(d.target);
          if (!s || !t) return 0;
          const dx = t.x - s.x;
          const dy = t.y - s.y;
          const dist = Math.sqrt(dx * dx + dy * dy) || 1;
          const offset = 28;
          return t.y - (dy / dist) * offset;
        });

      node.attr('transform', d => `translate(${d.x},${d.y})`);
      labels.attr('transform', d => `translate(${d.x},${d.y})`);
    });

    return () => {
      tooltip.remove();
      simulation.stop();
    };
  }, [dimensions, data, impactResults]);

  const handleZoom = (factor) => {
    if (svgRef.current && zoomRef.current) {
      const svg = d3.select(svgRef.current);
      svg.transition().duration(300).call(zoomRef.current.scaleBy, factor);
    }
  };

  const handleReset = () => {
    if (svgRef.current && zoomRef.current) {
      const svg = d3.select(svgRef.current);
      svg.transition().duration(300).call(zoomRef.current.transform, d3.zoomIdentity);
    }
  };

  return (
    <Card
      ref={containerRef}
      className="lineage-card"
      style={{ minHeight: 600 }}
      title={
        <Space>
          <Title level={4} style={{ margin: 0 }}>数据血缘 DAG 图</Title>
          {hasImpact && (
            <Tag color="red">
              <InfoCircleOutlined /> 影响分析已激活
            </Tag>
          )}
        </Space>
      }
      extra={
        <Space>
          <Tooltip title="放大">
            <Button size="small" icon={<ZoomInOutlined />} onClick={() => handleZoom(1.3)} />
          </Tooltip>
          <Tooltip title="缩小">
            <Button size="small" icon={<ZoomOutOutlined />} onClick={() => handleZoom(0.7)} />
          </Tooltip>
          <Tooltip title="重置视图">
            <Button size="small" icon={<ReloadOutlined />} onClick={handleReset} />
          </Tooltip>
        </Space>
      }
    >
      <div style={{ marginBottom: 16, display: 'flex', flexWrap: 'wrap', gap: 12 }}>
        {Object.entries(NODE_LABELS).map(([type, label]) => (
          <div key={type} style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <svg width="16" height="16">
              {(() => {
                const shape = NODE_SHAPES[type];
                const color = NODE_COLORS[type];
                if (shape === 'rect') {
                  return <rect x="2" y="4" width="12" height="8" rx="1" fill={color} />;
                } else if (shape === 'diamond') {
                  return <polygon points="8,1 15,8 8,15 1,8" fill={color} />;
                } else if (shape === 'triangle') {
                  return <polygon points="8,2 15,14 1,14" fill={color} />;
                } else if (shape === 'hexagon') {
                  const pts = [];
                  for (let i = 0; i < 6; i++) {
                    const a = (Math.PI / 3) * i - Math.PI / 2;
                    pts.push(`${8 + 7 * Math.cos(a)},${8 + 7 * Math.sin(a)}`);
                  }
                  return <polygon points={pts.join(' ')} fill={color} />;
                } else {
                  return <circle cx="8" cy="8" r="7" fill={color} />;
                }
              })()}
            </svg>
            <Text style={{ fontSize: 12 }}>{label}</Text>
          </div>
        ))}
        {hasImpact && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginLeft: 'auto' }}>
            <Text style={{ fontSize: 12 }}>影响程度：</Text>
            <div style={{ width: 160, height: 14, borderRadius: 3, background: 'linear-gradient(to right, #a0d911, #52c41a, #faad14, #fa8c16, #f5222d)' }} />
            <Text style={{ fontSize: 12 }}>低 → 高</Text>
          </div>
        )}
      </div>

      {selectedNode && (
        <div style={{
          marginBottom: 12,
          padding: '8px 12px',
          background: '#fffbe6',
          border: '1px solid #ffe58f',
          borderRadius: 4
        }}>
          <Text strong style={{ color: '#d46b08' }}>
            已选中节点: {selectedNode.label}
            {selectedNode._impactScore !== undefined && selectedNode._impactScore !== null && (
              <Tag color="red" style={{ marginLeft: 8 }}>
                影响 {(selectedNode._impactScore * 100).toFixed(0)}%
              </Tag>
            )}
          </Text>
          <Text type="secondary" style={{ marginLeft: 12, fontSize: 12 }}>
            （点击空白处取消高亮）
          </Text>
        </div>
      )}

      <svg ref={svgRef} className="lineage-svg" />
    </Card>
  );
}
