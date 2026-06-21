import React, { useMemo } from 'react';
import ReactECharts from 'echarts-for-react';
import { Card, Row, Col, Typography, Tag, Button, Popconfirm, Tooltip, Empty, Space } from 'antd';
import {
  DeleteOutlined,
  BarChartOutlined,
  LineChartOutlined,
  DotChartOutlined,
  InfoCircleOutlined,
  FireOutlined
} from '@ant-design/icons';

const { Title, Text } = Typography;

const getChartIcon = (type) => {
  switch (type) {
    case 'bar': return <BarChartOutlined />;
    case 'line': return <LineChartOutlined />;
    case 'scatter': return <DotChartOutlined />;
    default: return <BarChartOutlined />;
  }
};

const getImpactColor = (score) => {
  if (score === undefined || score === null) return null;
  const s = Math.max(0, Math.min(1, score));
  if (s < 0.2) return '#a0d911';
  if (s < 0.4) return '#52c41a';
  if (s < 0.6) return '#faad14';
  if (s < 0.8) return '#fa8c16';
  return '#f5222d';
};

const buildDefaultOption = (chart) => {
  const { x_fields, y_fields, chart_type, group_by, filters, sort, chartData } = chart;

  let series = [];
  let xAxisData = [];
  let legendData = [];

  if (chartData && chartData.labels) {
    xAxisData = chartData.labels;
    if (chartData.series) {
      series = chartData.series.map((s, idx) => ({
        name: s.name || (y_fields[idx] || `系列${idx + 1}`),
        type: chart_type,
        data: s.data,
        smooth: chart_type === 'line',
        itemStyle: chart_type === 'scatter' ? { opacity: 0.7 } : undefined
      }));
      legendData = series.map(s => s.name);
    }
  } else {
    if (y_fields && y_fields.length > 0) {
      y_fields.forEach((field, idx) => {
        series.push({
          name: field,
          type: chart_type,
          data: [10, 20, 30, 40, 50, 60].map(v => v + idx * 10),
          smooth: chart_type === 'line',
          itemStyle: chart_type === 'scatter' ? { opacity: 0.7 } : undefined
        });
      });
      xAxisData = x_fields && x_fields[0]
        ? ['A', 'B', 'C', 'D', 'E', 'F']
        : ['1', '2', '3', '4', '5', '6'];
      legendData = y_fields;
    }
  }

  return {
    title: {
      text: '',
      left: 'center',
      textStyle: { fontSize: 14 }
    },
    tooltip: {
      trigger: chart_type === 'scatter' ? 'item' : 'axis'
    },
    legend: {
      data: legendData,
      bottom: 0,
      type: 'scroll',
      textStyle: { fontSize: 11 }
    },
    grid: {
      left: 40,
      right: 20,
      top: 20,
      bottom: 40,
      containLabel: true
    },
    xAxis: {
      type: 'category',
      data: xAxisData,
      axisLabel: { fontSize: 10, rotate: xAxisData.length > 6 ? 30 : 0 }
    },
    yAxis: {
      type: 'value',
      axisLabel: { fontSize: 10 }
    },
    series: series
  };
};

const ChartCard = ({ chart, impactScore, onDelete }) => {
  const option = useMemo(() => buildDefaultOption(chart), [chart]);
  const impactColor = getImpactColor(impactScore);

  return (
    <Card
      size="small"
      hoverable
      className={`chart-card ${impactColor ? 'has-impact' : ''}`}
      style={{
        borderLeft: impactColor ? `4px solid ${impactColor}` : undefined,
        boxShadow: impactColor ? `0 2px 12px ${impactColor}33` : undefined
      }}
      title={
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          {getChartIcon(chart.chart_type || chart.config?.chart_type)}
          <Text ellipsis style={{ maxWidth: 180 }} strong>
            {chart.title || chart.config?.title || '未命名图表'}
          </Text>
          {impactScore !== undefined && impactScore !== null && (
            <Tooltip title={`影响分数: ${(impactScore * 100).toFixed(1)}%`}>
              <Tag color={impactColor} style={{ marginLeft: 'auto' }}>
                <FireOutlined /> {(impactScore * 100).toFixed(0)}%
              </Tag>
            </Tooltip>
          )}
        </div>
      }
      extra={
        <Space size={4}>
          <Tooltip title={
            <div>
              <div>X轴: {(chart.x_fields || chart.config?.x_fields || []).join(', ')}</div>
              <div>Y轴: {(chart.y_fields || chart.config?.y_fields || []).join(', ')}</div>
              {(chart.group_by || chart.config?.group_by)?.length > 0 && (
                <div>分组: {(chart.group_by || chart.config?.group_by).join(', ')}</div>
              )}
            </div>
          }>
            <Button type="text" size="small" icon={<InfoCircleOutlined />} />
          </Tooltip>
          <Popconfirm
            title="确定删除此图表？"
            onConfirm={() => onDelete(chart.id)}
            okText="删除"
            cancelText="取消"
          >
            <Button type="text" size="small" danger icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      }
    >
      <ReactECharts
        option={option}
        style={{ height: 220 }}
        notMerge={true}
        lazyUpdate={true}
      />
      <div style={{ marginTop: 8, display: 'flex', flexWrap: 'wrap', gap: 4 }}>
        {(chart.x_fields || chart.config?.x_fields || []).map(f => (
          <Tag key={`x_${f}`} color="blue" style={{ fontSize: 11 }}>X: {f}</Tag>
        ))}
        {(chart.y_fields || chart.config?.y_fields || []).map(f => (
          <Tag key={`y_${f}`} color="green" style={{ fontSize: 11 }}>Y: {f}</Tag>
        ))}
      </div>
    </Card>
  );
};

export default function ChartList({ charts, impactResults, onDelete }) {
  if (!charts || charts.length === 0) {
    return (
      <Card className="chart-list-card">
        <Title level={4} style={{ marginBottom: 16 }}>
          已创建图表
        </Title>
        <Empty description="暂无图表，请使用图表构建器创建" />
      </Card>
    );
  }

  return (
    <Card
      className="chart-list-card"
      title={
        <Title level={4} style={{ margin: 0 }}>
          已创建图表
          <Tag color="blue" style={{ marginLeft: 12 }}>{charts.length}</Tag>
          {Object.keys(impactResults || {}).length > 0 && (
            <Tag color="red" style={{ marginLeft: 8 }}>
              <FireOutlined /> {Object.keys(impactResults).length} 个受影响
            </Tag>
          )}
        </Title>
      }
    >
      <Row gutter={[16, 16]}>
        {charts.map(chart => (
          <Col key={chart.id} xs={24} sm={12} md={12} lg={8} xl={8}>
            <ChartCard
              chart={chart}
              impactScore={impactResults?.[chart.id]}
              onDelete={onDelete}
            />
          </Col>
        ))}
      </Row>
    </Card>
  );
}
