import React from 'react';
import { useDrag } from 'react-dnd';
import { Tag, List, Typography } from 'antd';
import { ColumnHeightOutlined } from '@ant-design/icons';

const { Text } = Typography;

const FieldItem = ({ field }) => {
  const [{ isDragging }, drag] = useDrag(() => ({
    type: 'FIELD',
    item: { field },
    collect: (monitor) => ({
      isDragging: monitor.isDragging()
    })
  }), [field]);

  const typeColorMap = {
    'string': 'blue',
    'number': 'green',
    'integer': 'cyan',
    'float': 'geekblue',
    'date': 'orange',
    'boolean': 'purple',
    'object': 'magenta'
  };

  return (
    <div
      ref={drag}
      className={`field-item ${isDragging ? 'dragging' : ''}`}
      style={{
        opacity: isDragging ? 0.4 : 1,
        cursor: 'grab',
        padding: '8px 12px',
        marginBottom: 6,
        background: isDragging ? '#e6f7ff' : '#fafafa',
        border: '1px solid #e8e8e8',
        borderRadius: 6,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        transition: 'all 0.2s'
      }}
      title={`拖拽使用字段: ${field.name}`}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
        <ColumnHeightOutlined style={{ color: '#1890ff' }} />
        <Text ellipsis style={{ maxWidth: 120 }}>{field.name}</Text>
      </div>
      <Tag
        color={typeColorMap[field.type?.toLowerCase()] || 'default'}
        style={{ margin: 0, fontSize: 11 }}
      >
        {field.type || 'str'}
      </Tag>
    </div>
  );
};

export default function FieldPanel({ fields }) {
  if (!fields || fields.length === 0) {
    return null;
  }

  const numericFields = fields.filter(f =>
    ['number', 'integer', 'float'].includes(f.type?.toLowerCase())
  );
  const categoricalFields = fields.filter(f =>
    !['number', 'integer', 'float'].includes(f.type?.toLowerCase())
  );

  return (
    <div className="field-panel">
      <div style={{ marginBottom: 12 }}>
        <Text type="secondary" style={{ fontSize: 12 }}>
          数值字段 ({numericFields.length})
        </Text>
        <div style={{ marginTop: 8 }}>
          {numericFields.map(field => (
            <FieldItem key={`num_${field.name}`} field={field} />
          ))}
        </div>
      </div>

      <div>
        <Text type="secondary" style={{ fontSize: 12 }}>
          分类字段 ({categoricalFields.length})
        </Text>
        <div style={{ marginTop: 8 }}>
          {categoricalFields.map(field => (
            <FieldItem key={`cat_${field.name}`} field={field} />
          ))}
        </div>
      </div>
    </div>
  );
}
