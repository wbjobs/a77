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
    """
    id: str
    type: str
    parent_ids: List[str] = field(default_factory=list)
    operation: str = ''
    data_hash: str = ''
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        """初始化后校验节点类型"""
        if self.type not in VALID_NODE_TYPES:
            raise ValueError(
                f"Invalid node type: {self.type}. "
                f"Must be one of {VALID_NODE_TYPES}"
            )
        if not self.id:
            self.id = str(uuid.uuid4())

    def to_dict(self) -> Dict[str, Any]:
        """将节点转换为字典格式（用于API序列化）"""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Node':
        """从字典创建节点对象"""
        return cls(
            id=data.get('id', str(uuid.uuid4())),
            type=data['type'],
            parent_ids=data.get('parent_ids', []),
            operation=data.get('operation', ''),
            data_hash=data.get('data_hash', ''),
            metadata=data.get('metadata', {}),
        )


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
