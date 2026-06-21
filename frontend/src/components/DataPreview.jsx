import React, { useState, useEffect } from 'react';
import { Table, Input, InputNumber, Tag, Typography, Empty, Card, Spin } from 'antd';

const { Title } = Typography;

const EditableCell = ({
  editing,
  dataIndex,
  title,
  inputType,
  record,
  index,
  children,
  onEdit,
  ...restProps
}) => {
  const [value, setValue] = useState(record?.[dataIndex]);

  useEffect(() => {
    setValue(record?.[dataIndex]);
  }, [record, dataIndex]);

  const inputNode = inputType === 'number' ? (
    <InputNumber
      style={{ width: '100%' }}
      value={value !== undefined && value !== null && value !== '' ? Number(value) : null}
      onChange={(e) => setValue(e)}
      onBlur={() => onEdit(record, dataIndex, value)}
      onPressEnter={() => onEdit(record, dataIndex, value)}
    />
  ) : (
    <Input
      value={value}
      onChange={(e) => setValue(e.target.value)}
      onBlur={() => onEdit(record, dataIndex, value)}
      onPressEnter={() => onEdit(record, dataIndex, value)}
    />
  );

  return (
    <td {...restProps}>
      {editing ? (
        <div className="editing-cell">{inputNode}</div>
      ) : (
        <div className="view-cell" title="双击编辑">
          {children}
        </div>
      )}
    </td>
  );
};

export default function DataPreview({ fields, data, onCellEdit, loading }) {
  const [editingKey, setEditingKey] = useState('');
  const [editingCol, setEditingCol] = useState('');

  const isEditing = (record, col) => {
    return editingKey === record._key && editingCol === col;
  };

  const edit = (record, col) => {
    setEditingKey(record._key);
    setEditingCol(col);
  };

  const handleEdit = (record, dataIndex, newValue) => {
    const rowIndex = record._index;
    const oldValue = record[dataIndex];
    const newVal = newValue === undefined ? '' : String(newValue);
    setEditingKey('');
    setEditingCol('');
    onCellEdit(rowIndex, dataIndex, oldValue, newVal);
  };

  const dataWithKey = data.map((row, index) => ({
    ...row,
    _key: `row_${index}`,
    _index: index
  }));

  const getDataTypeTag = (type) => {
    const colorMap = {
      'string': 'blue',
      'number': 'green',
      'integer': 'cyan',
      'float': 'geekblue',
      'date': 'orange',
      'boolean': 'purple',
      'object': 'magenta'
    };
    return <Tag color={colorMap[type] || 'default'}>{type || 'string'}</Tag>;
  };

  const columns = fields.map(field => {
    const inputType = ['number', 'integer', 'float'].includes(field.type?.toLowerCase()) ? 'number' : 'text';
    return {
      title: (
        <div>
          <div>{field.name}</div>
          <div style={{ fontSize: 11, fontWeight: 'normal' }}>{getDataTypeTag(field.type)}</div>
        </div>
      ),
      dataIndex: field.name,
      key: field.name,
      width: 160,
      ellipsis: true,
      onCell: (record) => ({
        record,
        inputType,
        editing: isEditing(record, field.name),
        dataIndex: field.name,
        title: field.name,
        index: record._index,
        onEdit: handleEdit,
        onDoubleClick: () => edit(record, field.name)
      })
    };
  });

  if (columns.length === 0) {
    return (
      <Card className="preview-card">
        <Title level={4} style={{ marginBottom: 16 }}>数据预览</Title>
        <Empty description="请上传 CSV 或 Excel 文件以查看数据" />
      </Card>
    );
  }

  const components = {
    body: { cell: EditableCell }
  };

  return (
    <Card
      className="preview-card"
      title={
        <Title level={4} style={{ margin: 0 }}>
          数据预览
          <span style={{ fontSize: 13, fontWeight: 'normal', color: '#888', marginLeft: 12 }}>
            共 {data.length} 行，{fields.length} 列（双击单元格可编辑）
          </span>
        </Title>
      }
    >
      <Table
        components={components}
        rowClassName={() => 'editable-row'}
        bordered
        loading={loading}
        dataSource={dataWithKey}
        columns={columns}
        rowKey="_key"
        pagination={{
          pageSize: 10,
          showSizeChanger: true,
          pageSizeOptions: ['10', '20', '50', '100'],
          showTotal: (total) => `共 ${total} 条数据`
        }}
        scroll={{ x: fields.length * 160, y: 400 }}
        size="small"
      />
    </Card>
  );
}
