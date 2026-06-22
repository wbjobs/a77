import axios from 'axios';

const API_BASE = process.env.REACT_APP_API_BASE || 'http://localhost:5000';

const api = axios.create({
  baseURL: API_BASE,
  timeout: 120000,
  headers: {
    'Content-Type': 'application/json'
  }
});

api.interceptors.request.use(config => {
  console.log(`[API] ${config.method?.toUpperCase()} ${config.url}`);
  return config;
});

api.interceptors.response.use(
  response => response,
  error => {
    console.error('[API Error]', error.response?.status, error.response?.data || error.message);
    return Promise.reject(error);
  }
);

const transformColumnToField = (col) => ({
  name: col.name,
  type: col.semantic_type || mapDtypeToType(col.dtype),
  dtype: col.dtype,
  nullable: col.nullable,
  unique_count: col.unique_count,
  sample_values: col.sample_values,
  min: col.min,
  max: col.max,
  mean: col.mean
});

const mapDtypeToType = (dtype) => {
  if (!dtype) return 'string';
  const d = String(dtype).toLowerCase();
  if (d.includes('int')) return 'integer';
  if (d.includes('float') || d.includes('double') || d.includes('decimal')) return 'float';
  if (d.includes('bool')) return 'boolean';
  if (d.includes('date') || d.includes('time')) return 'date';
  return 'string';
};

const transformChartDataToECharts = (chartData, config) => {
  if (!chartData || !chartData.data || !Array.isArray(chartData.data)) {
    return null;
  }
  const records = chartData.data;
  if (records.length === 0) return null;

  const xField = config?.x_field || (config?.x_fields && config.x_fields[0]);
  const yFields = config?.y_fields || [];
  const groupBy = config?.group_by || [];

  if (groupBy && groupBy.length > 0 && yFields.length > 0) {
    const groupField = groupBy[0];
    const groups = [...new Set(records.map(r => r[groupField]))].filter(Boolean);
    const xCategories = xField ? [...new Set(records.map(r => r[xField]))].filter(Boolean) : groups;
    const series = [];
    const aggSuffix = config?.aggregations ? Object.values(config.aggregations)[0] : 'sum';

    if (xField) {
      (yFields.length > 0 ? yFields : [Object.keys(records[0]).find(k => k !== xField && k !== groupField)]).forEach(yf => {
        groups.forEach(grp => {
          const seriesName = `${grp} - ${yf}${aggSuffix ? '_' + aggSuffix : ''}`;
          const sData = xCategories.map(xCat => {
            const row = records.find(r => r[xField] === xCat && r[groupField] === grp);
            if (!row) return null;
            const valKey = `${yf}_${aggSuffix}`;
            return row[valKey] != null ? row[valKey] : (row[yf] != null ? row[yf] : null);
          });
          if (sData.some(v => v != null)) {
            series.push({ name: seriesName, data: sData });
          }
        });
      });
    }

    return {
      labels: xCategories,
      series: series.length > 0 ? series : yFields.map(yf => ({
        name: yf,
        data: xCategories.map(xCat => {
          const row = records.find(r => r[xField] === xCat);
          return row ? (row[`${yf}_sum`] != null ? row[`${yf}_sum`] : row[yf]) : null;
        })
      }))
    };
  }

  if (xField && yFields.length > 0) {
    const labels = records.map(r => r[xField]);
    const aggSuffix = config?.aggregations ? Object.values(config.aggregations)[0] : null;
    const series = yFields.map(yf => {
      const valKey = aggSuffix ? `${yf}_${aggSuffix}` : yf;
      return {
        name: yf,
        data: records.map(r => (r[valKey] != null ? r[valKey] : r[yf]))
      };
    });
    return { labels, series };
  }

  const keys = Object.keys(records[0]);
  const labels = records.map((_, i) => i + 1);
  const series = keys.filter(k => typeof records[0][k] === 'number').map(k => ({
    name: k,
    data: records.map(r => r[k])
  }));
  return { labels, series };
};

const transformDagToLineage = (dagData) => {
  if (!dagData || !dagData.nodes) return { nodes: [], links: [] };

  const typeMap = {
    'raw_data': 'dataset',
    'filter': 'filter',
    'group_agg': 'aggregate',
    'sort': 'sort',
    'chart': 'chart'
  };

  const nodes = dagData.nodes.map(n => {
    const meta = n.metadata || {};
    let label = '';
    let details = n.operation || '';
    const ntype = typeMap[n.type] || n.type;

    switch (n.type) {
      case 'raw_data':
        label = meta.filename ? `${meta.filename}` : '原始数据';
        details = `${meta.row_count || 0} 行 × ${meta.column_count || 0} 列`;
        break;
      case 'filter':
        label = `筛选 (${(meta.filters || []).length} 条件)`;
        if (meta.row_count_before != null) {
          details = `${meta.row_count_before} → ${meta.row_count_after} 行`;
        }
        break;
      case 'group_agg':
        label = `分组聚合`;
        details = `分组: ${(meta.group_by || []).join(', ')} | 聚合: ${Object.keys(meta.aggregations || {}).join(', ')}`;
        break;
      case 'sort':
        label = `排序`;
        const sortList = meta.sort || [];
        details = sortList.map(s => `${s.column} ${s.order}`).join(', ');
        break;
      case 'chart':
        label = meta.title || `${meta.chart_type || 'chart'}图`;
        const xf = meta.x_field || (meta.x_fields && meta.x_fields[0]) || '';
        const yf = (meta.y_fields || []).join(', ');
        details = `类型: ${meta.chart_type || ''} | X: ${xf} | Y: ${yf}`;
        break;
      default:
        label = n.id;
    }

    return {
      id: n.id,
      type: ntype,
      label: label,
      details: details,
      metadata: meta,
      raw_type: n.type
    };
  });

  const links = (dagData.edges || []).map(e => ({
    source: e.source,
    target: e.target
  }));

  return { nodes, links };
};

export const uploadFile = async (file) => {
  const formData = new FormData();
  formData.append('file', file);
  const response = await api.post('/api/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' }
  });
  const data = response.data;
  if (!data.success) {
    throw new Error(data.message || '上传失败');
  }
  return {
    dataset: {
      id: data.dataset_id,
      filename: data.filename,
      row_count: data.row_count,
      column_count: data.column_count,
      data_hash: data.data_hash
    },
    fields: (data.columns || []).map(transformColumnToField),
    data: data.preview || []
  };
};

export const getLineageGraph = async () => {
  try {
    const response = await api.get('/api/dag');
    const dag = response.data;
    return transformDagToLineage(dag);
  } catch (err) {
    console.warn('获取DAG失败，使用空数据:', err.message);
    return { nodes: [], links: [] };
  }
};

export const updateCellAndAnalyze = async (datasetId, rowIndex, columnName, newValue) => {
  try {
    const response = await api.post(`/api/dataset/${datasetId}/update`, {
      row_index: rowIndex,
      column_name: columnName,
      new_value: newValue
    });
    const data = response.data;
    if (!data.success) {
      throw new Error(data.message || '更新失败');
    }
    const impactScores = {};
    (data.impact_analysis?.affected_charts || []).forEach(c => {
      impactScores[c.chart_id] = c.score;
    });
    return {
      updated: data.updated,
      impact_scores: impactScores,
      total_affected: data.impact_analysis?.total_affected || 0,
      affected_charts: data.impact_analysis?.affected_charts || []
    };
  } catch (err) {
    console.error('更新单元格失败:', err);
    throw err;
  }
};

export const analyzeImpact = async (datasetId, rowIndex, columnName, oldVal, newVal) => {
  try {
    const params = new URLSearchParams();
    params.append('row', String(rowIndex));
    params.append('col', columnName);
    if (oldVal !== undefined && oldVal !== null) params.append('old_val', String(oldVal));
    if (newVal !== undefined && newVal !== null) params.append('new_val', String(newVal));

    const response = await api.get(`/api/impact/${datasetId}?${params.toString()}`);
    const data = response.data;
    const impactScores = {};
    (data.affected_charts || []).forEach(c => {
      impactScores[c.chart_id] = c.score;
    });
    return { impact_scores: impactScores, ...data };
  } catch (err) {
    console.error('影响分析失败:', err);
    return { impact_scores: {}, affected_charts: [] };
  }
};

export const generateChart = async (params) => {
  const datasetId = params.dataset_id;
  const cfg = params.config || params;

  const xField = cfg.x_field || (cfg.x_fields && cfg.x_fields[0]);
  const yFields = cfg.y_fields || [];

  const aggregations = {};
  if (cfg.group_by && cfg.group_by.length > 0) {
    yFields.forEach(yf => {
      aggregations[yf] = cfg.default_aggregation || 'sum';
    });
  }

  let sortList = [];
  if (cfg.sort) {
    if (Array.isArray(cfg.sort)) {
      sortList = cfg.sort;
    } else if (cfg.sort.field) {
      const aggSuffix = Object.keys(aggregations).length > 0 ? `_${Object.values(aggregations)[0]}` : '';
      sortList = [{
        column: `${cfg.sort.field}${aggSuffix}`,
        order: cfg.sort.order || 'asc'
      }];
    }
  }

  const requestBody = {
    dataset_id: datasetId,
    chart_type: cfg.chart_type || 'bar',
    x_field: xField,
    y_fields: yFields,
    filters: (cfg.filters || []).map(f => ({
      column: f.field,
      operator: f.operator,
      value: parseFilterValue(f.value, f.operator)
    })).filter(f => f.column),
    group_by: cfg.group_by || [],
    aggregations: aggregations,
    sort: sortList,
    title: cfg.title || '未命名图表'
  };

  const response = await api.post('/api/chart/create', requestBody);
  const data = response.data;
  if (!data.success) {
    throw new Error(data.message || '图表创建失败');
  }

  const chartConfig = data.chart_data?.config || requestBody;
  const echartsData = transformChartDataToECharts(data.chart_data, chartConfig);

  return {
    chart_id: data.chart_id,
    lineage: data.lineage,
    chart_data_raw: data.chart_data,
    chartData: echartsData,
    config: {
      ...requestBody,
      x_fields: xField ? [xField] : [],
      ...cfg
    },
    title: requestBody.title,
    chart_type: requestBody.chart_type,
    x_fields: xField ? [xField] : [],
    y_fields: yFields,
    group_by: cfg.group_by || [],
    filters: cfg.filters || [],
    sort: cfg.sort || null
  };
};

const parseFilterValue = (val, op) => {
  if (val === undefined || val === null || val === '') return val;
  if (op === 'in' || op === 'between') {
    if (typeof val === 'string') {
      return val.split(',').map(s => s.trim()).filter(s => s !== '');
    }
    return Array.isArray(val) ? val : [val];
  }
  if (typeof val === 'string') {
    const num = Number(val);
    if (!isNaN(num) && val.trim() !== '' && op !== 'contains' && op !== 'eq' && op !== 'neq') {
      return num;
    }
  }
  return val;
};

export const listCharts = async () => {
  try {
    const response = await api.get('/api/charts');
    return response.data.charts || [];
  } catch (err) {
    return [];
  }
};

export const getChart = async (chartId) => {
  try {
    const response = await api.get(`/api/chart/${chartId}`);
    return response.data;
  } catch (err) {
    return null;
  }
};

export const getDataset = async (datasetId, limit = 100) => {
  try {
    const response = await api.get(`/api/dataset/${datasetId}?limit=${limit}`);
    const d = response.data;
    if (!d.success) return null;
    return {
      info: d.info,
      fields: (d.info?.columns || []).map(transformColumnToField),
      data: d.preview || []
    };
  } catch (err) {
    return null;
  }
};

export default api;

// ============================================================
//  故事线 (Story) API
// ============================================================

export const listStories = async (datasetId = '') => {
  try {
    const params = datasetId ? `?dataset_id=${datasetId}` : '';
    const r = await api.get(`/api/stories${params}`);
    return r.data.stories || [];
  } catch (e) {
    console.error('获取故事线列表失败:', e);
    return [];
  }
};

export const createStory = async ({ title, dataset_id, description = '' }) => {
  const r = await api.post('/api/story', { title, dataset_id, description });
  if (!r.data.success) throw new Error(r.data.message || '创建失败');
  return r.data.story;
};

export const getStory = async (storyId) => {
  const r = await api.get(`/api/story/${storyId}`);
  if (!r.data.success) throw new Error(r.data.message || '获取失败');
  return r.data.story;
};

export const updateStory = async (storyId, data) => {
  const r = await api.put(`/api/story/${storyId}`, data);
  if (!r.data.success) throw new Error(r.data.message || '更新失败');
  return r.data.story;
};

export const deleteStory = async (storyId) => {
  const r = await api.delete(`/api/story/${storyId}`);
  return r.data.success;
};

// ---- 节点 API ----

export const addStoryNode = async (storyId, nodeData) => {
  const r = await api.post(`/api/story/${storyId}/nodes`, nodeData);
  if (!r.data.success) throw new Error(r.data.message || '添加节点失败');
  return r.data.node;
};

export const updateStoryNode = async (storyId, nodeId, data) => {
  const r = await api.put(`/api/story/${storyId}/node/${nodeId}`, data);
  if (!r.data.success) throw new Error(r.data.message || '更新节点失败');
  return r.data.node;
};

export const deleteStoryNode = async (storyId, nodeId) => {
  const r = await api.delete(`/api/story/${storyId}/node/${nodeId}`);
  return r.data.success;
};

export const batchUpdateStoryNodes = async (storyId, nodes) => {
  const r = await api.put(`/api/story/${storyId}/nodes/batch`, { nodes });
  return r.data;
};

// ---- 连线 API ----

export const addStoryEdge = async (storyId, edgeData) => {
  const r = await api.post(`/api/story/${storyId}/edges`, edgeData);
  if (!r.data.success) throw new Error(r.data.message || '添加连线失败');
  return r.data.edge;
};

export const updateStoryEdge = async (storyId, edgeId, data) => {
  const r = await api.put(`/api/story/${storyId}/edge/${edgeId}`, data);
  if (!r.data.success) throw new Error(r.data.message || '更新连线失败');
  return r.data.edge;
};

export const deleteStoryEdge = async (storyId, edgeId) => {
  const r = await api.delete(`/api/story/${storyId}/edge/${edgeId}`);
  return r.data.success;
};

// ---- 联动筛选 API ----

export const computeLinkedFilters = async (storyId, triggerNodeId) => {
  const r = await api.post(`/api/story/${storyId}/linked-filters`, {
    trigger_node_id: triggerNodeId,
  });
  if (!r.data.success) throw new Error(r.data.message || '计算联动筛选失败');
  return r.data;
};

// ---- 图表数据查询（带筛选）
export const getChartWithFilters = async (chartId, extraFilters = []) => {
  try {
    const chartData = await getChart(chartId);
    if (!extraFilters || extraFilters.length === 0) {
      return chartData;
    }
    const config = chartData.chart_data?.config || chartData.config;
    if (!config) return chartData;

    const baseFilters = config.filters || [];
    const mergedFilters = [...baseFilters, ...extraFilters];

    const newConfig = {
      ...config,
      filters: mergedFilters,
    };

    const recreated = await generateChart({
      dataset_id: config.dataset_id || '',
      config: newConfig,
    });
    return {
      ...chartData,
      chart_data_raw: recreated.chart_data_raw,
      chartData: recreated.chartData,
      applied_filters: extraFilters,
    };
  } catch (e) {
    console.warn('获取图表(带筛选)失败:', e);
    return null;
  }
};
