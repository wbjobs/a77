import React, { useState } from 'react';
import { useDrop } from 'react-dnd';
import { Card, Button, Radio, Select, Input, Space, Typography, Tag, Tooltip, message } from 'antd';
import {
  BarChartOutlined,
  LineChartOutlined,
  DotChartOutlined,
  CloseOutlined,
  MenuUnfoldOutlined,
  ColumnHeightOutlined,
  FilterOutlined,
  PartitionOutlined,
  SortAscendingOutlined,
  ThunderboltOutlined
} from '@ant-design/icons';

const { Title, Text } = Typography;

const DropZone = ({ axis, fields, onRemove, onDrop, icon, placeholder, acceptTypes }) => {
  const [{ isOver, canDrop }, drop] = useDrop(() => ({
    accept: 'FIELD',
    canDrop: (item) => {
      if (!acceptTypes) return true;
      return acceptTypes.includes(item.field.type?.toLowerCase());
    },
    drop: (item) => onDrop(axis, item.field),
    collect: (monitor) => ({
      isOver: monitor.isOver(),
      canDrop: monitor.canDrop()
    })
  }), [axis, onDrop, acceptTypes]);

  const getBgColor = () => {
    if (isOver && canDrop) return '#e6f7ff';
    if (isOver && !canDrop) return '#fff1f0';
    if (fields.length > 0) return '#f6ffed';
    return '#fafafa';
  };

  const getBorderColor = () => {
    if (isOver && canDrop) return '#1890ff';
    if (isOver && !canDrop) return '#ff4d4f';
    return '#d9d9d9';
  };

  return (
    <div
      ref={drop}
      style={{
        minHeight: 60,
        padding: 12,
        border: `2px dashed ${getBorderColor()}`,
        borderRadius: 8,
        background: getBgColor(),
        transition: 'all 0.2s'
      }}
    >
      <div style={{ marginBottom: 8, display: 'flex', alignItems: 'center', gap: 6 }}>
        {icon}
        <Text strong>{axis}轴</Text>
        {fields.length > 0 && (
          <Tag color="blue" style={{ marginLeft: 'auto' }}>{fields.length} 个字段</Tag>
        )}
      </div>
      {fields.length === 0 ? (
        <Text type="secondary" style={{ fontSize: 13 }}>
          {placeholder}
        </Text>
      ) : (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
          {fields.map((field, idx) => (
            <Tag
              key={`${field.name}_${idx}`}
              closable
              onClose={(e) => {
                e.preventDefault();
                onRemove(axis, idx);
              }}
              style={{ padding: '2px 8px', fontSize: 13 }}
              color="blue"
            >
              {field.name}
              <Text type="secondary" style={{ marginLeft: 4, fontSize: 11 }}>
                ({field.type || 'str'})
              </Text>
            </Tag>
          ))}
        </div>
      )}
    </div>
  );
};

const FilterCondition = ({ index, condition, fields, onChange, onRemove }) => {
  return (
    <Space style={{ marginBottom: 8 }}>
      <Select
        style={{ width: 150 }}
        size="small"
        placeholder="选择字段"
        value={condition.field}
        options={fields.map(f => ({ label: f.name, value: f.name }))}
        onChange={(v) => onChange(index, { ...condition, field: v })}
      />
      <Select
        style={{ width: 100 }}
        size="small"
        value={condition.operator}
        onChange={(v) => onChange(index, { ...condition, operator: v })}
        options={[
          { label: '=', value: 'eq' },
          { label: '≠', value: 'neq' },
          { label: '>', value: 'gt' },
          { label: '<', value: 'lt' },
          { label: '≥', value: 'gte' },
          { label: '≤', value: 'lte' },
          { label: '包含', value: 'contains' }
        ]}
      />
      <Input
        size="small"
        style={{ width: 130 }}
        placeholder="值"
        value={condition.value}
        onChange={(e) => onChange(index, { ...condition, value: e.target.value })}
      />
      <Button
        type="text"
        danger
        size="small"
        icon={<CloseOutlined />}
        onClick={() => onRemove(index)}
      />
    </Space>
  );
};

const SortConfig = ({ sort, fields, onChange }) => {
  return (
    <Space>
      <Select
        style={{ width: 150 }}
        size="small"
        placeholder="排序字段"
        value={sort.field}
        allowClear
        options={fields.map(f => ({ label: f.name, value: f.name }))}
        onChange={(v) => onChange({ ...sort, field: v })}
      />
      <Select
        style={{ width: 100 }}
        size="small"
        value={sort.order || 'asc'}
        onChange={(v) => onChange({ ...sort, order: v })}
        options={[
          { label: '升序', value: 'asc' },
          { label: '降序', value: 'desc' }
        ]}
      />
    </Space>
  );
};

export default function ChartBuilder({ fields, onGenerateChart, loading }) {
  const [chartType, setChartType] = useState('bar');
  const [xFields, setXFields] = useState([]);
  const [yFields, setYFields] = useState([]);
  const [groupBy, setGroupBy] = useState([]);
  const [filters, setFilters] = useState([]);
  const [sort, setSort] = useState({ field: null, order: 'asc' });
  const [chartTitle, setChartTitle] = useState('');

  const handleDrop = (axis, field) => {
    if (axis === 'X') {
      if (!xFields.find(f => f.name === field.name)) {
        setXFields([...xFields, field]);
      }
    } else if (axis === 'Y') {
      if (!yFields.find(f => f.name === field.name)) {
        setYFields([...yFields, field]);
      }
    }
  };

  const handleRemove = (axis, idx) => {
    if (axis === 'X') {
      setXFields(xFields.filter((_, i) => i !== idx));
    } else if (axis === 'Y') {
      setYFields(yFields.filter((_, i) => i !== idx));
    }
  };

  const handleFilterChange = (idx, condition) => {
    const newFilters = [...filters];
    newFilters[idx] = condition;
    setFilters(newFilters);
  };

  const handleFilterRemove = (idx) => {
    setFilters(filters.filter((_, i) => i !== idx));
  };

  const addFilter = () => {
    setFilters([...filters, { field: null, operator: 'eq', value: '' }]);
  };

  const handleGenerate = () => {
    if (xFields.length === 0 || yFields.length === 0) {
      message.warning('请至少拖入一个 X 轴和 Y 轴字段');
      return;
    }
    const config = {
      chart_type: chartType,
      x_fields: xFields.map(f => f.name),
      y_fields: yFields.map(f => f.name),
      group_by: groupBy,
      filters: filters.filter(f => f.field),
      sort: sort.field ? sort : null,
      title: chartTitle || `${chartType}图_${Date.now()}`
    };
    onGenerateChart(config);
  };

  const resetAll = () => {
    setXFields([]);
    setYFields([]);
    setGroupBy([]);
    setFilters([]);
    setSort({ field: null, order: 'asc' });
    setChartTitle('');
  };

  const numericFields = fields.filter(f =>
    ['number', 'integer', 'float'].includes(f.type?.toLowerCase())
  );

  return (
    <Card
      className="chart-builder-card"
      title={
        <Title level={4} style={{ margin: 0 }}>
          <ThunderboltOutlined /> 图表构建器
        </Title>
      }
      extra={
        <Space>
          <Button onClick={resetAll}>重置</Button>
          <Button type="primary" icon={<ThunderboltOutlined />} loading={loading} onClick={handleGenerate}>
            生成图表
          </Button>
        </Space>
      }
    >
      <div style={{ marginBottom: 20 }}>
        <Space>
          <Text strong>图表类型：</Text>
          <Radio.Group value={chartType} onChange={e => setChartType(e.target.value)}>
            <Radio.Button value="bar">
              <BarChartOutlined /> 柱状图
            </Radio.Button>
            <Radio.Button value="line">
              <LineChartOutlined /> 折线图
            </Radio.Button>
            <Radio.Button value="scatter">
              <DotChartOutlined /> 散点图
            </Radio.Button>
          </Radio.Group>
          <Input
            placeholder="图表标题（可选）"
            style={{ width: 220 }}
            value={chartTitle}
            onChange={e => setChartTitle(e.target.value)}
          />
        </Space>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 20, marginBottom: 20 }}>
        <DropZone
          axis="X"
          fields={xFields}
          onDrop={handleDrop}
          onRemove={handleRemove}
          icon={<MenuUnfoldOutlined style={{ color: '#1890ff' }} />}
          placeholder="将字段拖拽到此处作为 X 轴（分类字段）"
        />
        <DropZone
          axis="Y"
          fields={yFields}
          onDrop={handleDrop}
          onRemove={handleRemove}
          icon={<ColumnHeightOutlined style={{ color: '#52c41a' }} />}
          placeholder="将字段拖拽到此处作为 Y 轴（数值字段）"
          acceptTypes={['number', 'integer', 'float']}
        />
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 20 }}>
        <Card size="small" title={<span><PartitionOutlined /> 分组（Group By）</span>}>
          <Select
            mode="multiple"
            style={{ width: '100%' }}
            placeholder="选择分组字段"
            value={groupBy}
            onChange={setGroupBy}
            options={fields.map(f => ({ label: f.name, value: f.name }))}
          />
        </Card>

        <Card size="small" title={
          <span>
            <FilterOutlined /> 筛选条件
            <Button
              type="link"
              size="small"
              style={{ float: 'right', padding: 0 }}
              onClick={addFilter}
            >
              + 添加
            </Button>
          </span>
        }>
          {filters.length === 0 ? (
            <Text type="secondary" style={{ fontSize: 12 }}>暂无筛选条件</Text>
          ) : (
            <div style={{ maxHeight: 120, overflowY: 'auto' }}>
              {filters.map((f, idx) => (
                <FilterCondition
                  key={idx}
                  index={idx}
                  condition={f}
                  fields={fields}
                  onChange={handleFilterChange}
                  onRemove={handleFilterRemove}
                />
              ))}
            </div>
          )}
        </Card>

        <Card size="small" title={<span><SortAscendingOutlined /> 排序</span>}>
          <SortConfig
            sort={sort}
            fields={fields}
            onChange={setSort}
          />
        </Card>
      </div>
    </Card>
  );
}
