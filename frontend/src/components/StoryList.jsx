import React, { useState, useEffect } from 'react';
import { List, Card, Button, Space, Typography, Tag, Modal, Form, Input, message, Empty } from 'antd';
import {
  PlusOutlined,
  EditOutlined,
  DeleteOutlined,
  PlayCircleOutlined,
  FileTextOutlined,
  CalendarOutlined,
} from '@ant-design/icons';
import { listStories, createStory, deleteStory } from '../services/api.js';

const { Title, Text } = Typography;
const { TextArea } = Input;

export default function StoryList({ dataset, onOpenStory, onRefresh }) {
  const [stories, setStories] = useState([]);
  const [loading, setLoading] = useState(false);
  const [createModal, setCreateModal] = useState(false);
  const [form] = Form.useForm();

  const fetchStories = async () => {
    setLoading(true);
    try {
      const data = await listStories(dataset?.id || '');
      setStories(data);
    } catch (e) {
      console.error('获取故事线列表失败:', e);
      message.error('获取故事线列表失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (dataset) {
      fetchStories();
    }
  }, [dataset?.id, onRefresh]);

  const handleCreate = async (values) => {
    try {
      const story = await createStory({
        title: values.title,
        dataset_id: dataset?.id || '',
        description: values.description,
      });
      message.success('故事线创建成功');
      setCreateModal(false);
      form.resetFields();
      fetchStories();
      if (onOpenStory) onOpenStory(story);
    } catch (e) {
      message.error('创建失败: ' + (e.message || ''));
    }
  };

  const handleDelete = async (id, e) => {
    e.stopPropagation();
    Modal.confirm({
      title: '确认删除',
      content: '删除后无法恢复，确定要删除这个故事线吗？',
      okText: '删除',
      okType: 'danger',
      onOk: async () => {
        try {
          await deleteStory(id);
          message.success('删除成功');
          fetchStories();
        } catch (err) {
          message.error('删除失败');
        }
      },
    });
  };

  const formatTime = (ts) => {
    if (!ts) return '';
    const d = new Date(ts * 1000);
    return d.toLocaleDateString() + ' ' + d.toTimeString().slice(0, 5);
  };

  return (
    <div className="story-list-container">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 24 }}>
        <Title level={4} style={{ margin: 0 }}>
          <FileTextOutlined /> 故事线列表
        </Title>
        <Button
          type="primary"
          icon={<PlusOutlined />}
          onClick={() => setCreateModal(true)}
          disabled={!dataset}
        >
          新建故事线
        </Button>
      </div>

      {!dataset ? (
        <Empty
          description="请先上传数据文件"
          style={{ marginTop: 80 }}
        />
      ) : stories.length === 0 ? (
        <Empty
          description="还没有故事线，点击右上角创建第一个"
          style={{ marginTop: 80 }}
        />
      ) : (
        <List
          grid={{ gutter: 16, xs: 1, sm: 2, md: 3, lg: 3, xl: 4 }}
          dataSource={stories}
          loading={loading}
          renderItem={(item) => (
            <List.Item>
              <Card
                hoverable
                onClick={() => onOpenStory && onOpenStory(item)}
                style={{ borderRadius: 8, height: '100%' }}
                bodyStyle={{ padding: 16 }}
                actions={[
                  <span key="edit" onClick={(e) => { e.stopPropagation(); onOpenStory && onOpenStory(item); }}>
                    <EditOutlined /> 编辑
                  </span>,
                  <span key="play" onClick={(e) => { e.stopPropagation(); onOpenStory && onOpenStory(item); }}>
                    <PlayCircleOutlined /> 演示
                  </span>,
                  <span key="delete" onClick={(e) => handleDelete(item.id, e)} style={{ color: '#ff4d4f' }}>
                    <DeleteOutlined /> 删除
                  </span>,
                ]}
              >
                <Card.Meta
                  title={
                    <Space>
                      <span style={{ fontWeight: 600 }}>{item.title || '未命名'}</span>
                      <Tag color="blue" style={{ marginLeft: 8 }}>{item.node_count || 0} 节点</Tag>
                    </Space>
                  }
                  description={
                    <div style={{ fontSize: 12, color: '#888', marginTop: 8 }}>
                      {item.description || '暂无描述'}
                      <div style={{ marginTop: 8 }}>
                        <CalendarOutlined style={{ marginRight: 4 }} />
                        {formatTime(item.updated_at)}
                      </div>
                    </div>
                  }
                />
              </Card>
            </List.Item>
          )}
        />
      )}

      <Modal
        title="新建故事线"
        open={createModal}
        onCancel={() => setCreateModal(false)}
        footer={null}
      >
        <Form form={form} layout="vertical" onFinish={handleCreate}>
          <Form.Item
            name="title"
            label="故事线名称"
            rules={[{ required: true, message: '请输入名称' }]}
          >
            <Input placeholder="例如：2024年Q1销售分析" maxLength={50} />
          </Form.Item>
          <Form.Item name="description" label="描述">
            <TextArea rows={3} placeholder="简要描述这个故事线的内容..." maxLength={200} />
          </Form.Item>
          <Form.Item>
            <Space style={{ width: '100%', justifyContent: 'flex-end' }}>
              <Button onClick={() => setCreateModal(false)}>取消</Button>
              <Button type="primary" htmlType="submit">创建</Button>
            </Space>
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
