import React, { useState, useEffect, useCallback } from 'react';
import { Layout, Typography, Tabs, message, Space, Button } from 'antd';
import {
  UploadOutlined, DatabaseOutlined, LineChartOutlined,
  ShareAltOutlined, ReloadOutlined, FireOutlined,
  FileTextOutlined,
} from '@ant-design/icons';
import {
  uploadFile, getLineageGraph, updateCellAndAnalyze, generateChart, getDataset,
} from './services/api.js';
import FileUpload from './components/FileUpload.jsx';
import DataPreview from './components/DataPreview.jsx';
import FieldPanel from './components/FieldPanel.jsx';
import ChartBuilder from './components/ChartBuilder.jsx';
import ChartList from './components/ChartList.jsx';
import LineageGraph from './components/LineageGraph.jsx';
import StoryList from './components/StoryList.jsx';
import StoryCanvas from './components/StoryCanvas.jsx';

const { Header, Sider, Content } = Layout;
const { Title } = Typography;

export default function App() {
  const [dataset, setDataset] = useState(null);
  const [fields, setFields] = useState([]);
  const [dataRows, setDataRows] = useState([]);
  const [charts, setCharts] = useState([]);
  const [lineageData, setLineageData] = useState({ nodes: [], links: [] });
  const [impactResults, setImpactResults] = useState({});
  const [loading, setLoading] = useState(false);
  const [lastModified, setLastModified] = useState(null);
  const [activeTab, setActiveTab] = useState('data');
  const [activeStory, setActiveStory] = useState(null);  // 正在编辑的故事线
  const [storyRefreshKey, setStoryRefreshKey] = useState(0);

  const refreshLineage = useCallback(async () => {
    try {
      const data = await getLineageGraph();
      setLineageData(data);
    } catch (err) {
      console.error('获取血缘图失败:', err);
    }
  }, []);

  useEffect(() => {
    refreshLineage();
  }, [charts, dataset, refreshLineage]);

  const handleFileUpload = async (file) => {
    setLoading(true);
    try {
      const result = await uploadFile(file);
      setDataset(result.dataset);
      setFields(result.fields);
      setDataRows(result.data);
      setCharts([]);
      setImpactResults({});
      setLastModified(null);
      message.success(`文件上传成功！共 ${result.data.length} 行数据，${result.fields.length} 个字段`);
      await refreshLineage();
    } catch (err) {
      message.error('文件上传失败: ' + (err.response?.data?.message || err.message));
    } finally {
      setLoading(false);
    }
  };

  const handleCellEdit = async (rowIndex, colName, oldValue, newValue) => {
    if (oldValue === newValue || !dataset) return;

    const parsedNew = (fields.find(f => f.name === colName)?.type === 'integer' || fields.find(f => f.name === colName)?.type === 'float')
      && newValue !== '' && !isNaN(Number(newValue))
      ? Number(newValue)
      : newValue;

    const newRows = [...dataRows];
    newRows[rowIndex] = { ...newRows[rowIndex], [colName]: parsedNew };
    setDataRows(newRows);
    setLastModified({ row: rowIndex, col: colName, oldValue, newValue: parsedNew });

    setLoading(true);
    try {
      const result = await updateCellAndAnalyze(dataset.id, rowIndex, colName, parsedNew);
      setImpactResults(result.impact_scores || {});

      if (result.total_affected > 0) {
        message.info(`影响分析完成：${result.total_affected} 个图表受影响`);
      } else {
        message.info('数据已更新，没有图表受影响');
      }

      if (result.updated?.old_value !== undefined && charts.length > 0) {
        try {
          const refreshed = await getDataset(dataset.id, 1000);
          if (refreshed) {
            const updatedCharts = await Promise.all(
              charts.map(async (chart) => {
                try {
                  const cfg = chart.config || {};
                  const recreated = await generateChart({
                    dataset_id: dataset.id,
                    config: {
                      chart_type: chart.chart_type || cfg.chart_type,
                      x_fields: chart.x_fields || cfg.x_fields,
                      y_fields: chart.y_fields || cfg.y_fields,
                      group_by: chart.group_by || cfg.group_by,
                      filters: chart.filters || cfg.filters,
                      sort: chart.sort || cfg.sort,
                      title: chart.title || cfg.title
                    }
                  });
                  if (recreated) {
                    return { ...chart, chartData: recreated.chartData };
                  }
                } catch (e) {
                  console.warn('刷新图表失败:', chart.id, e);
                }
                return chart;
              })
            );
            setCharts(updatedCharts);
          }
        } catch (e) {
          console.warn('刷新图表数据失败:', e);
        }
      }
      await refreshLineage();
    } catch (err) {
      console.error('更新单元格失败:', err);
      message.error('更新失败: ' + (err.response?.data?.message || err.message));
    } finally {
      setLoading(false);
    }
  };

  const handleGenerateChart = async (config) => {
    if (!dataset) {
      message.warning('请先上传数据文件');
      return;
    }
    setLoading(true);
    try {
      const result = await generateChart({
        dataset_id: dataset.id,
        config: config
      });
      const newChart = {
        ...result,
        id: result.chart_id || `chart_${Date.now()}`,
        config: result.config || config,
        chartData: result.chartData,
        chart_type: config.chart_type,
        x_fields: config.x_fields,
        y_fields: config.y_fields,
        group_by: config.group_by,
        filters: config.filters,
        sort: config.sort,
        title: config.title
      };
      setCharts([...charts, newChart]);
      setImpactResults({});
      message.success('图表生成成功！');
      await refreshLineage();
    } catch (err) {
      message.error('图表生成失败: ' + (err.response?.data?.message || err.message));
    } finally {
      setLoading(false);
    }
  };

  const handleDeleteChart = (chartId) => {
    setCharts(charts.filter(c => c.id !== chartId));
    const newImpact = { ...impactResults };
    delete newImpact[chartId];
    setImpactResults(newImpact);
    message.info('图表已删除');
  };

  const handleClearImpact = () => {
    setImpactResults({});
    setLastModified(null);
    message.info('已清除影响高亮');
  };

  const handleOpenStory = (story) => {
    setActiveStory(story);
  };

  const handleBackFromStory = () => {
    setActiveStory(null);
    setStoryRefreshKey(k => k + 1);
  };

  if (activeStory) {
    return (
      <div className="app-story-mode">
        <StoryCanvas
          story={activeStory}
          charts={charts}
          dataset={dataset}
          onBack={handleBackFromStory}
          onSave={handleBackFromStory}
        />
      </div>
    );
  }

  return (
    <Layout className="app-layout">
      <Header className="app-header">
        <Space size="large">
          <DatabaseOutlined style={{ fontSize: '24px', color: '#fff' }} />
          <Title level={3} style={{ color: '#fff', margin: 0 }}>数据血缘可视化平台</Title>
        </Space>
        <Space>
          {lastModified && (
            <span style={{ color: '#ffa940', fontSize: 13 }}>
              <FireOutlined /> 最近修改: [{lastModified.row}, {lastModified.col}] {String(lastModified.oldValue)} → {String(lastModified.newValue)}
            </span>
          )}
          <Button
            icon={<ReloadOutlined />}
            onClick={handleClearImpact}
            disabled={Object.keys(impactResults).length === 0}
          >
            清除影响高亮
          </Button>
        </Space>
      </Header>
      <Layout>
        <Sider width={280} className="app-sider" theme="light">
          <div className="sider-content">
            <Title level={5} style={{ marginBottom: 16 }}>
              <UploadOutlined /> 文件上传
            </Title>
            <FileUpload onUpload={handleFileUpload} loading={loading} />

            {dataset && (
              <div style={{ marginTop: 16, padding: '8px 12px', background: '#e6f7ff', borderRadius: 6, border: '1px solid #91d5ff' }}>
                <div style={{ fontSize: 12, color: '#1890ff', fontWeight: 600 }}>当前数据集</div>
                <div style={{ fontSize: 12, marginTop: 4, wordBreak: 'break-all' }}>{dataset.filename}</div>
                <div style={{ fontSize: 11, color: '#666', marginTop: 2 }}>
                  {dataset.row_count} 行 × {dataset.column_count} 列
                </div>
              </div>
            )}

            {fields.length > 0 && (
              <div style={{ marginTop: 24 }}>
                <Title level={5} style={{ marginBottom: 16 }}>
                  <DatabaseOutlined /> 字段列表 ({fields.length})
                </Title>
                <FieldPanel fields={fields} />
              </div>
            )}
          </div>
        </Sider>
        <Content className="app-content">
          <Tabs
            activeKey={activeTab}
            onChange={setActiveTab}
            size="large"
            items={[
              {
                key: 'data',
                label: <span><DatabaseOutlined />数据管理</span>,
                children: (
                  <div className="tab-content">
                    <div className="data-section">
                      <DataPreview
                        fields={fields}
                        data={dataRows}
                        onCellEdit={handleCellEdit}
                        loading={loading}
                      />
                      {fields.length > 0 && (
                        <div style={{ marginTop: 24 }}>
                          <ChartBuilder
                            fields={fields}
                            onGenerateChart={handleGenerateChart}
                            loading={loading}
                          />
                        </div>
                      )}
                    </div>
                    {charts.length > 0 && (
                      <div className="charts-section">
                        <ChartList
                          charts={charts}
                          impactResults={impactResults}
                          onDelete={handleDeleteChart}
                        />
                      </div>
                    )}
                  </div>
                )
              },
              {
                key: 'lineage',
                label: <span><ShareAltOutlined />血缘图 / 影响分析</span>,
                children: (
                  <div className="tab-content lineage-tab">
                    <LineageGraph
                      data={lineageData}
                      impactResults={impactResults}
                    />
                  </div>
                )
              },
              {
                key: 'story',
                label: <span><FileTextOutlined />故事线</span>,
                children: (
                  <div className="tab-content story-tab">
                    <StoryList
                      dataset={dataset}
                      onOpenStory={handleOpenStory}
                      onRefresh={storyRefreshKey}
                    />
                  </div>
                )
              }
            ]}
          />
        </Content>
      </Layout>
    </Layout>
  );
}
