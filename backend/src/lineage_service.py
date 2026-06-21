"""
数据血缘服务模块

负责管理数据血缘关系和影响分析：
- 图表创建时的DAG节点构建和血缘链路生成
- 数据修改后的影响范围分析
- 影响程度评分算法
"""

import uuid
import pandas as pd
import numpy as np
from typing import List, Dict, Any, Optional, Tuple, Set

from .models import (
    Node,
    DAGManager,
    NODE_TYPE_RAW_DATA,
    NODE_TYPE_FILTER,
    NODE_TYPE_GROUP_AGG,
    NODE_TYPE_SORT,
    NODE_TYPE_CHART,
)
from .data_service import (
    DatasetManager,
    process_chart_data,
    dataframe_to_records,
    compute_dataframe_hash,
)


# 影响分数权重配置
IMPACT_WEIGHTS = {
    'axis_field': 0.35,       # 作为X轴或Y轴字段的权重
    'group_field': 0.25,      # 作为分组字段的权重
    'agg_field': 0.20,        # 作为聚合字段的权重
    'filter_match': 0.15,     # 值在筛选范围内的权重
    'sort_field': 0.05,       # 作为排序字段的权重
}


class LineageService:
    """
    数据血缘服务

    管理数据血缘DAG图，提供：
    - 图表创建时的节点链构建
    - 数据修改影响分析
    - 血缘路径查询
    """

    def __init__(self, dataset_manager: DatasetManager, dag_manager: DAGManager):
        """
        初始化血缘服务

        Args:
            dataset_manager: 数据集管理器
            dag_manager: DAG图管理器
        """
        self.dataset_manager = dataset_manager
        self.dag_manager = dag_manager

        # 图表配置缓存: chart_id -> chart_config
        self._chart_configs: Dict[str, Dict[str, Any]] = {}

        # 图表数据缓存: chart_id -> data_records
        self._chart_data: Dict[str, List[Dict[str, Any]]] = {}

    def create_raw_data_node(self, dataset_id: str) -> Optional[str]:
        """
        为数据集创建原始数据节点（如果不存在）

        Args:
            dataset_id: 数据集ID

        Returns:
            原始数据节点ID
        """
        dataset_info = self.dataset_manager.get_dataset_info(dataset_id)
        if not dataset_info:
            return None

        # 检查是否已存在该数据集的raw_data节点
        existing_nodes = self.dag_manager.get_nodes_by_type(NODE_TYPE_RAW_DATA)
        for node in existing_nodes:
            if node.metadata.get('dataset_id') == dataset_id:
                return node.id

        # 创建新的raw_data节点
        node_id = f"raw_{dataset_id[:8]}"
        node = Node(
            id=node_id,
            type=NODE_TYPE_RAW_DATA,
            parent_ids=[],
            operation=f"原始数据集: {dataset_info.get('filename', dataset_id)}",
            data_hash=dataset_info.get('data_hash', ''),
            metadata={
                'dataset_id': dataset_id,
                'filename': dataset_info.get('filename', ''),
                'row_count': dataset_info.get('row_count', 0),
                'column_count': dataset_info.get('column_count', 0),
                'columns': dataset_info.get('columns', []),
            },
        )

        try:
            self.dag_manager.add_node(node)
        except ValueError:
            # 节点已存在，返回已有节点
            for n in existing_nodes:
                if n.metadata.get('dataset_id') == dataset_id:
                    return n.id

        return node_id

    def create_chart_pipeline(
        self,
        chart_config: Dict[str, Any],
    ) -> Tuple[bool, Optional[str], Optional[Dict[str, Any]], Optional[str]]:
        """
        创建图表的数据处理流水线（DAG节点链）

        根据图表配置创建：
        filter -> group_agg -> sort -> chart 节点链

        Args:
            chart_config: 图表配置字典
                {
                    "dataset_id": str,
                    "chart_type": str,
                    "x_field": str,
                    "y_fields": List[str],
                    "filters": List[Dict],
                    "group_by": List[str],
                    "aggregations": Dict[str, str],
                    "sort": List[Dict],
                    "title": str (可选),
                }

        Returns:
            (是否成功, chart_id, 血缘链路信息, 错误信息)
        """
        dataset_id = chart_config.get('dataset_id')
        if not dataset_id:
            return False, None, None, "dataset_id is required"

        df = self.dataset_manager.get_dataset(dataset_id)
        if df is None:
            return False, None, None, f"Dataset {dataset_id} not found"

        # 步骤1: 获取或创建原始数据节点
        raw_node_id = self.create_raw_data_node(dataset_id)
        if not raw_node_id:
            return False, None, None, "Failed to create raw data node"

        current_parent_id = raw_node_id
        lineage_nodes = [raw_node_id]
        steps_info = {}

        # 获取配置
        filters = chart_config.get('filters') or []
        group_by = chart_config.get('group_by') or []
        aggregations = chart_config.get('aggregations') or {}
        sort_config = chart_config.get('sort') or []
        x_field = chart_config.get('x_field')
        y_fields = chart_config.get('y_fields') or []
        chart_type = chart_config.get('chart_type', 'table')

        # 处理数据
        processed_df, process_steps = process_chart_data(
            df,
            filters=filters,
            group_by=group_by,
            aggregations=aggregations,
            sort=sort_config,
        )

        # 步骤2: 创建筛选节点
        if filters and process_steps.get('filter', {}).get('applied'):
            filter_node_id = f"filter_{uuid.uuid4().hex[:8]}"
            filter_node = Node(
                id=filter_node_id,
                type=NODE_TYPE_FILTER,
                parent_ids=[current_parent_id],
                operation=f"筛选: {len(filters)} 个条件",
                data_hash=compute_dataframe_hash(
                    process_chart_data(df, filters=filters)[0]
                ),
                metadata={
                    'dataset_id': dataset_id,
                    'filters': filters,
                    'row_count_before': process_steps['filter']['row_count_before'],
                    'row_count_after': process_steps['filter']['row_count_after'],
                },
            )
            self.dag_manager.add_node(filter_node)
            current_parent_id = filter_node_id
            lineage_nodes.append(filter_node_id)
            steps_info['filter'] = filter_node_id

        # 步骤3: 创建分组聚合节点
        if group_by and process_steps.get('group_agg', {}).get('applied'):
            # 计算分组聚合后的DataFrame
            if filters:
                df_for_group = process_chart_data(df, filters=filters)[0]
            else:
                df_for_group = df

            group_node_id = f"group_{uuid.uuid4().hex[:8]}"
            group_node = Node(
                id=group_node_id,
                type=NODE_TYPE_GROUP_AGG,
                parent_ids=[current_parent_id],
                operation=f"分组聚合: 按{group_by}分组, {len(aggregations)}个聚合",
                data_hash=compute_dataframe_hash(
                    process_chart_data(
                        df_for_group,
                        group_by=group_by,
                        aggregations=aggregations,
                    )[0]
                ),
                metadata={
                    'dataset_id': dataset_id,
                    'group_by': group_by,
                    'aggregations': aggregations,
                    'row_count_before': process_steps['group_agg']['row_count_before'],
                    'row_count_after': process_steps['group_agg']['row_count_after'],
                    'output_columns': process_steps['group_agg'].get('output_columns', []),
                },
            )
            self.dag_manager.add_node(group_node)
            current_parent_id = group_node_id
            lineage_nodes.append(group_node_id)
            steps_info['group_agg'] = group_node_id

        # 步骤4: 创建排序节点
        if sort_config and process_steps.get('sort', {}).get('applied'):
            sort_node_id = f"sort_{uuid.uuid4().hex[:8]}"
            sort_node = Node(
                id=sort_node_id,
                type=NODE_TYPE_SORT,
                parent_ids=[current_parent_id],
                operation=f"排序: {len(sort_config)} 个字段",
                data_hash=compute_dataframe_hash(
                    processed_df
                ),
                metadata={
                    'dataset_id': dataset_id,
                    'sort_config': sort_config,
                },
            )
            self.dag_manager.add_node(sort_node)
            current_parent_id = sort_node_id
            lineage_nodes.append(sort_node_id)
            steps_info['sort'] = sort_node_id

        # 步骤5: 创建图表节点
        chart_id = f"chart_{uuid.uuid4().hex[:12]}"
        chart_node = Node(
            id=chart_id,
            type=NODE_TYPE_CHART,
            parent_ids=[current_parent_id],
            operation=f"图表: {chart_type}",
            data_hash=compute_dataframe_hash(processed_df),
            metadata={
                'dataset_id': dataset_id,
                'chart_type': chart_type,
                'x_field': x_field,
                'y_fields': y_fields,
                'filters': filters,
                'group_by': group_by,
                'aggregations': aggregations,
                'sort': sort_config,
                'title': chart_config.get('title', ''),
                'data_columns': list(processed_df.columns),
            },
        )
        self.dag_manager.add_node(chart_node)
        lineage_nodes.append(chart_id)

        # 缓存配置和数据
        self._chart_configs[chart_id] = {
            **chart_config,
            'chart_id': chart_id,
            'lineage_nodes': lineage_nodes,
            'steps_info': steps_info,
        }
        self._chart_data[chart_id] = dataframe_to_records(processed_df)

        # 构建返回的血缘链路信息
        lineage_info = {
            'chart_id': chart_id,
            'lineage_nodes': lineage_nodes,
            'steps_info': steps_info,
            'lineage_path': [
                self.dag_manager.get_node(nid).to_dict()
                for nid in lineage_nodes
                if self.dag_manager.get_node(nid)
            ],
        }

        return True, chart_id, lineage_info, None

    def get_chart_data(self, chart_id: str) -> Optional[Dict[str, Any]]:
        """
        获取图表数据和配置

        Args:
            chart_id: 图表ID

        Returns:
            图表信息字典，包含配置和数据
        """
        config = self._chart_configs.get(chart_id)
        data = self._chart_data.get(chart_id)
        node = self.dag_manager.get_node(chart_id)

        if not config or not node:
            return None

        return {
            'chart_id': chart_id,
            'config': {
                'dataset_id': config.get('dataset_id'),
                'chart_type': config.get('chart_type'),
                'x_field': config.get('x_field'),
                'y_fields': config.get('y_fields'),
                'filters': config.get('filters'),
                'group_by': config.get('group_by'),
                'aggregations': config.get('aggregations'),
                'sort': config.get('sort'),
                'title': config.get('title'),
            },
            'data': data or [],
            'node': node.to_dict(),
            'lineage_nodes': config.get('lineage_nodes', []),
        }

    def analyze_impact(
        self,
        dataset_id: str,
        row: int,
        col: str,
        old_val: Any,
        new_val: Any,
    ) -> Dict[str, Any]:
        """
        分析数据修改的影响范围

        影响分析算法：
        1. 找到所有依赖该数据集的图表节点
        2. 对每个图表计算影响分数（0-1）：
           - 列作为X/Y轴字段：+0.35
           - 列作为分组字段：+0.25
           - 列作为聚合字段：+0.20
           - 修改的值在筛选范围内：+0.15
           - 列作为排序字段：+0.05

        Args:
            dataset_id: 数据集ID
            row: 行索引
            col: 列名
            old_val: 旧值
            new_val: 新值

        Returns:
            影响分析结果
            {
                "modified_cell": {"row": int, "col": str, "old_val": any, "new_val": any},
                "affected_charts": [
                    {
                        "chart_id": str,
                        "score": float (0-1),
                        "impact_factors": {
                            "axis_field": bool,
                            "group_field": bool,
                            "agg_field": bool,
                            "filter_match": bool,
                            "sort_field": bool,
                        },
                        "lineage_path": list,
                    },
                    ...
                ],
                "total_affected": int,
            }
        """
        result = {
            'modified_cell': {
                'dataset_id': dataset_id,
                'row': row,
                'col': col,
                'old_val': old_val,
                'new_val': new_val,
            },
            'affected_charts': [],
            'total_affected': 0,
        }

        # 获取数据集
        df = self.dataset_manager.get_dataset(dataset_id)
        if df is None:
            return result

        # 检查列是否存在
        if col not in df.columns:
            return result

        # 获取原始数据节点
        raw_node_id = None
        raw_nodes = self.dag_manager.get_nodes_by_type(NODE_TYPE_RAW_DATA)
        for node in raw_nodes:
            if node.metadata.get('dataset_id') == dataset_id:
                raw_node_id = node.id
                break

        if not raw_node_id:
            return result

        # 获取所有依赖该数据集的后代节点（即图表节点）
        all_descendants = self.dag_manager.get_all_descendants(raw_node_id)
        chart_nodes = []
        for node_id in all_descendants:
            node = self.dag_manager.get_node(node_id)
            if node and node.type == NODE_TYPE_CHART:
                chart_nodes.append(node)

        if not chart_nodes:
            return result

        # 获取修改前的行数据（用于筛选判断）
        row_data = {}
        if 0 <= row < len(df):
            row_series = df.iloc[row]
            for c in df.columns:
                val = row_series[c]
                row_data[c] = None if pd.isna(val) else val

        # 对每个图表计算影响分数
        for chart_node in chart_nodes:
            chart_id = chart_node.id
            metadata = chart_node.metadata
            config = self._chart_configs.get(chart_id, {})

            score = 0.0
            impact_factors = {
                'axis_field': False,
                'group_field': False,
                'agg_field': False,
                'filter_match': False,
                'sort_field': False,
            }

            # 1. 检查是否作为X轴或Y轴字段
            x_field = metadata.get('x_field') or config.get('x_field')
            y_fields = metadata.get('y_fields') or config.get('y_fields') or []
            if col == x_field or col in y_fields:
                score += IMPACT_WEIGHTS['axis_field']
                impact_factors['axis_field'] = True

            # 2. 检查是否作为分组字段
            group_by = metadata.get('group_by') or config.get('group_by') or []
            if col in group_by:
                score += IMPACT_WEIGHTS['group_field']
                impact_factors['group_field'] = True

            # 3. 检查是否作为聚合字段
            aggregations = metadata.get('aggregations') or config.get('aggregations') or {}
            if col in aggregations:
                score += IMPACT_WEIGHTS['agg_field']
                impact_factors['agg_field'] = True

            # 4. 检查是否用于筛选条件
            filters = metadata.get('filters') or config.get('filters') or []
            filter_match = self._check_filter_match(filters, col, old_val, new_val, row_data)
            if filter_match:
                score += IMPACT_WEIGHTS['filter_match']
                impact_factors['filter_match'] = True

            # 5. 检查是否作为排序字段
            sort_config = metadata.get('sort') or config.get('sort') or []
            for sort_item in sort_config:
                if sort_item.get('column') == col:
                    score += IMPACT_WEIGHTS['sort_field']
                    impact_factors['sort_field'] = True
                    break

            # 6. 额外加分：分组聚合后的聚合结果列也可能受影响
            # 检查重命名后的列名（如 "销售额_sum" 包含原列名）
            if not impact_factors['agg_field'] and aggregations:
                for agg_col in aggregations.keys():
                    # 对于sum/mean等聚合，如果该列的值变化，聚合结果也会变化
                    # 这里检查该图表的数据列是否包含基于修改列的聚合
                    output_cols = metadata.get('data_columns', [])
                    for out_col in output_cols:
                        if f"{col}_" in out_col and agg_col == col:
                            score += IMPACT_WEIGHTS['agg_field'] * 0.5
                            impact_factors['agg_field'] = True
                            break
                    if impact_factors['agg_field']:
                        break

            # 确保分数在 [0, 1] 范围内
            score = max(0.0, min(1.0, score))

            if score > 0:
                # 获取血缘路径
                lineage_path = [
                    n.to_dict()
                    for n in self.dag_manager.get_lineage_path(chart_id)
                ]

                result['affected_charts'].append({
                    'chart_id': chart_id,
                    'chart_type': metadata.get('chart_type', ''),
                    'title': metadata.get('title', ''),
                    'score': round(score, 4),
                    'impact_factors': impact_factors,
                    'lineage_path': lineage_path,
                })

        # 按影响分数降序排序
        result['affected_charts'].sort(key=lambda x: x['score'], reverse=True)
        result['total_affected'] = len(result['affected_charts'])

        return result

    def _check_filter_match(
        self,
        filters: List[Dict[str, Any]],
        col: str,
        old_val: Any,
        new_val: Any,
        row_data: Dict[str, Any],
    ) -> bool:
        """
        检查修改的值是否在筛选条件范围内

        Args:
            filters: 筛选条件列表
            col: 修改的列名
            old_val: 旧值
            new_val: 新值
            row_data: 修改前的行数据

        Returns:
            是否在筛选范围内（即会影响筛选结果）
        """
        for f in filters:
            filter_col = f.get('column')
            if filter_col != col:
                # 检查其他列的筛选条件中，该修改行的值是否匹配
                # 即该行是否在筛选结果中（如果该行在筛选结果中，则其修改会影响结果）
                continue

            operator = f.get('operator')
            filter_value = f.get('value')

            # 检查旧值或新值是否满足该筛选条件
            old_match = self._value_matches_filter(old_val, operator, filter_value)
            new_match = self._value_matches_filter(new_val, operator, filter_value)

            # 如果旧值和新值的筛选结果不同，则该修改会影响筛选结果
            if old_match != new_match:
                return True

            # 即使筛选结果相同，如果筛选条件本身就针对该列，也应该有影响
            # （比如修改了值，但仍在范围内，对于count之外的聚合可能有影响）
            if old_match or new_match:
                return True

        # 对于涉及其他列的筛选条件，检查该行是否在筛选结果中
        # 如果该行本身就在筛选结果中，那么修改它的值可能会影响后续的分组聚合
        other_filters = [f for f in filters if f.get('column') != col]
        if other_filters and self._row_matches_filters(row_data, other_filters):
            # 该行在筛选结果中，且修改的列用于其他目的（分组/聚合/轴）
            # 这里仅返回true表示有筛选关联
            return any(
                f.get('column') == col for f in filters
            ) or len(filters) == 0

        return False

    @staticmethod
    def _value_matches_filter(value: Any, operator: str, filter_value: Any) -> bool:
        """
        检查单个值是否满足筛选条件

        Args:
            value: 要检查的值
            operator: 操作符
            filter_value: 筛选条件值

        Returns:
            是否满足条件
        """
        try:
            if value is None or (isinstance(value, float) and np.isnan(value)):
                return operator in ('isnull',)

            if operator == 'eq':
                return value == filter_value
            elif operator == 'neq':
                return value != filter_value
            elif operator == 'gt':
                return value > filter_value
            elif operator == 'gte':
                return value >= filter_value
            elif operator == 'lt':
                return value < filter_value
            elif operator == 'lte':
                return value <= filter_value
            elif operator == 'in':
                vals = filter_value if isinstance(filter_value, list) else [filter_value]
                return value in vals
            elif operator == 'not_in':
                vals = filter_value if isinstance(filter_value, list) else [filter_value]
                return value not in vals
            elif operator == 'contains':
                return str(filter_value).lower() in str(value).lower()
            elif operator == 'not_contains':
                return str(filter_value).lower() not in str(value).lower()
            elif operator == 'between':
                if isinstance(filter_value, (list, tuple)) and len(filter_value) >= 2:
                    return filter_value[0] <= value <= filter_value[1]
                return False
            elif operator == 'isnull':
                return False
            elif operator == 'notnull':
                return True
        except (TypeError, ValueError):
            return False

        return False

    @staticmethod
    def _row_matches_filters(
        row_data: Dict[str, Any],
        filters: List[Dict[str, Any]],
    ) -> bool:
        """
        检查一行数据是否满足所有筛选条件

        Args:
            row_data: 行数据字典
            filters: 筛选条件列表

        Returns:
            是否满足所有条件
        """
        for f in filters:
            col = f.get('column')
            operator = f.get('operator')
            filter_value = f.get('value')
            value = row_data.get(col)

            if not LineageService._value_matches_filter(value, operator, filter_value):
                return False

        return True

    def get_lineage_for_chart(self, chart_id: str) -> Optional[Dict[str, Any]]:
        """
        获取图表的完整血缘链路

        Args:
            chart_id: 图表ID

        Returns:
            血缘链路信息
        """
        chart_node = self.dag_manager.get_node(chart_id)
        if not chart_node or chart_node.type != NODE_TYPE_CHART:
            return None

        lineage_nodes = self.dag_manager.get_lineage_path(chart_id)

        # 获取子图的边
        lineage_ids = {n.id for n in lineage_nodes}
        all_edges = self.dag_manager.get_all_edges()
        lineage_edges = [
            e for e in all_edges
            if e['source'] in lineage_ids and e['target'] in lineage_ids
        ]

        # 获取图表配置
        config = self._chart_configs.get(chart_id, {})

        return {
            'chart_id': chart_id,
            'chart_type': chart_node.metadata.get('chart_type', ''),
            'title': chart_node.metadata.get('title', ''),
            'lineage_nodes': [n.to_dict() for n in lineage_nodes],
            'lineage_edges': lineage_edges,
            'config': {
                'dataset_id': config.get('dataset_id'),
                'chart_type': config.get('chart_type'),
                'x_field': config.get('x_field'),
                'y_fields': config.get('y_fields'),
                'filters': config.get('filters'),
                'group_by': config.get('group_by'),
                'aggregations': config.get('aggregations'),
                'sort': config.get('sort'),
            },
        }

    def refresh_chart_data(self, chart_id: str) -> bool:
        """
        刷新图表数据（当原始数据修改后调用）

        Args:
            chart_id: 图表ID

        Returns:
            是否成功刷新
        """
        config = self._chart_configs.get(chart_id)
        if not config:
            return False

        dataset_id = config.get('dataset_id')
        df = self.dataset_manager.get_dataset(dataset_id)
        if df is None:
            return False

        filters = config.get('filters') or []
        group_by = config.get('group_by') or []
        aggregations = config.get('aggregations') or {}
        sort_config = config.get('sort') or []

        processed_df, _ = process_chart_data(
            df,
            filters=filters,
            group_by=group_by,
            aggregations=aggregations,
            sort=sort_config,
        )

        self._chart_data[chart_id] = dataframe_to_records(processed_df)

        # 更新chart节点的data_hash
        new_hash = compute_dataframe_hash(processed_df)
        self.dag_manager.update_node(chart_id, data_hash=new_hash)

        return True

    def refresh_all_charts_for_dataset(self, dataset_id: str) -> int:
        """
        刷新某个数据集的所有图表数据

        Args:
            dataset_id: 数据集ID

        Returns:
            刷新的图表数量
        """
        raw_node_id = None
        raw_nodes = self.dag_manager.get_nodes_by_type(NODE_TYPE_RAW_DATA)
        for node in raw_nodes:
            if node.metadata.get('dataset_id') == dataset_id:
                raw_node_id = node.id
                break

        if not raw_node_id:
            return 0

        all_descendants = self.dag_manager.get_all_descendants(raw_node_id)
        count = 0
        for node_id in all_descendants:
            node = self.dag_manager.get_node(node_id)
            if node and node.type == NODE_TYPE_CHART:
                if self.refresh_chart_data(node_id):
                    count += 1

        return count
