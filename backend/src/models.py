"""
DAG数据血缘模型模块

定义数据血缘系统中的核心数据结构：
- Node: DAG节点，表示数据处理流程中的一个步骤
- DAGManager: 管理整个有向无环图的结构和节点关系
"""

import uuid
import networkx as nx
from typing import List, Dict, Any, Optional, Set
from dataclasses import dataclass, field, asdict


# 节点类型常量
NODE_TYPE_RAW_DATA = 'raw_data'
NODE_TYPE_FILTER = 'filter'
NODE_TYPE_GROUP_AGG = 'group_agg'
NODE_TYPE_SORT = 'sort'
NODE_TYPE_CHART = 'chart'

VALID_NODE_TYPES = {
    NODE_TYPE_RAW_DATA,
    NODE_TYPE_FILTER,
    NODE_TYPE_GROUP_AGG,
    NODE_TYPE_SORT,
    NODE_TYPE_CHART,
}


@dataclass
class Node:
    """
    DAG节点类，表示数据处理流程中的一个步骤

    Attributes:
        id: 节点唯一标识符
        type: 节点类型 (raw_data, filter, group_agg, sort, chart)
        parent_ids: 父节点ID列表（依赖的前置节点）
        operation: 节点执行的操作描述（用于展示和血缘追踪）
        data_hash: 该节点输出数据的哈希值，用于检测数据变更
        metadata: 附加元数据，存储具体的配置信息
        
        # 【新增】增量计算 + 列级血缘追踪
        version: 节点版本号（每次重算自增，前端可判断是否刷新）
        column_deps: 本节点直接依赖的输入列名集合（不包含继承自父节点的）
        column_outputs: 本节点产出的列名集合
        column_lineage: 输出列 -> 依赖的输入列 的映射（用于精细化血缘追踪）
        config_sig: 操作配置的签名哈希（筛选条件/分组配置等）
        dirty: 是否标记为脏数据（需要重算）
        last_calc_ms: 上次计算耗时（毫秒）
        recalc_count: 累计重算次数（性能观察用）
    """
    id: str
    type: str
    parent_ids: List[str] = field(default_factory=list)
    operation: str = ''
    data_hash: str = ''
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    # ---- 增量计算新字段 ----
    version: int = 1
    column_deps: Set[str] = field(default_factory=set)
    column_outputs: Set[str] = field(default_factory=set)
    column_lineage: Dict[str, Set[str]] = field(default_factory=dict)
    config_sig: str = ''
    dirty: bool = True
    last_calc_ms: float = 0.0
    recalc_count: int = 0

    def __post_init__(self):
        """初始化后校验节点类型"""
        if self.type not in VALID_NODE_TYPES:
            raise ValueError(
                f"Invalid node type: {self.type}. "
                f"Must be one of {VALID_NODE_TYPES}"
            )
        if not self.id:
            self.id = str(uuid.uuid4())
        # 确保set类型字段可序列化（JSON时转换）
        if isinstance(self.column_deps, list):
            self.column_deps = set(self.column_deps)
        if isinstance(self.column_outputs, list):
            self.column_outputs = set(self.column_outputs)
        if isinstance(self.column_lineage, dict):
            for k, v in list(self.column_lineage.items()):
                if isinstance(v, list):
                    self.column_lineage[k] = set(v)

    def depends_on_column(self, col_name: str) -> bool:
        """
        【列级血缘关键接口】判断节点是否直接依赖某列
        
        用于增量计算时的快速剪枝：
        - 如果修改的列不在 column_deps 中 → 该节点100%不受影响 → 跳过
        - 这比计算哈希再判断快几个数量级
        """
        return col_name in self.column_deps

    def mark_dirty(self):
        """标记节点为脏数据（需要重算）"""
        self.dirty = True

    def on_recalculated(self, new_hash: str, calc_ms: float):
        """节点重算完成后调用，更新状态"""
        self.data_hash = new_hash
        self.dirty = False
        self.version += 1
        self.recalc_count += 1
        self.last_calc_ms = calc_ms

    def to_dict(self) -> Dict[str, Any]:
        """将节点转换为字典格式（用于API序列化）"""
        data = asdict(self)
        # set -> list 以便 JSON 序列化
        data['column_deps'] = sorted(list(self.column_deps))
        data['column_outputs'] = sorted(list(self.column_outputs))
        data['column_lineage'] = {
            k: sorted(list(v)) for k, v in self.column_lineage.items()
        }
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Node':
        """从字典创建节点对象"""
        node = cls(
            id=data.get('id', str(uuid.uuid4())),
            type=data['type'],
            parent_ids=data.get('parent_ids', []),
            operation=data.get('operation', ''),
            data_hash=data.get('data_hash', ''),
            metadata=data.get('metadata', {}),
            version=data.get('version', 1),
            column_deps=set(data.get('column_deps', [])),
            column_outputs=set(data.get('column_outputs', [])),
            column_lineage={
                k: set(v) for k, v in data.get('column_lineage', {}).items()
            },
            config_sig=data.get('config_sig', ''),
            dirty=data.get('dirty', True),
            last_calc_ms=data.get('last_calc_ms', 0.0),
            recalc_count=data.get('recalc_count', 0),
        )
        return node


class DAGManager:
    """
    DAG图管理器，负责管理节点和边的创建、查询、遍历

    使用 networkx 库维护有向无环图结构，支持：
    - 节点的增删改查
    - 边的管理（依赖关系）
    - 拓扑排序遍历
    - 血缘路径追踪
    """

    def __init__(self):
        """初始化空的DAG图"""
        self._graph = nx.DiGraph()
        self._nodes: Dict[str, Node] = {}

    def add_node(self, node: Node) -> str:
        """
        添加节点到DAG图

        Args:
            node: 要添加的节点对象

        Returns:
            节点ID

        Raises:
            ValueError: 如果添加边后形成环
        """
        self._nodes[node.id] = node
        self._graph.add_node(node.id, **node.to_dict())

        # 添加与父节点的边
        for parent_id in node.parent_ids:
            if parent_id in self._nodes:
                self._graph.add_edge(parent_id, node.id)

        # 检查是否形成环
        if not nx.is_directed_acyclic_graph(self._graph):
            # 回滚操作
            self._graph.remove_node(node.id)
            del self._nodes[node.id]
            raise ValueError(
                f"Cannot add node {node.id}: would create a cycle in the DAG"
            )

        return node.id

    def remove_node(self, node_id: str) -> bool:
        """
        从DAG图中移除节点

        Args:
            node_id: 要移除的节点ID

        Returns:
            是否成功移除
        """
        if node_id not in self._nodes:
            return False

        # 更新所有子节点的parent_ids
        children = self.get_children(node_id)
        for child_id in children:
            if child_id in self._nodes:
                self._nodes[child_id].parent_ids = [
                    pid for pid in self._nodes[child_id].parent_ids
                    if pid != node_id
                ]

        self._graph.remove_node(node_id)
        del self._nodes[node_id]
        return True

    def get_node(self, node_id: str) -> Optional[Node]:
        """
        根据ID获取节点

        Args:
            node_id: 节点ID

        Returns:
            节点对象，不存在则返回None
        """
        return self._nodes.get(node_id)

    def update_node(self, node_id: str, **kwargs) -> Optional[Node]:
        """
        更新节点属性

        Args:
            node_id: 节点ID
            **kwargs: 要更新的属性键值对

        Returns:
            更新后的节点对象
        """
        node = self._nodes.get(node_id)
        if not node:
            return None

        for key, value in kwargs.items():
            if hasattr(node, key):
                setattr(node, key, value)

        # 更新图中的节点属性
        self._graph.nodes[node_id].update(node.to_dict())
        return node

    def get_children(self, node_id: str) -> List[str]:
        """
        获取节点的所有子节点ID（直接依赖该节点的节点）

        Args:
            node_id: 节点ID

        Returns:
            子节点ID列表
        """
        if node_id not in self._graph:
            return []
        return list(self._graph.successors(node_id))

    def get_parents(self, node_id: str) -> List[str]:
        """
        获取节点的所有父节点ID（该节点依赖的节点）

        Args:
            node_id: 节点ID

        Returns:
            父节点ID列表
        """
        if node_id not in self._graph:
            return []
        return list(self._graph.predecessors(node_id))

    def get_all_descendants(self, node_id: str) -> Set[str]:
        """
        获取节点的所有后代节点（包括间接依赖）

        Args:
            node_id: 节点ID

        Returns:
            后代节点ID集合
        """
        if node_id not in self._graph:
            return set()
        return set(nx.descendants(self._graph, node_id))

    def get_all_ancestors(self, node_id: str) -> Set[str]:
        """
        获取节点的所有祖先节点（包括间接依赖）

        Args:
            node_id: 节点ID

        Returns:
            祖先节点ID集合
        """
        if node_id not in self._graph:
            return set()
        return set(nx.ancestors(self._graph, node_id))

    def get_lineage_path(self, node_id: str) -> List[Node]:
        """
        获取从原始数据到目标节点的完整血缘路径

        Args:
            node_id: 目标节点ID

        Returns:
            按拓扑顺序排列的节点列表（从数据源到目标）
        """
        ancestors = self.get_all_ancestors(node_id)
        path_ids = ancestors | {node_id}

        # 获取子图并按拓扑排序
        subgraph = self._graph.subgraph(path_ids)
        sorted_ids = list(nx.topological_sort(subgraph))

        return [self._nodes[nid] for nid in sorted_ids if nid in self._nodes]

    def get_nodes_by_type(self, node_type: str) -> List[Node]:
        """
        按类型获取所有节点

        Args:
            node_type: 节点类型

        Returns:
            该类型的所有节点列表
        """
        return [
            node for node in self._nodes.values()
            if node.type == node_type
        ]

    def get_all_nodes(self) -> List[Node]:
        """
        获取所有节点

        Returns:
            所有节点列表
        """
        return list(self._nodes.values())

    def get_all_edges(self) -> List[Dict[str, str]]:
        """
        获取所有边（依赖关系）

        Returns:
            边列表，每条边为 {'source': 父节点ID, 'target': 子节点ID}
        """
        return [
            {'source': u, 'target': v}
            for u, v in self._graph.edges()
        ]

    def to_dict(self) -> Dict[str, Any]:
        """
        将整个DAG转换为字典格式（用于API序列化）

        Returns:
            包含nodes和edges的字典
        """
        return {
            'nodes': [node.to_dict() for node in self._nodes.values()],
            'edges': self.get_all_edges(),
        }

    def topological_sort(self) -> List[Node]:
        """
        对DAG进行拓扑排序

        Returns:
            按拓扑顺序排列的节点列表
        """
        sorted_ids = list(nx.topological_sort(self._graph))
        return [self._nodes[nid] for nid in sorted_ids if nid in self._nodes]

    # ============================================================
    #  【新增】增量计算辅助方法
    # ============================================================

    def get_subgraph_topological_order(self, node_ids: Set[str]) -> List[Node]:
        """
        获取指定节点集合组成的子图的拓扑排序
        
        增量计算核心：从DAG中挑出"可能受影响的节点集合"，只对它们拓扑排序并计算，
        而不是遍历整个DAG。
        
        Args:
            node_ids: 要包含在子图中的节点ID集合
            
        Returns:
            按拓扑顺序排列的节点列表
        """
        if not node_ids:
            return []
        existing_ids = node_ids & set(self._nodes.keys())
        if not existing_ids:
            return []
        subgraph = self._graph.subgraph(existing_ids)
        try:
            sorted_ids = list(nx.topological_sort(subgraph))
        except nx.NetworkXUnfeasible:
            # 子图若因边界原因有环，回退为按父依赖数排序
            sorted_ids = sorted(existing_ids, key=lambda nid: len(self.get_parents(nid)))
        return [self._nodes[nid] for nid in sorted_ids if nid in self._nodes]

    def get_nodes_depending_on_column(self, col_name: str) -> List[Node]:
        """
        【列级血缘快速剪枝】找出所有"直接依赖"该列的节点
        
        这是增量计算的第一层快速过滤：
        - 修改了列 C → 先调用本方法 → 只得到直接依赖 C 的节点
        - 然后再求这些节点的后代，作为"候选受影响集合"
        - 其他节点100%确定不受影响，直接排除
        
        复杂度：O(N)，N是节点总数（通常非常小，图表数级）
        """
        result = []
        for node in self._nodes.values():
            if node.depends_on_column(col_name):
                result.append(node)
        return result

    def get_affected_subgraph_by_columns(
        self,
        raw_node_id: str,
        changed_columns: Set[str],
    ) -> Set[str]:
        """
        【列级血缘 → 子图提取】核心算法
        
        给定原始数据节点ID + 发生变更的列集合，
        快速推导出"需要重算的节点ID集合"（受影响子图）。
        
        算法步骤（超高效，通常μs级）：
        1. 对每个变更列，找出所有直接依赖该列的节点（column_deps匹配）
        2. 合并这些节点的所有后代（传递依赖）
        3. 加上 raw_node 本身 → 结果就是整个受影响子图
        
        复杂度：O(N_nodes + N_edges)，通常节点数<100，即时完成。
        
        Args:
            raw_node_id: 原始数据节点ID
            changed_columns: 发生变更的列名集合（通常是单元素集合）
            
        Returns:
            需要重算的节点ID集合
        """
        if not changed_columns:
            return set()
        
        affected: Set[str] = {raw_node_id}
        
        # 1) 找所有直接依赖变更列的节点
        direct_hits: Set[str] = set()
        for col in changed_columns:
            for n in self.get_nodes_depending_on_column(col):
                direct_hits.add(n.id)
        
        # 2) 加上这些节点的所有后代
        for nid in direct_hits:
            affected.add(nid)
            affected |= self.get_all_descendants(nid)
        
        # 3) 过滤：确保只包含确实在DAG中的节点
        affected &= set(self._nodes.keys())
        return affected

    def mark_nodes_dirty(self, node_ids: Set[str]) -> int:
        """
        将指定节点批量标记为脏数据（需要重算）
        
        Returns:
            实际标记为脏的节点数量（原本就是脏的不计入）
        """
        count = 0
        for nid in node_ids:
            node = self._nodes.get(nid)
            if node and not node.dirty:
                node.mark_dirty()
                count += 1
        return count

    def get_performance_stats(self) -> Dict[str, Any]:
        """
        获取整个DAG的性能统计（用于前端展示/调优）
        
        Returns:
            各类节点的计算耗时、重算次数、脏数据数量等
        """
        total_calc_ms = 0.0
        total_recalcs = 0
        dirty_count = 0
        by_type_stats: Dict[str, Dict[str, Any]] = {}
        
        for node in self._nodes.values():
            total_calc_ms += node.last_calc_ms
            total_recalcs += node.recalc_count
            if node.dirty:
                dirty_count += 1
            
            if node.type not in by_type_stats:
                by_type_stats[node.type] = {
                    'count': 0, 'total_calc_ms': 0.0, 'avg_calc_ms': 0.0,
                    'total_recalcs': 0, 'dirty': 0
                }
            s = by_type_stats[node.type]
            s['count'] += 1
            s['total_calc_ms'] += node.last_calc_ms
            s['total_recalcs'] += node.recalc_count
            if node.dirty:
                s['dirty'] += 1
        
        # 算平均值
        for t, s in by_type_stats.items():
            if s['total_recalcs'] > 0:
                s['avg_calc_ms'] = round(s['total_calc_ms'] / max(1, s['count']), 3)
            s['total_calc_ms'] = round(s['total_calc_ms'], 3)
        
        return {
            'total_nodes': len(self._nodes),
            'total_edges': self._graph.number_of_edges(),
            'dirty_nodes': dirty_count,
            'cumulative_calc_ms': round(total_calc_ms, 3),
            'cumulative_recalcs': total_recalcs,
            'avg_calc_ms_per_node': round(total_calc_ms / max(1, len(self._nodes)), 3),
            'by_type': by_type_stats,
        }

    def propagate_hash_change(
        self,
        start_node_id: str,
    ) -> List[str]:
        """
        哈希变化向下传播：更新 start_node 的 data_hash 后，
        沿着边递归，把所有后代标记为 dirty。
        
        Returns:
            被标记为 dirty 的节点ID列表
        """
        descendants = self.get_all_descendants(start_node_id)
        all_ids = descendants | {start_node_id}
        newly_dirty = []
        for nid in all_ids:
            node = self._nodes.get(nid)
            if node and not node.dirty:
                node.mark_dirty()
                newly_dirty.append(nid)
        return newly_dirty
