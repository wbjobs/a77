"""
API路由模块

定义所有RESTful API端点，包括：
- 文件上传与数据集管理
- 图表创建与查询
- DAG图查询
- 影响分析与血缘追踪
"""

from flask import Blueprint, request, jsonify, current_app
from typing import Dict, Any, Tuple, Optional

from .data_service import (
    DatasetManager,
    parse_file,
)
from .models import DAGManager
from .lineage_service import LineageService
from .story_service import StoryManager


# 创建Blueprint
api_bp = Blueprint('api', __name__, url_prefix='/api')

# ---- 全局服务引用（支持两种初始化方式）----
_services: Dict[str, Any] = {}


def register_services(
    dataset_manager: DatasetManager,
    dag_manager: DAGManager,
    lineage_service: LineageService,
    story_manager: Optional[StoryManager] = None,
) -> None:
    """
    【显式注册服务】初始化时直接注入服务实例
    与 current_app.config 方式并行，确保服务可用
    """
    _services['dataset_manager'] = dataset_manager
    _services['dag_manager'] = dag_manager
    _services['lineage_service'] = lineage_service
    if story_manager is not None:
        _services['story_manager'] = story_manager


def get_services():
    """
    获取全局服务实例
    优先使用显式注册的服务（register_services方式），
    回退到 Flask current_app.config 方式
    """
    if _services:
        return (
            _services['dataset_manager'],
            _services['dag_manager'],
            _services['lineage_service'],
        )
    return (
        current_app.config['DATASET_MANAGER'],
        current_app.config['DAG_MANAGER'],
        current_app.config['LINEAGE_SERVICE'],
    )


def get_story_manager() -> StoryManager:
    """获取故事线管理器（优先显式注册）"""
    if 'story_manager' in _services:
        return _services['story_manager']
    if hasattr(current_app, 'config') and 'STORY_MANAGER' in current_app.config:
        return current_app.config['STORY_MANAGER']
    # 兜底：懒加载
    mgr = StoryManager()
    _services['story_manager'] = mgr
    return mgr


@api_bp.route('/upload', methods=['POST'])
def upload_file():
    """
    上传CSV/Excel文件

    Request (multipart/form-data):
        file: 上传的文件 (.csv, .xlsx, .xls)

    Response (200 OK):
        {
            "success": true,
            "dataset_id": "uuid",
            "filename": "文件名",
            "row_count": 100,
            "column_count": 5,
            "columns": [
                {
                    "name": "列名",
                    "dtype": "int64",
                    "semantic_type": "number",
                    "nullable": false,
                    "unique_count": 10,
                    "sample_values": [...],
                    "min": 0,
                    "max": 100,
                    "mean": 50
                },
                ...
            ],
            "preview": [...],
            "message": "上传成功"
        }

    Response (400 Bad Request):
        {"success": false, "message": "错误信息"}
    """
    dataset_manager, _, _ = get_services()

    # 检查是否有文件
    if 'file' not in request.files:
        return jsonify({
            'success': False,
            'message': 'No file provided',
        }), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({
            'success': False,
            'message': 'Empty filename',
        }), 400

    # 解析文件
    success, df, error = parse_file(file)
    if not success:
        return jsonify({
            'success': False,
            'message': error or 'Failed to parse file',
        }), 400

    # 创建数据集
    dataset_id = dataset_manager.create_dataset(df, filename=file.filename)

    # 获取数据集信息和预览
    info = dataset_manager.get_dataset_info(dataset_id)
    preview = dataset_manager.get_preview(dataset_id, limit=100)

    return jsonify({
        'success': True,
        'dataset_id': dataset_id,
        'filename': info.get('filename', file.filename),
        'row_count': info.get('row_count', 0),
        'column_count': info.get('column_count', 0),
        'columns': info.get('columns', []),
        'preview': preview or [],
        'data_hash': info.get('data_hash', ''),
        'message': 'File uploaded successfully',
    }), 200


@api_bp.route('/dataset/<dataset_id>', methods=['GET'])
def get_dataset(dataset_id):
    """
    获取数据集元数据和预览数据

    Path Parameters:
        dataset_id: 数据集ID

    Query Parameters:
        limit: 预览行数，默认100

    Response (200 OK):
        {
            "success": true,
            "dataset_id": "uuid",
            "info": {
                "id": "uuid",
                "filename": "文件名",
                "row_count": 100,
                "column_count": 5,
                "columns": [...],
                "created_at": "2024-01-01T00:00:00",
                "data_hash": "hash"
            },
            "preview": [...]
        }

    Response (404 Not Found):
        {"success": false, "message": "Dataset not found"}
    """
    dataset_manager, _, _ = get_services()

    limit = request.args.get('limit', 100, type=int)
    limit = max(1, min(limit, 1000))

    info = dataset_manager.get_dataset_info(dataset_id)
    if not info:
        return jsonify({
            'success': False,
            'message': f'Dataset {dataset_id} not found',
        }), 404

    preview = dataset_manager.get_preview(dataset_id, limit=limit)

    return jsonify({
        'success': True,
        'dataset_id': dataset_id,
        'info': info,
        'preview': preview or [],
    }), 200


@api_bp.route('/dataset/<dataset_id>/update', methods=['POST'])
def update_dataset_cell(dataset_id):
    """
    修改原始数据的单元格，触发影响分析

    Path Parameters:
        dataset_id: 数据集ID

    Request Body (JSON):
        {
            "row_index": 0,
            "column_name": "销售额",
            "new_value": 10000
        }

    Response (200 OK):
        {
            "success": true,
            "dataset_id": "uuid",
            "updated": {
                "row_index": 0,
                "column_name": "销售额",
                "old_value": 5000,
                "new_value": 10000
            },
            "impact_analysis": {
                "modified_cell": {...},
                "affected_charts": [...],
                "total_affected": 2
            },
            "refreshed_charts": 2,
            "message": "Cell updated successfully"
        }

    Response (400 Bad Request):
        {"success": false, "message": "错误信息"}
    """
    dataset_manager, _, lineage_service = get_services()

    data = request.get_json()
    if not data:
        return jsonify({
            'success': False,
            'message': 'Request body is required',
        }), 400

    row_index = data.get('row_index')
    column_name = data.get('column_name')
    new_value = data.get('new_value')

    if row_index is None or column_name is None:
        return jsonify({
            'success': False,
            'message': 'row_index and column_name are required',
        }), 400

    if not isinstance(row_index, int):
        return jsonify({
            'success': False,
            'message': 'row_index must be an integer',
        }), 400

    # 获取旧值（更新前）
    df = dataset_manager.get_dataset(dataset_id)
    old_val = None
    if df is not None and 0 <= row_index < len(df) and column_name in df.columns:
        old_val = df.at[row_index, column_name]
        import pandas as pd
        import numpy as np
        if pd.isna(old_val):
            old_val = None
        elif isinstance(old_val, (np.integer,)):
            old_val = int(old_val)
        elif isinstance(old_val, (np.floating,)):
            old_val = float(old_val) if not (np.isnan(old_val) or np.isinf(old_val)) else None

    # 更新单元格
    success, error, _ = dataset_manager.update_cell(
        dataset_id, row_index, column_name, new_value
    )
    if not success:
        return jsonify({
            'success': False,
            'message': error or 'Failed to update cell',
        }), 400

    # 执行影响分析（元数据级评分）
    impact_analysis = lineage_service.analyze_impact(
        dataset_id, row_index, column_name, old_val, new_value
    )

    # 【v2】增量重算受影响子图（只重跑 changed_columns={column_name} 相关的节点）
    incremental_result = lineage_service.incremental_update(
        dataset_id, changed_columns={column_name},
    )
    refreshed_count = len(incremental_result.get('affected_charts', []))

    resp = {
        'success': True,
        'dataset_id': dataset_id,
        'updated': {
            'row_index': row_index,
            'column_name': column_name,
            'old_value': old_val,
            'new_value': new_value,
        },
        'impact_analysis': impact_analysis,
        'refreshed_charts': refreshed_count,
        # ---- v2 新增：增量计算性能 & 缓存统计 ----
        'incremental': {
            'success': incremental_result.get('success'),
            'perf': incremental_result.get('perf', {}),
            'cache_stats': incremental_result.get('cache_stats', {}),
            'updated_nodes': incremental_result.get('updated_nodes', []),
            'skipped_nodes': incremental_result.get('skipped_nodes', []),
            'cache_hit_nodes': incremental_result.get('cache_hit_nodes', []),
            'recalculated_nodes': incremental_result.get('recalculated_nodes', []),
        },
        'refreshed_chart_data': [
            {'chart_id': c['chart_id'], 'title': c.get('title', ''),
             'chart_type': c.get('chart_type', ''),
             'node_version': c.get('node_version', 0),
             'data': c.get('new_data', [])}
            for c in incremental_result.get('affected_charts', [])
        ],
        'message': 'Cell updated successfully (incremental recompute)',
    }
    return jsonify(resp), 200


@api_bp.route('/chart/create', methods=['POST'])
def create_chart():
    """
    创建图表，生成血缘链路

    Request Body (JSON):
        {
            "dataset_id": "uuid",
            "chart_type": "bar",
            "x_field": "月份",
            "y_fields": ["销售额", "利润"],
            "filters": [
                {"column": "地区", "operator": "in", "value": ["华东", "华南"]}
            ],
            "group_by": ["地区"],
            "aggregations": {
                "销售额": "sum",
                "利润": "sum"
            },
            "sort": [
                {"column": "销售额_sum", "order": "desc"}
            ],
            "title": "各地区销售统计"
        }

    Response (200 OK):
        {
            "success": true,
            "chart_id": "chart_xxx",
            "lineage": {
                "chart_id": "chart_xxx",
                "lineage_nodes": ["raw_xxx", "filter_xxx", "group_xxx", "chart_xxx"],
                "steps_info": {
                    "filter": "filter_xxx",
                    "group_agg": "group_xxx"
                },
                "lineage_path": [...]
            },
            "chart_data": {
                "config": {...},
                "data": [...]
            },
            "message": "Chart created successfully"
        }

    Response (400 Bad Request):
        {"success": false, "message": "错误信息"}
    """
    _, _, lineage_service = get_services()

    chart_config = request.get_json()
    if not chart_config:
        return jsonify({
            'success': False,
            'message': 'Request body is required',
        }), 400

    dataset_id = chart_config.get('dataset_id')
    if not dataset_id:
        return jsonify({
            'success': False,
            'message': 'dataset_id is required',
        }), 400

    # 创建图表流水线
    success, chart_id, lineage_info, error = lineage_service.create_chart_pipeline(chart_config)
    if not success:
        return jsonify({
            'success': False,
            'message': error or 'Failed to create chart',
        }), 400

    # 获取图表数据
    chart_data = lineage_service.get_chart_data(chart_id)

    return jsonify({
        'success': True,
        'chart_id': chart_id,
        'lineage': lineage_info,
        'chart_data': chart_data,
        'message': 'Chart created successfully',
    }), 200


@api_bp.route('/chart/<chart_id>', methods=['GET'])
def get_chart(chart_id):
    """
    获取图表数据和配置

    Path Parameters:
        chart_id: 图表ID

    Response (200 OK):
        {
            "success": true,
            "chart_id": "chart_xxx",
            "config": {...},
            "data": [...],
            "node": {...},
            "lineage_nodes": [...]
        }

    Response (404 Not Found):
        {"success": false, "message": "Chart not found"}
    """
    _, _, lineage_service = get_services()

    chart_data = lineage_service.get_chart_data(chart_id)
    if not chart_data:
        return jsonify({
            'success': False,
            'message': f'Chart {chart_id} not found',
        }), 404

    return jsonify({
        'success': True,
        **chart_data,
    }), 200


@api_bp.route('/dag', methods=['GET'])
def get_dag():
    """
    获取完整DAG（所有节点和边）

    Response (200 OK):
        {
            "success": true,
            "nodes": [
                {
                    "id": "raw_xxx",
                    "type": "raw_data",
                    "parent_ids": [],
                    "operation": "原始数据集",
                    "data_hash": "hash",
                    "metadata": {...}
                },
                ...
            ],
            "edges": [
                {"source": "raw_xxx", "target": "filter_xxx"},
                ...
            ],
            "stats": {
                "total_nodes": 10,
                "total_edges": 8,
                "by_type": {
                    "raw_data": 1,
                    "filter": 2,
                    "group_agg": 2,
                    "sort": 1,
                    "chart": 4
                }
            }
        }
    """
    _, dag_manager, _ = get_services()

    dag_dict = dag_manager.to_dict()
    nodes = dag_dict['nodes']
    edges = dag_dict['edges']

    # 统计各类型节点数量
    by_type = {}
    for node in nodes:
        node_type = node.get('type', 'unknown')
        by_type[node_type] = by_type.get(node_type, 0) + 1

    stats = {
        'total_nodes': len(nodes),
        'total_edges': len(edges),
        'by_type': by_type,
    }

    return jsonify({
        'success': True,
        'nodes': nodes,
        'edges': edges,
        'stats': stats,
    }), 200


@api_bp.route('/impact/<dataset_id>', methods=['GET'])
def get_impact(dataset_id):
    """
    获取某个数据修改的影响范围，返回受影响的chart_id列表和影响分数

    Path Parameters:
        dataset_id: 数据集ID

    Query Parameters:
        row: 行索引 (int)
        col: 列名 (str)
        old_val: 旧值 (可选)
        new_val: 新值 (可选)

    Response (200 OK):
        {
            "success": true,
            "modified_cell": {
                "dataset_id": "uuid",
                "row": 0,
                "col": "销售额",
                "old_val": 5000,
                "new_val": 10000
            },
            "affected_charts": [
                {
                    "chart_id": "chart_xxx",
                    "chart_type": "bar",
                    "title": "销售统计",
                    "score": 0.75,
                    "impact_factors": {
                        "axis_field": true,
                        "group_field": false,
                        "agg_field": true,
                        "filter_match": true,
                        "sort_field": false
                    },
                    "lineage_path": [...]
                }
            ],
            "total_affected": 1
        }

    Response (400 Bad Request):
        {"success": false, "message": "错误信息"}
    """
    dataset_manager, _, lineage_service = get_services()

    row = request.args.get('row')
    col = request.args.get('col')
    old_val = request.args.get('old_val')
    new_val = request.args.get('new_val')

    if row is None or col is None:
        return jsonify({
            'success': False,
            'message': 'row and col query parameters are required',
        }), 400

    try:
        row = int(row)
    except (ValueError, TypeError):
        return jsonify({
            'success': False,
            'message': 'row must be an integer',
        }), 400

    # 检查数据集是否存在
    df = dataset_manager.get_dataset(dataset_id)
    if df is None:
        return jsonify({
            'success': False,
            'message': f'Dataset {dataset_id} not found',
        }), 404

    # 如果未指定old_val，尝试从数据集中获取当前值
    if old_val is None and 0 <= row < len(df) and col in df.columns:
        import pandas as pd
        import numpy as np
        current_val = df.at[row, col]
        if pd.isna(current_val):
            old_val = None
        elif isinstance(current_val, (np.integer,)):
            old_val = int(current_val)
        elif isinstance(current_val, (np.floating,)):
            old_val = float(current_val) if not (np.isnan(current_val) or np.isinf(current_val)) else None
        else:
            old_val = current_val

    # 尝试类型转换new_val
    if new_val is not None and col in df.columns:
        import pandas as pd
        col_dtype = df[col].dtype
        try:
            if pd.api.types.is_numeric_dtype(col_dtype):
                new_val = float(new_val) if '.' in str(new_val) else int(new_val)
            elif pd.api.types.is_bool_dtype(col_dtype):
                if isinstance(new_val, str):
                    new_val = new_val.lower() in ('true', '1', 'yes')
        except (ValueError, TypeError):
            pass

    # 执行影响分析
    impact_result = lineage_service.analyze_impact(
        dataset_id, row, col, old_val, new_val
    )

    return jsonify({
        'success': True,
        **impact_result,
    }), 200


@api_bp.route('/lineage/<chart_id>', methods=['GET'])
def get_lineage(chart_id):
    """
    获取某个图表的血缘链路

    Path Parameters:
        chart_id: 图表ID

    Response (200 OK):
        {
            "success": true,
            "chart_id": "chart_xxx",
            "chart_type": "bar",
            "title": "销售统计",
            "lineage_nodes": [...],
            "lineage_edges": [...],
            "config": {...}
        }

    Response (404 Not Found):
        {"success": false, "message": "Chart not found"}
    """
    _, _, lineage_service = get_services()

    lineage_info = lineage_service.get_lineage_for_chart(chart_id)
    if not lineage_info:
        return jsonify({
            'success': False,
            'message': f'Chart {chart_id} not found',
        }), 404

    return jsonify({
        'success': True,
        **lineage_info,
    }), 200


@api_bp.route('/datasets', methods=['GET'])
def list_datasets():
    """
    列出所有数据集

    Response (200 OK):
        {
            "success": true,
            "datasets": [
                {
                    "id": "uuid",
                    "filename": "文件名",
                    "row_count": 100,
                    "column_count": 5,
                    ...
                },
                ...
            ]
        }
    """
    dataset_manager, _, _ = get_services()

    return jsonify({
        'success': True,
        'datasets': dataset_manager.list_datasets(),
    }), 200


@api_bp.route('/charts', methods=['GET'])
def list_charts():
    """
    列出所有图表

    Response (200 OK):
        {
            "success": true,
            "charts": [
                {
                    "chart_id": "chart_xxx",
                    "chart_type": "bar",
                    "title": "销售统计",
                    "dataset_id": "uuid",
                    "data_row_count": 10
                },
                ...
            ]
        }
    """
    _, dag_manager, lineage_service = get_services()

    chart_nodes = dag_manager.get_nodes_by_type('chart')
    charts = []
    for node in chart_nodes:
        chart_data = lineage_service.get_chart_data(node.id)
        if chart_data:
            charts.append({
                'chart_id': node.id,
                'chart_type': node.metadata.get('chart_type', ''),
                'title': node.metadata.get('title', ''),
                'dataset_id': node.metadata.get('dataset_id', ''),
                'data_row_count': len(chart_data.get('data', [])),
            })

    return jsonify({
        'success': True,
        'charts': charts,
    }), 200


# ============================================================
#  【v2 新增】性能监控 & 缓存管理接口
# ============================================================

@api_bp.route('/dag/perf', methods=['GET'])
def dag_performance():
    """
    获取DAG图的性能统计（各类节点计算耗时、重算次数、脏数据量等）
    
    Response (200 OK):
        {
            "success": true,
            "stats": {
                "total_nodes": 8,
                "total_edges": 7,
                "dirty_nodes": 0,
                "cumulative_calc_ms": 32.4,
                "cumulative_recalcs": 8,
                "avg_calc_ms_per_node": 4.05,
                "by_type": {
                    "raw_data": {"count":1, ...},
                    "filter": {...},
                    "group_agg": {...},
                    "sort": {...},
                    "chart": {...},
                }
            }
        }
    """
    _, _, lineage_service = get_services()
    return jsonify({
        'success': True,
        'stats': lineage_service.get_dag_performance(),
    }), 200


@api_bp.route('/cache/stats', methods=['GET'])
def cache_stats():
    """
    获取缓存服务统计信息（命中率、条目数、后端类型等）
    
    Response (200 OK):
        {
            "success": true,
            "stats": {
                "backend": "redis",  # 或 "memory" / "disabled"
                "hits": 12,
                "misses": 3,
                "hit_rate": 0.8,
                "skipped_via_lineage": 5,
                "recalculated": 3,
                "total_time_ms": 20.4,
                "memory_entries": 15
            }
        }
    """
    _, _, lineage_service = get_services()
    return jsonify({
        'success': True,
        'stats': lineage_service.get_cache_stats(),
    }), 200


@api_bp.route('/cache/clear', methods=['POST'])
def clear_cache():
    """
    清空缓存（按节点类型前缀或全部）
    
    Request Body (JSON):
        {
            "prefix": "filter"  # 可选：raw_data/filter/group_agg/sort/chart
                                # 不传或为空则清空全部
        }
    
    Response (200 OK):
        {"success": true, "cleared_count": 12}
    """
    _, _, lineage_service = get_services()
    data = request.get_json(silent=True) or {}
    prefix = data.get('prefix', '') or ''
    count = lineage_service.clear_cache(prefix)
    return jsonify({
        'success': True,
        'cleared_count': count,
        'prefix': prefix or 'all',
    }), 200


# ============================================================
#  【v3 新增】故事线 (Story) API
# ============================================================

@api_bp.route('/stories', methods=['GET'])
def list_stories():
    """
    列出所有故事线（可按数据集过滤）

    Query:
        dataset_id: 可选，按数据集过滤

    Response (200 OK):
        {"success": true, "stories": [{"id":..., "title":..., "node_count":..., ...}]}
    """
    story_mgr = get_story_manager()
    dataset_id = request.args.get('dataset_id', '')
    stories = story_mgr.list_stories(dataset_id=dataset_id)
    return jsonify({
        'success': True,
        'stories': [s.to_dict() for s in stories],
        'total': len(stories),
    }), 200


@api_bp.route('/story', methods=['POST'])
def create_story():
    """
    创建新故事线

    Request Body:
        {
            "title": "销售数据报告",
            "description": "2024年各地区销售分析",
            "dataset_id": "uuid"
        }

    Response (200 OK):
        {"success": true, "story": {...}}
    """
    story_mgr = get_story_manager()
    data = request.get_json(silent=True) or {}
    story = story_mgr.create_story(
        title=data.get('title', '未命名故事线'),
        dataset_id=data.get('dataset_id', ''),
        description=data.get('description', ''),
    )
    return jsonify({
        'success': True,
        'story': story.to_dict(),
    }), 201


@api_bp.route('/story/<story_id>', methods=['GET'])
def get_story(story_id):
    """
    获取故事线详情（含节点 + 连线）

    Response (200 OK):
        {"success": true, "story": {...}}
    """
    story_mgr = get_story_manager()
    story = story_mgr.get_story(story_id)
    if not story:
        return jsonify({'success': False, 'message': '故事线不存在'}), 404
    return jsonify({
        'success': True,
        'story': story.to_dict(),
    }), 200


@api_bp.route('/story/<story_id>', methods=['PUT'])
def update_story(story_id):
    """
    更新故事线基本信息

    Request Body:
        {"title": "...", "description": "...", "canvas_config": {...}, ...}

    Response:
        {"success": true, "story": {...}}
    """
    story_mgr = get_story_manager()
    data = request.get_json(silent=True) or {}
    story = story_mgr.update_story(story_id, data)
    if not story:
        return jsonify({'success': False, 'message': '故事线不存在'}), 404
    return jsonify({
        'success': True,
        'story': story.to_dict(),
    }), 200


@api_bp.route('/story/<story_id>', methods=['DELETE'])
def delete_story(story_id):
    """删除故事线"""
    story_mgr = get_story_manager()
    ok = story_mgr.delete_story(story_id)
    if not ok:
        return jsonify({'success': False, 'message': '故事线不存在'}), 404
    return jsonify({'success': True, 'message': '删除成功'}), 200


# ---- 节点 API ----

@api_bp.route('/story/<story_id>/nodes', methods=['POST'])
def add_story_node(story_id):
    """
    向画布添加节点（图表/文本/图片）

    Request Body:
        {
            "node_type": "chart",         # chart | text | image
            "position": {"x": 100, "y": 200},
            "size": {"width": 400, "height": 300},
            "chart_id": "chart_xxx",      # chart类型必填
            "content": "标题文字",         # text类型用
            "image_url": "https://..."    # image类型用
            ...
        }
    """
    story_mgr = get_story_manager()
    if not story_mgr.get_story(story_id):
        return jsonify({'success': False, 'message': '故事线不存在'}), 404
    data = request.get_json(silent=True) or {}
    node = story_mgr.add_node(story_id, data)
    if not node:
        return jsonify({'success': False, 'message': '添加节点失败'}), 400
    return jsonify({
        'success': True,
        'node': node.to_dict(),
    }), 201


@api_bp.route('/story/<story_id>/node/<node_id>', methods=['PUT'])
def update_story_node(story_id, node_id):
    """更新节点（位置/大小/内容等）"""
    story_mgr = get_story_manager()
    if not story_mgr.get_story(story_id):
        return jsonify({'success': False, 'message': '故事线不存在'}), 404
    data = request.get_json(silent=True) or {}
    node = story_mgr.update_node(story_id, node_id, data)
    if not node:
        return jsonify({'success': False, 'message': '节点不存在'}), 404
    return jsonify({
        'success': True,
        'node': node.to_dict(),
    }), 200


@api_bp.route('/story/<story_id>/node/<node_id>', methods=['DELETE'])
def delete_story_node(story_id, node_id):
    """删除节点（同时删除相关连线）"""
    story_mgr = get_story_manager()
    if not story_mgr.get_story(story_id):
        return jsonify({'success': False, 'message': '故事线不存在'}), 404
    ok = story_mgr.delete_node(story_id, node_id)
    return jsonify({'success': ok, 'message': '删除成功' if ok else '节点不存在'}), (200 if ok else 404)


@api_bp.route('/story/<story_id>/nodes/batch', methods=['PUT'])
def batch_update_story_nodes(story_id):
    """批量更新节点（拖拽保存用）"""
    story_mgr = get_story_manager()
    if not story_mgr.get_story(story_id):
        return jsonify({'success': False, 'message': '故事线不存在'}), 404
    data = request.get_json(silent=True) or {}
    nodes = data.get('nodes', [])
    count = story_mgr.batch_update_nodes(story_id, nodes)
    return jsonify({
        'success': True,
        'updated_count': count,
    }), 200


# ---- 连线 API ----

@api_bp.route('/story/<story_id>/edges', methods=['POST'])
def add_story_edge(story_id):
    """
    添加连线（箭头 + 联动筛选）

    Request Body:
        {
            "source": "node_a",
            "target": "node_b",
            "label": "筛选：华东",
            "animated": true,
            "color": "#1890ff",
            "filters": [{"column": "地区", "operator": "eq", "value": "华东"}],
            "filter_mode": "append"   # append | replace
        }
    """
    story_mgr = get_story_manager()
    if not story_mgr.get_story(story_id):
        return jsonify({'success': False, 'message': '故事线不存在'}), 404
    data = request.get_json(silent=True) or {}
    edge = story_mgr.add_edge(story_id, data)
    if not edge:
        return jsonify({'success': False, 'message': '添加连线失败'}), 400
    return jsonify({
        'success': True,
        'edge': edge.to_dict(),
    }), 201


@api_bp.route('/story/<story_id>/edge/<edge_id>', methods=['PUT'])
def update_story_edge(story_id, edge_id):
    """更新连线（筛选条件、样式等）"""
    story_mgr = get_story_manager()
    if not story_mgr.get_story(story_id):
        return jsonify({'success': False, 'message': '故事线不存在'}), 404
    data = request.get_json(silent=True) or {}
    edge = story_mgr.update_edge(story_id, edge_id, data)
    if not edge:
        return jsonify({'success': False, 'message': '连线不存在'}), 404
    return jsonify({
        'success': True,
        'edge': edge.to_dict(),
    }), 200


@api_bp.route('/story/<story_id>/edge/<edge_id>', methods=['DELETE'])
def delete_story_edge(story_id, edge_id):
    """删除连线"""
    story_mgr = get_story_manager()
    if not story_mgr.get_story(story_id):
        return jsonify({'success': False, 'message': '故事线不存在'}), 404
    ok = story_mgr.delete_edge(story_id, edge_id)
    return jsonify({'success': ok, 'message': '删除成功' if ok else '连线不存在'}), (200 if ok else 404)


# ---- 联动筛选 API ----

@api_bp.route('/story/<story_id>/linked-filters', methods=['POST'])
def compute_linked_filters(story_id):
    """
    计算激活某节点后，各目标图表应应用的联动筛选

    Request Body:
        {"trigger_node_id": "node_xxx"}

    Response:
        {
            "success": true,
            "trigger_node_id": "node_xxx",
            "target_count": 2,
            "targets": [
                {
                    "node_id": "target_node_1",
                    "chart_id": "chart_xxx",
                    "filters": [...],
                    "filter_mode": "append"
                },
                ...
            ]
        }
    """
    story_mgr = get_story_manager()
    if not story_mgr.get_story(story_id):
        return jsonify({'success': False, 'message': '故事线不存在'}), 404
    data = request.get_json(silent=True) or {}
    trigger_id = data.get('trigger_node_id', '')
    if not trigger_id:
        return jsonify({'success': False, 'message': '缺少 trigger_node_id'}), 400
    result = story_mgr.compute_linked_filters(story_id, trigger_id)
    return jsonify({
        'success': True,
        **result,
    }), 200


@api_bp.route('/health', methods=['GET'])
def health_check():
    """
    健康检查端点（扩展：包含缓存和DAG状态）
    """
    _, _, lineage_service = get_services()
    dag_stats = lineage_service.get_dag_performance()
    cache_stats = lineage_service.get_cache_stats()
    return jsonify({
        'status': 'ok',
        'message': 'Data Lineage Platform API is running (v2: incremental+cache)',
        'version': '2.0.0',
        'features': {
            'incremental_update': True,
            'column_lineage': True,
            'redis_cache': cache_stats.get('backend') == 'redis',
            'memory_cache_fallback': cache_stats.get('backend') in ('redis', 'memory'),
        },
        'dag': {k: dag_stats.get(k) for k in ('total_nodes', 'total_edges', 'dirty_nodes')},
        'cache': {k: cache_stats.get(k) for k in ('backend', 'hit_rate', 'hits', 'misses', 'skipped_via_lineage')},
    }), 200
