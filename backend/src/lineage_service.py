"""
数据血缘服务模块（v2 增量计算优化版）

负责管理数据血缘关系和影响分析：
- 图表创建时的DAG节点构建和血缘链路生成（使用v2管线，仅执行1次）
- 数据修改后的【增量计算引擎】：只重跑受影响子图 + 缓存短路
- 影响程度评分算法（元数据级别，快速判断）

【v2 核心优化】：
1. create_chart_pipeline 内 process_chart_data 只执行 1 次（原3+次）
2. incremental_update：基于列级血缘快速提取子图，拓扑排序后增量重算
3. 节点粒度缓存命中判断：父节点hash不变 + 本节点config不变 → 100%命中，跳过计算
"""

import time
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
    execute_pipeline_with_lineage,  # v2 管线
    StepLineageInfo,
    dataframe_to_records,
    compute_dataframe_hash,
    compute_config_hash,
)
from .cache_service import CacheService, get_default_cache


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
    - 图表创建时的节点链构建（v2管线，单次执行）
    - 数据修改影响分析（元数据级别快速评分）
    - 【新增】增量计算引擎 incremental_update
    """

    def __init__(
        self,
        dataset_manager: DatasetManager,
        dag_manager: DAGManager,
        cache: Optional[CacheService] = None,
    ):
        """
        初始化血缘服务

        Args:
            dataset_manager: 数据集管理器
            dag_manager: DAG图管理器
            cache: 缓存服务（None则使用全局默认）
        """
        self.dataset_manager = dataset_manager
        self.dag_manager = dag_manager
        self.cache = cache or get_default_cache()

        # ---- 原有缓存 ----
        self._chart_configs: Dict[str, Dict[str, Any]] = {}
        self._chart_data: Dict[str, List[Dict[str, Any]]] = {}

        # ---- 新增：节点输出DataFrame内存缓存（增量计算核心）----
        # key: node_id, value: 该节点输出的 pd.DataFrame
        # 用于：子节点计算时直接从父节点取输入，不用每次重溯到原始数据
        self._node_outputs: Dict[str, pd.DataFrame] = {}

    # ============================================================
    #  基础接口
    # ============================================================

    def create_raw_data_node(self, dataset_id: str) -> Optional[str]:
        """
        为数据集创建原始数据节点（如果不存在）
        v2: 同时填充 column_deps = 所有列, column_outputs = 所有列
        """
        dataset_info = self.dataset_manager.get_dataset_info(dataset_id)
        if not dataset_info:
            return None

        df = self.dataset_manager.get_dataset(dataset_id)
        col_hashes = self.dataset_manager.get_column_hashes(dataset_id)
        all_cols = set(df.columns) if df is not None else set()

        # 检查是否已存在该数据集的raw_data节点
        existing_nodes = self.dag_manager.get_nodes_by_type(NODE_TYPE_RAW_DATA)
        for node in existing_nodes:
            if node.metadata.get('dataset_id') == dataset_id:
                # 更新列级信息（以防之前创建的节点缺少字段）
                if not node.column_outputs:
                    node.column_outputs = all_cols
                    node.column_deps = set()  # raw节点无依赖
                    for col in all_cols:
                        node.column_lineage[col] = {col}
                    node.config_sig = 'raw_data_none'
                    node.dirty = False
                return node.id

        # 创建新的raw_data节点
        node_id = f"raw_{dataset_id[:8]}"
        data_hash = dataset_info.get('data_hash', compute_dataframe_hash(df) if df is not None else '')

        node = Node(
            id=node_id,
            type=NODE_TYPE_RAW_DATA,
            parent_ids=[],
            operation=f"原始数据集: {dataset_info.get('filename', dataset_id)}",
            data_hash=data_hash,
            metadata={
                'dataset_id': dataset_id,
                'filename': dataset_info.get('filename', ''),
                'row_count': dataset_info.get('row_count', 0),
                'column_count': dataset_info.get('column_count', 0),
                'columns': dataset_info.get('columns', []),
            },
            # ---- v2 新增字段 ----
            column_deps=set(),
            column_outputs=all_cols,
            column_lineage={col: {col} for col in all_cols},
            config_sig='raw_data_none',
            dirty=False,
        )

        # 缓存 raw 节点的输出
        self._node_outputs[node_id] = df.copy() if df is not None else None

        try:
            self.dag_manager.add_node(node)
        except ValueError:
            for n in existing_nodes:
                if n.metadata.get('dataset_id') == dataset_id:
                    return n.id

        return node_id

    # ============================================================
    #  v2 管线：创建图表时只执行 1 次 process_chart_data
    # ============================================================

    def create_chart_pipeline(
        self,
        chart_config: Dict[str, Any],
    ) -> Tuple[bool, Optional[str], Optional[Dict[str, Any]], Optional[str]]:
        """
        【v2 优化版】创建图表的数据处理流水线

        核心改进：process_chart_data 只执行 1 次，同时产出所有节点的
        data_hash / config_sig / column_deps 信息，消除原 3+ 次冗余调用。
        """
        t_total_start = time.time()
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
        lineage_nodes: List[str] = [raw_node_id]
        steps_info: Dict[str, str] = {}

        # 获取配置
        filters = chart_config.get('filters') or []
        group_by = chart_config.get('group_by') or []
        aggregations = chart_config.get('aggregations') or {}
        sort_config = chart_config.get('sort') or []
        x_field = chart_config.get('x_field')
        y_fields = chart_config.get('y_fields') or []
        chart_type = chart_config.get('chart_type', 'table')

        raw_node = self.dag_manager.get_node(raw_node_id)
        parent_hash = raw_node.data_hash if raw_node else ''

        # -------------------
        # 执行 v2 管线（仅此 1 次！）
        # -------------------
        processed_df, process_steps, steps_lineage_dict = execute_pipeline_with_lineage(
            df,
            filters=filters,
            group_by=group_by,
            aggregations=aggregations,
            sort=sort_config,
            cache=self.cache,
            parent_hash=parent_hash,
        )
        final_hash = process_steps.get('final_hash', compute_dataframe_hash(processed_df))

        # -------------------
        # 根据管线结果逐个创建 DAG 节点
        # -------------------
        # 步骤2: 筛选节点
        if filters and process_steps.get('filter', {}).get('applied'):
            sl: StepLineageInfo = steps_lineage_dict['filter']
            filter_node_id = f"filter_{uuid.uuid4().hex[:8]}"
            filter_node = Node(
                id=filter_node_id,
                type=NODE_TYPE_FILTER,
                parent_ids=[current_parent_id],
                operation=f"筛选: {len(filters)} 个条件",
                data_hash=sl.output_hash,
                metadata={
                    'dataset_id': dataset_id,
                    'filters': filters,
                    'row_count_before': process_steps['filter']['row_count_before'],
                    'row_count_after': process_steps['filter']['row_count_after'],
                },
                # v2 字段
                column_deps=sl.column_deps,
                column_outputs=sl.column_outputs,
                column_lineage=sl.column_lineage,
                config_sig=sl.config_sig,
                dirty=False,
                last_calc_ms=sl.calc_ms,
                recalc_count=1,
            )
            self.dag_manager.add_node(filter_node)
            self._node_outputs[filter_node_id] = sl.output_df.copy()
            current_parent_id = filter_node_id
            lineage_nodes.append(filter_node_id)
            steps_info['filter'] = filter_node_id

        # 步骤3: 分组聚合节点
        if group_by and process_steps.get('group_agg', {}).get('applied'):
            sl = steps_lineage_dict['group_agg']
            group_node_id = f"group_{uuid.uuid4().hex[:8]}"
            group_node = Node(
                id=group_node_id,
                type=NODE_TYPE_GROUP_AGG,
                parent_ids=[current_parent_id],
                operation=f"分组聚合: 按{group_by}分组, {len(aggregations)}个聚合",
                data_hash=sl.output_hash,
                metadata={
                    'dataset_id': dataset_id,
                    'group_by': group_by,
                    'aggregations': aggregations,
                    'row_count_before': process_steps['group_agg']['row_count_before'],
                    'row_count_after': process_steps['group_agg']['row_count_after'],
                    'output_columns': process_steps['group_agg'].get('output_columns', []),
                },
                column_deps=sl.column_deps,
                column_outputs=sl.column_outputs,
                column_lineage=sl.column_lineage,
                config_sig=sl.config_sig,
                dirty=False,
                last_calc_ms=sl.calc_ms,
                recalc_count=1,
            )
            self.dag_manager.add_node(group_node)
            self._node_outputs[group_node_id] = sl.output_df.copy()
            current_parent_id = group_node_id
            lineage_nodes.append(group_node_id)
            steps_info['group_agg'] = group_node_id

        # 步骤4: 排序节点
        if sort_config and process_steps.get('sort', {}).get('applied'):
            sl = steps_lineage_dict['sort']
            sort_node_id = f"sort_{uuid.uuid4().hex[:8]}"
            sort_node = Node(
                id=sort_node_id,
                type=NODE_TYPE_SORT,
                parent_ids=[current_parent_id],
                operation=f"排序: {len(sort_config)} 个字段",
                data_hash=sl.output_hash,
                metadata={
                    'dataset_id': dataset_id,
                    'sort_config': sort_config,
                },
                column_deps=sl.column_deps,
                column_outputs=sl.column_outputs,
                column_lineage=sl.column_lineage,
                config_sig=sl.config_sig,
                dirty=False,
                last_calc_ms=sl.calc_ms,
                recalc_count=1,
            )
            self.dag_manager.add_node(sort_node)
            self._node_outputs[sort_node_id] = sl.output_df.copy()
            current_parent_id = sort_node_id
            lineage_nodes.append(sort_node_id)
            steps_info['sort'] = sort_node_id

        # 步骤5: 创建图表节点
        chart_id = f"chart_{uuid.uuid4().hex[:12]}"
        # chart节点的列级血缘：实际依赖 = x_field + y_fields
        chart_deps: Set[str] = set()
        if x_field and x_field in processed_df.columns:
            chart_deps.add(x_field)
        for yf in y_fields:
            # y_fields可能是原列名，也可能是聚合后列名（销售额_sum）
            if yf in processed_df.columns:
                chart_deps.add(yf)
            # 如果该图有聚合配置，原列名也算作依赖
            if yf in aggregations:
                chart_deps.add(yf)

        # chart 节点的 column_lineage：每个输出列依赖输入列
        chart_lineage: Dict[str, Set[str]] = {}
        for col in processed_df.columns:
            chart_lineage[col] = {col}

        total_ms = (time.time() - t_total_start) * 1000
        chart_node = Node(
            id=chart_id,
            type=NODE_TYPE_CHART,
            parent_ids=[current_parent_id],
            operation=f"图表: {chart_type}",
            data_hash=final_hash,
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
            column_deps=chart_deps,
            column_outputs=set(processed_df.columns),
            column_lineage=chart_lineage,
            config_sig=compute_config_hash({
                'ct': chart_type, 'x': x_field, 'y': y_fields, 'title': chart_config.get('title', ''),
            }),
            dirty=False,
            last_calc_ms=total_ms,
            recalc_count=1,
        )
        self.dag_manager.add_node(chart_node)
        self._node_outputs[chart_id] = processed_df.copy()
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
            # 性能埋点
            'perf': {
                'total_pipeline_ms': round(total_ms, 2),
                'steps_ms': {k: round(v.calc_ms, 2) for k, v in steps_lineage_dict.items()},
                'steps_cached': {k: v.from_cache for k, v in steps_lineage_dict.items()},
            }
        }

        return True, chart_id, lineage_info, None

    def get_chart_data(self, chart_id: str) -> Optional[Dict[str, Any]]:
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

    # ============================================================
    #  【核心】增量计算引擎
    # ============================================================

    def incremental_update(
        self,
        dataset_id: str,
        changed_columns: Optional[Set[str]] = None,
        force_all: bool = False,
    ) -> Dict[str, Any]:
        """
        【增量计算核心引擎】数据变更后，只重算受影响的子图。
        
        算法流程（O(N_nodes + N_edges)，通常<1ms完成图遍历）：
        1. 找到 raw_data 节点
        2. 基于 changed_columns 用列级血缘快速提取受影响子图
           → 如果某节点 column_deps 与 changed_columns 无交集 → 整个子图剪枝
        3. 对受影响子图拓扑排序
        4. 逐个节点判断：
           a. 父节点 data_hash 没变 + 本节点 config_sig 没变 → 查缓存
              → 命中？跳过实际计算，从缓存取结果直接更新
           b. 未命中？按节点类型执行实际计算
        5. 收集所有受影响 chart 的新数据返回
        
        Args:
            dataset_id: 变更的数据集ID
            changed_columns: 发生变更的列名集合（通常单元素）
                             None 时用 force_all=True 强制全量
            force_all: 强制重跑整个DAG（调试用，不推荐）
        
        Returns:
            {
                'success': bool,
                'perf': {...},  # 性能指标
                'affected_charts': [{'chart_id': str, 'new_data': [...], 'node_version': int}],
                'updated_nodes': [node_id...],
                'skipped_nodes': [node_id...],  # 被列级血缘剪枝的
                'cache_stats': {...},
            }
        """
        t0 = time.time()
        perf: Dict[str, Any] = {'changed_columns': sorted(list(changed_columns or []))}
        self.cache.reset_stats()

        result = {
            'success': True,
            'perf': perf,
            'affected_charts': [],
            'updated_nodes': [],
            'skipped_nodes': [],
            'cache_hit_nodes': [],
            'recalculated_nodes': [],
        }

        # ---- Step 1: 定位 raw_data 节点 ----
        raw_nodes = self.dag_manager.get_nodes_by_type(NODE_TYPE_RAW_DATA)
        raw_node_id = None
        for node in raw_nodes:
            if node.metadata.get('dataset_id') == dataset_id:
                raw_node_id = node.id
                break
        if not raw_node_id:
            result['success'] = False
            result['error'] = f"raw_data node not found for dataset {dataset_id}"
            return result

        raw_node: Node = self.dag_manager.get_node(raw_node_id)
        df = self.dataset_manager.get_dataset(dataset_id)
        if df is None:
            result['success'] = False
            result['error'] = f"Dataset {dataset_id} not found"
            return result

        # ---- Step 2: 更新 raw 节点的列哈希 + data_hash ----
        t_raw = time.time()
        new_raw_hash = compute_dataframe_hash(df)
        raw_hash_changed = (new_raw_hash != raw_node.data_hash)
        raw_node.data_hash = new_raw_hash
        raw_node.version += 1
        raw_node.dirty = False
        # 更新节点输出缓存
        self._node_outputs[raw_node_id] = df.copy()
        perf['raw_node_hash_update_ms'] = round((time.time() - t_raw) * 1000, 3)

        # ---- Step 3: 提取受影响子图（列级血缘快速剪枝）----
        t_subgraph = time.time()
        if force_all:
            all_desc = self.dag_manager.get_all_descendants(raw_node_id)
            affected_node_ids = all_desc | {raw_node_id}
            perf['subgraph_extract_method'] = 'force_all'
        else:
            changed_cols = changed_columns or set()
            # 先列级血缘判断，提取子图
            if changed_cols:
                affected_node_ids = self.dag_manager.get_affected_subgraph_by_columns(
                    raw_node_id, changed_cols
                )
                perf['subgraph_extract_method'] = 'column_lineage'
            else:
                # 如果没给changed_cols但hash变了，就用所有后代
                if raw_hash_changed:
                    all_desc = self.dag_manager.get_all_descendants(raw_node_id)
                    affected_node_ids = all_desc | {raw_node_id}
                    perf['subgraph_extract_method'] = 'hash_change_full'
                else:
                    affected_node_ids = set()
                    perf['subgraph_extract_method'] = 'nothing_changed'

        # 被剪枝的 = 所有后代 - 受影响的
        all_descendants = self.dag_manager.get_all_descendants(raw_node_id)
        skipped = all_descendants - affected_node_ids
        result['skipped_nodes'] = sorted(list(skipped))
        self.cache.stats.skipped = len(skipped)
        perf['affected_node_count'] = len(affected_node_ids)
        perf['pruned_node_count'] = len(skipped)
        perf['subgraph_extract_ms'] = round((time.time() - t_subgraph) * 1000, 3)

        if not affected_node_ids:
            perf['total_ms'] = round((time.time() - t0) * 1000, 3)
            result['cache_stats'] = self.cache.get_stats()
            return result

        # ---- Step 4: 子图拓扑排序 + 逐个增量执行 ----
        sorted_nodes = self.dag_manager.get_subgraph_topological_order(affected_node_ids)
        perf['topological_sorted_count'] = len(sorted_nodes)

        updated_chart_ids: List[str] = []

        t_exec = time.time()
        for node in sorted_nodes:
            if node.type == NODE_TYPE_RAW_DATA:
                continue  # raw节点已经处理过

            # --- 判断是否需要重算 ---
            parent_ids = self.dag_manager.get_parents(node.id)
            if not parent_ids:
                continue
            parent_node = self.dag_manager.get_node(parent_ids[0])
            if not parent_node:
                continue
            parent_output_df = self._node_outputs.get(parent_node.id)
            if parent_output_df is None:
                # 父节点输出不在内存中 → 需要从原始数据重建父节点到该节点的链路
                # 简化：强制标记为重算
                parent_changed = True
            else:
                # 父节点数据哈希是否变化 → 对比上次该节点记录的父哈希
                # （存储在 node.metadata._last_parent_hash 里，如无则认为变了）
                last_parent_hash = node.metadata.get('_last_parent_hash', '')
                parent_changed = (last_parent_hash != parent_node.data_hash)
                node.metadata['_last_parent_hash'] = parent_node.data_hash

            # --- 尝试缓存命中短路 ---
            cache_hit = False
            output_df = None
            if not force_all:
                cached = self.cache.get_dataframe(
                    node.type, parent_node.data_hash, node.config_sig
                )
                if cached is not None:
                    cache_hit = True
                    output_df = cached
                    result['cache_hit_nodes'].append(node.id)

            # --- 未命中 → 实际计算 ---
            if output_df is None:
                calc_start = time.time()
                if parent_output_df is None:
                    # 兜底：从原始数据重跑整个管线（极端情况）
                    full_filters = node.metadata.get('filters', [])
                    full_group = node.metadata.get('group_by', [])
                    full_agg = node.metadata.get('aggregations', {})
                    full_sort = node.metadata.get('sort_config', []) or node.metadata.get('sort', [])

                    # 先把所有前置步骤算出
                    tmp_df, _, _ = execute_pipeline_with_lineage(
                        df, filters=full_filters, group_by=full_group,
                        aggregations=full_agg, sort=full_sort,
                        cache=self.cache, parent_hash=new_raw_hash,
                    )
                    # chart节点直接用最终结果；中间节点难以精确，返回整体结果
                    output_df = tmp_df
                else:
                    # 按节点类型单独计算
                    output_df = self._execute_single_node(node, parent_output_df)

                calc_ms = (time.time() - calc_start) * 1000

                # 写缓存
                self.cache.set_dataframe(
                    node.type, parent_node.data_hash, node.config_sig, output_df
                )
                result['recalculated_nodes'].append(node.id)
                self.cache.stats.recalculated += 1

                new_hash = compute_dataframe_hash(output_df)
                node.on_recalculated(new_hash, calc_ms)
            else:
                # 缓存命中，只更新状态
                new_hash = compute_dataframe_hash(output_df)
                node.data_hash = new_hash
                node.dirty = False

            # 保存本节点的输出缓存
            self._node_outputs[node.id] = output_df.copy()
            result['updated_nodes'].append(node.id)

            # 如果是 chart 节点，同步更新 _chart_data
            if node.type == NODE_TYPE_CHART:
                updated_chart_ids.append(node.id)
                records = dataframe_to_records(output_df)
                self._chart_data[node.id] = records

        perf['execution_ms'] = round((time.time() - t_exec) * 1000, 3)
        perf['cache_hits'] = len(result['cache_hit_nodes'])
        perf['recalculations'] = len(result['recalculated_nodes'])

        # ---- Step 5: 汇总受影响图表 ----
        for cid in updated_chart_ids:
            chart_cfg = self._chart_configs.get(cid, {})
            node = self.dag_manager.get_node(cid)
            result['affected_charts'].append({
                'chart_id': cid,
                'title': chart_cfg.get('title', ''),
                'chart_type': chart_cfg.get('chart_type', node.metadata.get('chart_type', '') if node else ''),
                'new_data': self._chart_data.get(cid, []),
                'node_version': node.version if node else 0,
            })

        perf['total_ms'] = round((time.time() - t0) * 1000, 3)
        result['cache_stats'] = self.cache.get_stats()
        return result

    def _execute_single_node(
        self, node: Node, input_df: pd.DataFrame
    ) -> pd.DataFrame:
        """
        按节点类型执行单个计算步骤
        （每个节点只做自己这一层的变换，不追溯上游）
        """
        from .data_service import (
            apply_filters, apply_group_aggregation, apply_sorting,
        )
        if node.type == NODE_TYPE_FILTER:
            filters = node.metadata.get('filters', [])
            return apply_filters(input_df, filters)
        elif node.type == NODE_TYPE_GROUP_AGG:
            group_by = node.metadata.get('group_by', [])
            aggregations = node.metadata.get('aggregations', {})
            return apply_group_aggregation(input_df, group_by, aggregations)
        elif node.type == NODE_TYPE_SORT:
            sort_config = node.metadata.get('sort_config', []) or node.metadata.get('sort', [])
            return apply_sorting(input_df, sort_config)
        elif node.type == NODE_TYPE_CHART:
            # chart节点本身不做数据变换，仅透传父节点结果 + 元数据
            return input_df.copy()
        return input_df.copy()

    # ============================================================
    #  影响分析（元数据级别，快速评分 - 无需修改）
    # ============================================================

    def analyze_impact(
        self,
        dataset_id: str,
        row: int,
        col: str,
        old_val: Any,
        new_val: Any,
    ) -> Dict[str, Any]:
        """
        分析数据修改的影响范围（元数据级别快速评分）
        
        注意：这是"影响程度打分"，不执行实际计算。
        实际数据增量重算由 incremental_update 完成。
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

        df = self.dataset_manager.get_dataset(dataset_id)
        if df is None or col not in df.columns:
            return result

        raw_node_id = None
        raw_nodes = self.dag_manager.get_nodes_by_type(NODE_TYPE_RAW_DATA)
        for node in raw_nodes:
            if node.metadata.get('dataset_id') == dataset_id:
                raw_node_id = node.id
                break
        if not raw_node_id:
            return result

        all_descendants = self.dag_manager.get_all_descendants(raw_node_id)
        chart_nodes = [
            self.dag_manager.get_node(nid)
            for nid in all_descendants
            if self.dag_manager.get_node(nid)
               and self.dag_manager.get_node(nid).type == NODE_TYPE_CHART
        ]
        if not chart_nodes:
            return result

        row_data = {}
        if 0 <= row < len(df):
            row_series = df.iloc[row]
            for c in df.columns:
                val = row_series[c]
                row_data[c] = None if pd.isna(val) else val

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

            x_field = metadata.get('x_field') or config.get('x_field')
            y_fields = metadata.get('y_fields') or config.get('y_fields') or []
            if col == x_field or col in y_fields:
                score += IMPACT_WEIGHTS['axis_field']
                impact_factors['axis_field'] = True

            group_by = metadata.get('group_by') or config.get('group_by') or []
            if col in group_by:
                score += IMPACT_WEIGHTS['group_field']
                impact_factors['group_field'] = True

            aggregations = metadata.get('aggregations') or config.get('aggregations') or {}
            if col in aggregations:
                score += IMPACT_WEIGHTS['agg_field']
                impact_factors['agg_field'] = True

            filters = metadata.get('filters') or config.get('filters') or []
            filter_match = self._check_filter_match(filters, col, old_val, new_val, row_data)
            if filter_match:
                score += IMPACT_WEIGHTS['filter_match']
                impact_factors['filter_match'] = True

            sort_config = metadata.get('sort') or config.get('sort') or []
            for sort_item in sort_config:
                if sort_item.get('column') == col:
                    score += IMPACT_WEIGHTS['sort_field']
                    impact_factors['sort_field'] = True
                    break

            if not impact_factors['agg_field'] and aggregations:
                for agg_col in aggregations.keys():
                    output_cols = metadata.get('data_columns', [])
                    for out_col in output_cols:
                        if f"{col}_" in out_col and agg_col == col:
                            score += IMPACT_WEIGHTS['agg_field'] * 0.5
                            impact_factors['agg_field'] = True
                            break
                    if impact_factors['agg_field']:
                        break

            score = max(0.0, min(1.0, score))
            if score > 0:
                lineage_path = [
                    n.to_dict() for n in self.dag_manager.get_lineage_path(chart_id)
                ]
                result['affected_charts'].append({
                    'chart_id': chart_id,
                    'chart_type': metadata.get('chart_type', ''),
                    'title': metadata.get('title', ''),
                    'score': round(score, 4),
                    'impact_factors': impact_factors,
                    'lineage_path': lineage_path,
                    'node_version': chart_node.version,
                })

        result['affected_charts'].sort(key=lambda x: x['score'], reverse=True)
        result['total_affected'] = len(result['affected_charts'])
        return result

    # ---- filter判断辅助函数（原逻辑不变）----
    def _check_filter_match(
        self,
        filters: List[Dict[str, Any]],
        col: str,
        old_val: Any,
        new_val: Any,
        row_data: Dict[str, Any],
    ) -> bool:
        for f in filters:
            filter_col = f.get('column')
            if filter_col != col:
                continue
            operator = f.get('operator')
            filter_value = f.get('value')
            old_match = self._value_matches_filter(old_val, operator, filter_value)
            new_match = self._value_matches_filter(new_val, operator, filter_value)
            if old_match != new_match:
                return True
            if old_match or new_match:
                return True
        other_filters = [f for f in filters if f.get('column') != col]
        if other_filters and self._row_matches_filters(row_data, other_filters):
            return any(f.get('column') == col for f in filters) or len(filters) == 0
        return False

    # ============================================================
    #  向后兼容接口 + 缓存操作接口
    # ============================================================

    def refresh_all_charts_for_dataset(self, dataset_id: str) -> int:
        """
        向后兼容接口：强制重算该数据集所有图表
        内部调用 incremental_update(force_all=True)
        返回刷新的图表数量
        """
        result = self.incremental_update(dataset_id, force_all=True)
        return len(result.get('affected_charts', []))

    def get_dag_performance(self) -> Dict[str, Any]:
        """获取整个DAG的性能统计"""
        return self.dag_manager.get_performance_stats()

    def get_cache_stats(self) -> Dict[str, Any]:
        """获取缓存统计信息"""
        return self.cache.get_stats()

    def clear_cache(self, node_type_prefix: str = '') -> int:
        """清空缓存（按节点类型前缀，空则清空全部）"""
        return self.cache.clear_namespace(node_type_prefix)

    @staticmethod
    def _value_matches_filter(value: Any, operator: str, filter_value: Any) -> bool:
        try:
            if value is None or (isinstance(value, float) and np.isnan(value)):
                return operator in ('isnull',)
            if operator == 'eq': return value == filter_value
            elif operator == 'neq': return value != filter_value
            elif operator == 'gt': return value > filter_value
            elif operator == 'gte': return value >= filter_value
            elif operator == 'lt': return value < filter_value
            elif operator == 'lte': return value <= filter_value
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
            elif operator == 'isnull': return False
            elif operator == 'notnull': return True
        except (TypeError, ValueError):
            return False
        return False

    @staticmethod
    def _row_matches_filters(
        row_data: Dict[str, Any],
        filters: List[Dict[str, Any]],
    ) -> bool:
        if not row_data:
            return False
        for f in filters:
            col = f.get('column')
            if col not in row_data:
                return False
            if not LineageService._value_matches_filter(
                row_data[col], f.get('operator'), f.get('value')
            ):
                return False
        return True
