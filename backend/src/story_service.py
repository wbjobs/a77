"""
故事线（Story）服务模块

故事线 = 画布 + 多个节点（图表/文本/图片） + 连线（箭头 + 联动筛选）
用户可以拖拽布局，点击节点触发联动筛选，导出PDF报告。
"""
import uuid
import time
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass, field, asdict


# ============================================================
#  数据模型
# ============================================================

STORY_NODE_TYPE_CHART = 'chart'
STORY_NODE_TYPE_TEXT = 'text'
STORY_NODE_TYPE_IMAGE = 'image'

VALID_STORY_NODE_TYPES = {
    STORY_NODE_TYPE_CHART,
    STORY_NODE_TYPE_TEXT,
    STORY_NODE_TYPE_IMAGE,
}


@dataclass
class StoryNodePosition:
    """画布上的节点位置"""
    x: float = 0.0
    y: float = 0.0


@dataclass
class StoryNodeSize:
    """节点尺寸"""
    width: float = 320.0
    height: float = 240.0


@dataclass
class StoryNode:
    """
    故事线画布节点

    类型:
    - chart: 引用已有的图表节点（chart_id）
    - text: 文本/标题节点（content 富文本或纯文本）
    - image: 图片节点（image_url 或 base64）
    """
    id: str
    story_id: str
    node_type: str  # chart | text | image
    position: StoryNodePosition = field(default_factory=StoryNodePosition)
    size: StoryNodeSize = field(default_factory=StoryNodeSize)
    z_index: int = 1
    label: str = ''

    # ---- chart 类型特有 ----
    chart_id: Optional[str] = None
    # chart节点的「联动筛选」：点击此节点时，对哪些连线的目标图表应用筛选
    linked_filters: List[Dict[str, Any]] = field(default_factory=list)

    # ---- text 类型特有 ----
    content: str = ''
    font_size: int = 14
    font_weight: str = 'normal'
    text_color: str = '#333333'
    background_color: str = 'transparent'

    # ---- image 类型特有 ----
    image_url: str = ''
    image_fit: str = 'cover'  # cover | contain | fill

    # ---- 通用样式 ----
    style: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def __post_init__(self):
        if not self.id:
            self.id = str(uuid.uuid4())
        if self.node_type not in VALID_STORY_NODE_TYPES:
            raise ValueError(f"Invalid story node type: {self.node_type}")

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d['position'] = asdict(self.position) if isinstance(self.position, StoryNodePosition) else self.position
        d['size'] = asdict(self.size) if isinstance(self.size, StoryNodeSize) else self.size
        return d


@dataclass
class StoryEdge:
    """
    故事线连线（节点→节点的箭头）

    联动筛选:
    当 source 节点被点击/激活时，对 target 图表节点应用 filters
    """
    id: str
    story_id: str
    source: str  # source node id
    target: str  # target node id

    # ---- 连线样式 ----
    label: str = ''
    animated: bool = False
    color: str = '#1890ff'
    stroke_width: int = 2
    line_type: str = 'bezier'  # bezier | straight | step

    # ---- 联动筛选配置 (核心功能) ----
    # 激活此连线时，对 target 图表追加的筛选条件
    filters: List[Dict[str, Any]] = field(default_factory=list)
    # 筛选模式：append(追加到原有筛选) | replace(替换全部筛选)
    filter_mode: str = 'append'

    style: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def __post_init__(self):
        if not self.id:
            self.id = str(uuid.uuid4())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Story:
    """
    故事线（画布）
    一个故事线 = 一张画布 + N个节点 + M条连线 + 画布配置
    """
    id: str
    title: str = '未命名故事线'
    description: str = ''
    dataset_id: str = ''  # 关联的数据集

    # 画布配置
    canvas_config: Dict[str, Any] = field(default_factory=lambda: {
        'background': '#f5f7fa',
        'grid': True,
        'gridSize': 20,
        'zoom': 1.0,
        'pan_x': 0,
        'pan_y': 0,
    })

    # 节点 & 连线
    nodes: List[StoryNode] = field(default_factory=list)
    edges: List[StoryEdge] = field(default_factory=list)

    # 元数据
    thumbnail_url: str = ''
    tags: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def __post_init__(self):
        if not self.id:
            self.id = str(uuid.uuid4())

    def to_dict(self) -> Dict[str, Any]:
        return {
            'id': self.id,
            'title': self.title,
            'description': self.description,
            'dataset_id': self.dataset_id,
            'canvas_config': self.canvas_config,
            'nodes': [n.to_dict() for n in self.nodes],
            'edges': [e.to_dict() for e in self.edges],
            'thumbnail_url': self.thumbnail_url,
            'tags': self.tags,
            'metadata': self.metadata,
            'created_at': self.created_at,
            'updated_at': self.updated_at,
            'node_count': len(self.nodes),
            'edge_count': len(self.edges),
        }

    # ---- 节点操作 ----
    def get_node(self, node_id: str) -> Optional[StoryNode]:
        for n in self.nodes:
            if n.id == node_id:
                return n
        return None

    def add_node(self, node: StoryNode) -> StoryNode:
        node.story_id = self.id
        self.nodes.append(node)
        self.updated_at = time.time()
        return node

    def update_node(self, node_id: str, data: Dict[str, Any]) -> Optional[StoryNode]:
        node = self.get_node(node_id)
        if not node:
            return None
        for k, v in data.items():
            if hasattr(node, k) and k not in ('id', 'story_id', 'created_at'):
                if k == 'position' and isinstance(v, dict):
                    node.position = StoryNodePosition(**v)
                elif k == 'size' and isinstance(v, dict):
                    node.size = StoryNodeSize(**v)
                else:
                    setattr(node, k, v)
        node.updated_at = time.time()
        self.updated_at = time.time()
        return node

    def delete_node(self, node_id: str) -> bool:
        before = len(self.nodes)
        self.nodes = [n for n in self.nodes if n.id != node_id]
        # 关联的连线也要删
        self.edges = [e for e in self.edges if e.source != node_id and e.target != node_id]
        self.updated_at = time.time()
        return len(self.nodes) < before

    # ---- 连线操作 ----
    def get_edge(self, edge_id: str) -> Optional[StoryEdge]:
        for e in self.edges:
            if e.id == edge_id:
                return e
        return None

    def add_edge(self, edge: StoryEdge) -> StoryEdge:
        edge.story_id = self.id
        self.edges.append(edge)
        self.updated_at = time.time()
        return edge

    def update_edge(self, edge_id: str, data: Dict[str, Any]) -> Optional[StoryEdge]:
        edge = self.get_edge(edge_id)
        if not edge:
            return None
        for k, v in data.items():
            if hasattr(edge, k) and k not in ('id', 'story_id', 'created_at'):
                setattr(edge, k, v)
        edge.updated_at = time.time()
        self.updated_at = time.time()
        return edge

    def delete_edge(self, edge_id: str) -> bool:
        before = len(self.edges)
        self.edges = [e for e in self.edges if e.id != edge_id]
        self.updated_at = time.time()
        return len(self.edges) < before

    # ---- 联动筛选：根据触发节点，计算各图表的筛选条件 ----
    def compute_linked_filters(self, trigger_node_id: str) -> Dict[str, List[Dict[str, Any]]]:
        """
        当 trigger_node_id 被激活时，计算每个target图表应应用的筛选条件

        Returns:
            { chart_node_id: [filter1, filter2, ...] }
        """
        result: Dict[str, List[Dict[str, Any]]] = {}
        for edge in self.edges:
            if edge.source == trigger_node_id and edge.filters:
                target_node = self.get_node(edge.target)
                if not target_node or target_node.node_type != STORY_NODE_TYPE_CHART:
                    continue
                chart_nid = target_node.id
                if chart_nid not in result:
                    result[chart_nid] = []
                if edge.filter_mode == 'append':
                    result[chart_nid].extend(edge.filters)
                else:  # replace
                    result[chart_nid] = list(edge.filters)
        return result


# ============================================================
#  故事线管理器
# ============================================================

class StoryManager:
    """故事线 CRUD 管理（内存实现，后续可接数据库）"""

    def __init__(self):
        self._stories: Dict[str, Story] = {}

    # ---- CRUD ----
    def create_story(self, title: str, dataset_id: str = '', description: str = '') -> Story:
        sid = str(uuid.uuid4())
        story = Story(
            id=sid,
            title=title or '未命名故事线',
            dataset_id=dataset_id,
            description=description,
        )
        self._stories[sid] = story
        return story

    def get_story(self, story_id: str) -> Optional[Story]:
        return self._stories.get(story_id)

    def update_story(self, story_id: str, data: Dict[str, Any]) -> Optional[Story]:
        story = self.get_story(story_id)
        if not story:
            return None
        for k, v in data.items():
            if hasattr(story, k) and k not in ('id', 'created_at'):
                setattr(story, k, v)
        story.updated_at = time.time()
        return story

    def delete_story(self, story_id: str) -> bool:
        if story_id in self._stories:
            del self._stories[story_id]
            return True
        return False

    def list_stories(self, dataset_id: str = '') -> List[Story]:
        stories = list(self._stories.values())
        if dataset_id:
            stories = [s for s in stories if s.dataset_id == dataset_id]
        stories.sort(key=lambda s: s.updated_at, reverse=True)
        return stories

    # ---- 节点批量更新（拖拽保存用）----
    def batch_update_nodes(self, story_id: str, node_data_list: List[Dict[str, Any]]) -> int:
        story = self.get_story(story_id)
        if not story:
            return 0
        count = 0
        for nd in node_data_list:
            nid = nd.get('id')
            if not nid:
                continue
            if self.update_node(story_id, nid, nd):
                count += 1
        return count

    # ---- 快捷方法转发 ----
    def add_node(self, story_id: str, node_data: Dict[str, Any]) -> Optional[StoryNode]:
        story = self.get_story(story_id)
        if not story:
            return None
        pos = StoryNodePosition(**node_data.get('position', {})) if node_data.get('position') else StoryNodePosition()
        size = StoryNodeSize(**node_data.get('size', {})) if node_data.get('size') else StoryNodeSize()
        node = StoryNode(
            id=node_data.get('id', ''),
            story_id=story_id,
            node_type=node_data.get('node_type', 'text'),
            position=pos,
            size=size,
            z_index=node_data.get('z_index', 1),
            label=node_data.get('label', ''),
            chart_id=node_data.get('chart_id'),
            content=node_data.get('content', ''),
            font_size=node_data.get('font_size', 14),
            font_weight=node_data.get('font_weight', 'normal'),
            text_color=node_data.get('text_color', '#333333'),
            background_color=node_data.get('background_color', 'transparent'),
            image_url=node_data.get('image_url', ''),
            image_fit=node_data.get('image_fit', 'cover'),
            style=node_data.get('style', {}),
            metadata=node_data.get('metadata', {}),
        )
        return story.add_node(node)

    def update_node(self, story_id: str, node_id: str, data: Dict[str, Any]) -> Optional[StoryNode]:
        story = self.get_story(story_id)
        if not story:
            return None
        return story.update_node(node_id, data)

    def delete_node(self, story_id: str, node_id: str) -> bool:
        story = self.get_story(story_id)
        if not story:
            return False
        return story.delete_node(node_id)

    def add_edge(self, story_id: str, edge_data: Dict[str, Any]) -> Optional[StoryEdge]:
        story = self.get_story(story_id)
        if not story:
            return None
        edge = StoryEdge(
            id=edge_data.get('id', ''),
            story_id=story_id,
            source=edge_data.get('source', ''),
            target=edge_data.get('target', ''),
            label=edge_data.get('label', ''),
            animated=edge_data.get('animated', False),
            color=edge_data.get('color', '#1890ff'),
            stroke_width=edge_data.get('stroke_width', 2),
            line_type=edge_data.get('line_type', 'bezier'),
            filters=edge_data.get('filters', []),
            filter_mode=edge_data.get('filter_mode', 'append'),
            style=edge_data.get('style', {}),
            metadata=edge_data.get('metadata', {}),
        )
        return story.add_edge(edge)

    def update_edge(self, story_id: str, edge_id: str, data: Dict[str, Any]) -> Optional[StoryEdge]:
        story = self.get_story(story_id)
        if not story:
            return None
        return story.update_edge(edge_id, data)

    def delete_edge(self, story_id: str, edge_id: str) -> bool:
        story = self.get_story(story_id)
        if not story:
            return False
        return story.delete_edge(edge_id)

    # ---- 联动筛选 ----
    def compute_linked_filters(self, story_id: str, trigger_node_id: str) -> Dict[str, Any]:
        """
        计算触发节点激活后，各目标图表的筛选条件

        Returns:
            {
                "targets": [
                    {
                        "node_id": "xxx",
                        "chart_id": "chart_xxx",
                        "filters": [...],
                        "filter_mode": "append"
                    },
                    ...
                ]
            }
        """
        story = self.get_story(story_id)
        if not story:
            return {'targets': []}

        # 按 target 聚合 filters
        targets_map: Dict[str, Dict[str, Any]] = {}  # node_id -> {chart_id, filters, modes}

        for edge in story.edges:
            if edge.source != trigger_node_id or not edge.filters:
                continue
            target_node = story.get_node(edge.target)
            if not target_node or target_node.node_type != STORY_NODE_TYPE_CHART:
                continue

            if target_node.id not in targets_map:
                targets_map[target_node.id] = {
                    'node_id': target_node.id,
                    'chart_id': target_node.chart_id,
                    'filters': [],
                    'filter_modes': [],
                }
            targets_map[target_node.id]['filters'].extend(edge.filters)
            targets_map[target_node.id]['filter_modes'].append(edge.filter_mode)

        # 对每个 target，决定最终 filter_mode (有 replace 就用 replace)
        targets = []
        for t in targets_map.values():
            modes = t.pop('filter_modes')
            t['filter_mode'] = 'replace' if 'replace' in modes else 'append'
            targets.append(t)

        return {
            'trigger_node_id': trigger_node_id,
            'target_count': len(targets),
            'targets': targets,
        }
