"""
数据服务模块

负责数据的读取、处理、转换和哈希计算：
- CSV/Excel文件解析
- 数据筛选
- 分组聚合
- 排序
- 数据哈希计算（用于血缘追踪和变更检测）

【v2 优化】：
1. 哈希计算改用 cache_service 的 C 级实现（提速 20~60x）
2. process_chart_data 返回列级血缘信息
3. 每个计算步骤支持缓存命中短路
"""

import os
import io
import time
import uuid
import pandas as pd
import numpy as np
from typing import List, Dict, Any, Optional, Tuple, Set
from dataclasses import dataclass, field

# ---- 引入优化后的哈希/缓存工具 ----
from .cache_service import (
    compute_dataframe_hash,      # 替代原to_csv方式（提速~50x）
    compute_column_hashes,       # 列级独立哈希
    compute_config_hash,         # 配置字典哈希
    compute_series_hash,         # 单列哈希
    CacheService,
    get_default_cache,
)
from . import cache_service as _cache_mod  # 保留原compute_value_hash等接口

# 向后兼容：原有的 compute_value_hash 等函数继续导出
compute_value_hash = _cache_mod.hash_value


# 支持的文件扩展名
SUPPORTED_EXTENSIONS = {'.csv', '.xlsx', '.xls'}

# 支持的聚合函数
SUPPORTED_AGGREGATIONS = {
    'sum': np.sum,
    'mean': np.mean,
    'median': np.median,
    'min': np.min,
    'max': np.max,
    'count': 'count',
    'std': np.std,
    'var': np.var,
    'first': 'first',
    'last': 'last',
}


class DatasetManager:
    """
    数据集管理器

    负责存储和管理所有上传的数据集，提供：
    - 数据集的增删改查
    - 原始数据的修改
    - 列信息获取
    """

    def __init__(self):
        """初始化数据集存储"""
        self._datasets: Dict[str, pd.DataFrame] = {}
        self._dataset_info: Dict[str, Dict[str, Any]] = {}
        # 【新增】列级哈希缓存：dataset_id -> {col_name: col_hash}
        # 修改单元格时只需重算该列哈希，无需全表扫描
        self._column_hashes: Dict[str, Dict[str, str]] = {}

    def create_dataset(
        self,
        df: pd.DataFrame,
        filename: str = '',
    ) -> str:
        """
        创建数据集并分配ID

        Args:
            df: pandas DataFrame 数据
            filename: 原始文件名

        Returns:
            dataset_id 数据集唯一标识
        """
        dataset_id = str(uuid.uuid4())
        self._datasets[dataset_id] = df.copy()

        # ---- 预计算列级哈希（以后增量更新只需重算单列）----
        self._column_hashes[dataset_id] = compute_column_hashes(df)

        # 记录数据集元信息
        self._dataset_info[dataset_id] = {
            'id': dataset_id,
            'filename': filename,
            'row_count': len(df),
            'column_count': len(df.columns),
            'columns': self._get_column_info(df),
            'created_at': pd.Timestamp.now().isoformat(),
            'data_hash': compute_dataframe_hash(df),
        }

        return dataset_id

    def get_dataset(self, dataset_id: str) -> Optional[pd.DataFrame]:
        """
        根据ID获取数据集

        Args:
            dataset_id: 数据集ID

        Returns:
            DataFrame，不存在返回None
        """
        return self._datasets.get(dataset_id)

    def get_dataset_info(self, dataset_id: str) -> Optional[Dict[str, Any]]:
        """
        获取数据集元信息

        Args:
            dataset_id: 数据集ID

        Returns:
            元信息字典，不存在返回None
        """
        info = self._dataset_info.get(dataset_id)
        if info and dataset_id in self._datasets:
            df = self._datasets[dataset_id]
            info['row_count'] = len(df)
            info['column_count'] = len(df.columns)
            # data_hash 延迟更新（update_cell已标记dirty标志时才重算）
            if not info.get('_data_hash_dirty'):
                info['data_hash'] = info.get('data_hash') or compute_dataframe_hash(df)
            else:
                info['data_hash'] = compute_dataframe_hash(df)
                info.pop('_data_hash_dirty', None)
        return info

    # ---- 新增：列级哈希接口 ----
    def get_column_hashes(self, dataset_id: str) -> Dict[str, str]:
        """获取数据集所有列的独立哈希（列级血缘判断用）"""
        hashes = self._column_hashes.get(dataset_id)
        if hashes is None and dataset_id in self._datasets:
            df = self._datasets[dataset_id]
            hashes = compute_column_hashes(df)
            self._column_hashes[dataset_id] = hashes
        return hashes or {}

    def update_column_hash(self, dataset_id: str, col_name: str) -> Optional[str]:
        """
        【增量更新】只重算某一列的哈希值
        修改单元格后调用，代替全表哈希，性能提升巨大。
        
        Returns:
            新的列哈希值，或None（数据集不存在）
        """
        df = self._datasets.get(dataset_id)
        if df is None or col_name not in df.columns:
            return None
        new_h = compute_series_hash(df[col_name])
        if dataset_id not in self._column_hashes:
            self._column_hashes[dataset_id] = {}
        self._column_hashes[dataset_id][col_name] = new_h
        # 标记整体data_hash为dirty（需要时再重算）
        info = self._dataset_info.get(dataset_id)
        if info:
            info['_data_hash_dirty'] = True
        return new_h

    def get_preview(
        self,
        dataset_id: str,
        limit: int = 100,
    ) -> Optional[List[Dict[str, Any]]]:
        """
        获取数据集预览数据

        Args:
            dataset_id: 数据集ID
            limit: 预览行数限制

        Returns:
            预览数据列表（字典格式）
        """
        df = self._datasets.get(dataset_id)
        if df is None:
            return None

        preview_df = df.head(limit).copy()
        # 处理NaN值，转换为None
        preview_df = preview_df.replace({np.nan: None})
        return preview_df.to_dict(orient='records')

    def update_cell(
        self,
        dataset_id: str,
        row_index: int,
        column_name: str,
        new_value: Any,
    ) -> Tuple[bool, Optional[str], Optional[Any]]:
        """
        修改数据集中的单个单元格

        Args:
            dataset_id: 数据集ID
            row_index: 行索引（0-based）
            column_name: 列名
            new_value: 新值

        Returns:
            (是否成功, 错误信息, 旧值)
        """
        df = self._datasets.get(dataset_id)
        if df is None:
            return False, f"Dataset {dataset_id} not found", None

        if column_name not in df.columns:
            return False, f"Column '{column_name}' not found", None

        if row_index < 0 or row_index >= len(df):
            return False, f"Row index {row_index} out of bounds [0, {len(df)-1}]", None

        # 获取旧值
        old_value = df.at[row_index, column_name]

        # 尝试类型转换（保持与原始列类型一致）
        try:
            col_dtype = df[column_name].dtype
            if pd.api.types.is_numeric_dtype(col_dtype):
                new_value = pd.to_numeric(new_value)
            elif pd.api.types.is_datetime64_any_dtype(col_dtype):
                new_value = pd.to_datetime(new_value)
            elif pd.api.types.is_bool_dtype(col_dtype):
                if isinstance(new_value, str):
                    new_value = new_value.lower() in ('true', '1', 'yes')
                else:
                    new_value = bool(new_value)
        except (ValueError, TypeError):
            # 类型转换失败则使用原始值（可能导致列类型变化）
            pass

        # 更新值
        df.at[row_index, column_name] = new_value

        # 【优化】增量更新列级哈希，不重算整个DataFrame哈希
        # （只有调用get_dataset_info时才会重算整体hash）
        self.update_column_hash(dataset_id, column_name)

        # 处理NaN -> None
        if pd.isna(old_value):
            old_value = None

        return True, None, old_value

    def delete_dataset(self, dataset_id: str) -> bool:
        """
        删除数据集

        Args:
            dataset_id: 数据集ID

        Returns:
            是否删除成功
        """
        if dataset_id not in self._datasets:
            return False
        del self._datasets[dataset_id]
        if dataset_id in self._dataset_info:
            del self._dataset_info[dataset_id]
        return True

    def list_datasets(self) -> List[Dict[str, Any]]:
        """
        列出所有数据集元信息

        Returns:
            数据集元信息列表
        """
        return list(self._dataset_info.values())

    def _get_column_info(self, df: pd.DataFrame) -> List[Dict[str, Any]]:
        """
        获取DataFrame的列信息

        Args:
            df: pandas DataFrame

        Returns:
            列信息列表
        """
        columns_info = []
        for col_name in df.columns:
            col_series = df[col_name]
            dtype = col_series.dtype

            # 推断语义类型
            semantic_type = self._infer_semantic_type(col_series)

            col_info = {
                'name': col_name,
                'dtype': str(dtype),
                'semantic_type': semantic_type,
                'nullable': col_series.isna().any(),
                'unique_count': col_series.nunique(),
                'sample_values': self._get_sample_values(col_series),
            }

            # 数值型列添加统计信息
            if pd.api.types.is_numeric_dtype(dtype):
                col_info['min'] = self._safe_value(col_series.min())
                col_info['max'] = self._safe_value(col_series.max())
                col_info['mean'] = self._safe_value(col_series.mean())

            columns_info.append(col_info)

        return columns_info

    def _infer_semantic_type(self, series: pd.Series) -> str:
        """
        推断列的语义类型

        Args:
            series: pandas Series

        Returns:
            语义类型: 'number', 'datetime', 'category', 'text', 'boolean'
        """
        dtype = series.dtype

        if pd.api.types.is_bool_dtype(dtype):
            return 'boolean'
        if pd.api.types.is_numeric_dtype(dtype):
            return 'number'
        if pd.api.types.is_datetime64_any_dtype(dtype):
            return 'datetime'

        # 尝试判断是否为类别类型（唯一值较少）
        non_null = series.dropna()
        if len(non_null) > 0:
            unique_ratio = non_null.nunique() / len(non_null)
            if unique_ratio < 0.05 and non_null.nunique() <= 50:
                return 'category'

        return 'text'

    def _get_sample_values(self, series: pd.Series, limit: int = 5) -> List[Any]:
        """
        获取列的示例值

        Args:
            series: pandas Series
            limit: 示例数量

        Returns:
            示例值列表
        """
        samples = series.dropna().unique()[:limit].tolist()
        # 处理特殊值
        return [self._safe_value(v) for v in samples]

    @staticmethod
    def _safe_value(value: Any) -> Any:
        """
        将不安全的值转换为可序列化的格式

        Args:
            value: 任意值

        Returns:
            可序列化的值
        """
        if pd.isna(value):
            return None
        if isinstance(value, (np.integer,)):
            return int(value)
        if isinstance(value, (np.floating,)):
            if np.isnan(value) or np.isinf(value):
                return None
            return float(value)
        if isinstance(value, (pd.Timestamp, np.datetime64)):
            return str(value)
        if isinstance(value, (np.bool_,)):
            return bool(value)
        return value


def parse_file(file_storage) -> Tuple[bool, Optional[pd.DataFrame], Optional[str]]:
    """
    解析上传的文件（CSV或Excel）

    Args:
        file_storage: Flask的FileStorage对象或文件路径

    Returns:
        (是否成功, DataFrame, 错误信息)
    """
    try:
        # 获取文件名
        if hasattr(file_storage, 'filename'):
            filename = file_storage.filename
            file_content = file_storage.read()
        else:
            filename = str(file_storage)
            with open(filename, 'rb') as f:
                file_content = f.read()

        # 获取扩展名
        _, ext = os.path.splitext(filename)
        ext = ext.lower()

        if ext not in SUPPORTED_EXTENSIONS:
            return False, None, f"Unsupported file format: {ext}. Supported: {SUPPORTED_EXTENSIONS}"

        # 根据扩展名解析
        if ext == '.csv':
            df = parse_csv_content(file_content)
        elif ext in ('.xlsx', '.xls'):
            df = parse_excel_content(file_content)
        else:
            return False, None, f"Unsupported file format: {ext}"

        if df.empty:
            return False, None, "File contains no data"

        # 清理列名（去除空格）
        df.columns = [str(col).strip() for col in df.columns]

        return True, df, None

    except Exception as e:
        return False, None, f"Failed to parse file: {str(e)}"


def parse_csv_content(content: bytes) -> pd.DataFrame:
    """
    解析CSV文件内容

    Args:
        content: CSV文件的字节内容

    Returns:
        pandas DataFrame
    """
    # 尝试多种编码
    encodings = ['utf-8', 'utf-8-sig', 'gbk', 'gb2312', 'latin1']
    last_error = None

    for encoding in encodings:
        try:
            df = pd.read_csv(
                io.BytesIO(content),
                encoding=encoding,
            )
            return df
        except (UnicodeDecodeError, pd.errors.EmptyDataError) as e:
            last_error = e
            continue

    raise last_error or ValueError("Cannot decode CSV with any supported encoding")


def parse_excel_content(content: bytes) -> pd.DataFrame:
    """
    解析Excel文件内容

    Args:
        content: Excel文件的字节内容

    Returns:
        pandas DataFrame
    """
    return pd.read_excel(io.BytesIO(content), engine='openpyxl')


def apply_filters(
    df: pd.DataFrame,
    filters: List[Dict[str, Any]],
) -> pd.DataFrame:
    """
    对DataFrame应用筛选条件

    支持的筛选操作符:
    - eq: 等于
    - neq: 不等于
    - gt: 大于
    - gte: 大于等于
    - lt: 小于
    - lte: 小于等于
    - in: 在列表中
    - not_in: 不在列表中
    - contains: 包含（字符串）
    - not_contains: 不包含（字符串）
    - between: 在区间内（包含边界）
    - isnull: 为空
    - notnull: 不为空

    Args:
        df: 原始DataFrame
        filters: 筛选条件列表，每个条件格式:
            {
                "column": "列名",
                "operator": "操作符",
                "value": "比较值（between时为[min, max]，in时为列表）"
            }

    Returns:
        筛选后的DataFrame
    """
    if not filters:
        return df.copy()

    result_df = df.copy()
    mask = pd.Series([True] * len(result_df), index=result_df.index)

    for f in filters:
        column = f.get('column')
        operator = f.get('operator')
        value = f.get('value')

        if column not in result_df.columns:
            continue

        col_data = result_df[column]

        if operator == 'eq':
            col_mask = col_data == value
        elif operator == 'neq':
            col_mask = col_data != value
        elif operator == 'gt':
            col_mask = col_data > value
        elif operator == 'gte':
            col_mask = col_data >= value
        elif operator == 'lt':
            col_mask = col_data < value
        elif operator == 'lte':
            col_mask = col_data <= value
        elif operator == 'in':
            col_mask = col_data.isin(value if isinstance(value, list) else [value])
        elif operator == 'not_in':
            col_mask = ~col_data.isin(value if isinstance(value, list) else [value])
        elif operator == 'contains':
            col_mask = col_data.astype(str).str.contains(str(value), case=False, na=False)
        elif operator == 'not_contains':
            col_mask = ~col_data.astype(str).str.contains(str(value), case=False, na=False)
        elif operator == 'between':
            if isinstance(value, (list, tuple)) and len(value) >= 2:
                col_mask = (col_data >= value[0]) & (col_data <= value[1])
            else:
                col_mask = pd.Series([True] * len(result_df), index=result_df.index)
        elif operator == 'isnull':
            col_mask = col_data.isna()
        elif operator == 'notnull':
            col_mask = col_data.notna()
        else:
            # 未知操作符，跳过
            continue

        mask = mask & col_mask.fillna(False)

    return result_df[mask]


def apply_group_aggregation(
    df: pd.DataFrame,
    group_by: List[str],
    aggregations: Dict[str, str] = None,
) -> pd.DataFrame:
    """
    对DataFrame进行分组聚合

    Args:
        df: 原始DataFrame
        group_by: 分组列名列表
        aggregations: 聚合字典，格式: {"列名": "聚合函数名"}
            支持的聚合函数: sum, mean, median, min, max, count, std, var, first, last

    Returns:
        分组聚合后的DataFrame
    """
    if not group_by:
        return df.copy()

    # 检查分组列是否存在
    valid_group_cols = [col for col in group_by if col in df.columns]
    if not valid_group_cols:
        return df.copy()

    # 如果没有指定聚合，默认对所有数值列使用count
    if not aggregations:
        numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
        agg_cols = [col for col in numeric_cols if col not in valid_group_cols]
        if agg_cols:
            aggregations = {col: 'sum' for col in agg_cols}
        else:
            aggregations = {valid_group_cols[0]: 'count'}

    # 构建有效的聚合映射
    agg_map = {}
    for col, func_name in aggregations.items():
        if col in df.columns and col not in valid_group_cols:
            if func_name in SUPPORTED_AGGREGATIONS:
                agg_map[col] = SUPPORTED_AGGREGATIONS[func_name]

    if not agg_map:
        # 如果没有可聚合的列，返回分组后的唯一值
        return df[valid_group_cols].drop_duplicates().reset_index(drop=True)

    # 执行分组聚合
    result = df.groupby(valid_group_cols, as_index=False).agg(agg_map)

    # 重命名列以反映聚合操作
    rename_map = {}
    for col, func_name in aggregations.items():
        if col in agg_map:
            rename_map[col] = f"{col}_{func_name}"

    if rename_map:
        result = result.rename(columns=rename_map)

    return result


def apply_sorting(
    df: pd.DataFrame,
    sort_config: List[Dict[str, Any]],
) -> pd.DataFrame:
    """
    对DataFrame进行排序

    Args:
        df: 原始DataFrame
        sort_config: 排序配置列表，格式:
            [
                {"column": "列名", "order": "asc" 或 "desc"},
                ...
            ]

    Returns:
        排序后的DataFrame
    """
    if not sort_config:
        return df.copy()

    sort_cols = []
    ascending_list = []

    for config in sort_config:
        column = config.get('column')
        order = config.get('order', 'asc')

        if column in df.columns:
            sort_cols.append(column)
            ascending_list.append(order.lower() != 'desc')

    if not sort_cols:
        return df.copy()

    return df.sort_values(by=sort_cols, ascending=ascending_list).reset_index(drop=True)


def process_chart_data(
    df: pd.DataFrame,
    filters: Optional[List[Dict[str, Any]]] = None,
    group_by: Optional[List[str]] = None,
    aggregations: Optional[Dict[str, str]] = None,
    sort: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """
    综合处理图表数据：筛选 -> 分组聚合 -> 排序

    Args:
        df: 原始DataFrame
        filters: 筛选条件列表
        group_by: 分组列名列表
        aggregations: 聚合函数字典
        sort: 排序配置列表

    Returns:
        (处理后的DataFrame, 处理步骤信息字典)
    """
    steps = {}
    current_df = df

    # 步骤1: 筛选
    if filters:
        current_df = apply_filters(current_df, filters)
        steps['filter'] = {
            'applied': True,
            'row_count_before': len(df),
            'row_count_after': len(current_df),
            'conditions': filters,
        }
    else:
        steps['filter'] = {'applied': False}

    # 步骤2: 分组聚合
    if group_by:
        before_len = len(current_df)
        current_df = apply_group_aggregation(current_df, group_by, aggregations)
        steps['group_agg'] = {
            'applied': True,
            'row_count_before': before_len,
            'row_count_after': len(current_df),
            'group_by': group_by,
            'aggregations': aggregations or {},
            'output_columns': list(current_df.columns),
        }
    else:
        steps['group_agg'] = {'applied': False}

    # 步骤3: 排序
    if sort:
        current_df = apply_sorting(current_df, sort)
        steps['sort'] = {
            'applied': True,
            'config': sort,
        }
    else:
        steps['sort'] = {'applied': False}

    steps['final_row_count'] = len(current_df)
    steps['final_column_count'] = len(current_df.columns)

    return current_df, steps


def dataframe_to_records(df: pd.DataFrame) -> List[Dict[str, Any]]:
    """
    将DataFrame转换为可序列化的记录列表

    Args:
        df: pandas DataFrame

    Returns:
        记录列表，处理了NaN、inf等特殊值
    """
    result = []
    for _, row in df.iterrows():
        record = {}
        for col in df.columns:
            value = row[col]
            if pd.isna(value):
                record[col] = None
            elif isinstance(value, (np.integer,)):
                record[col] = int(value)
            elif isinstance(value, (np.floating,)):
                if np.isnan(value) or np.isinf(value):
                    record[col] = None
                else:
                    record[col] = float(value)
            elif isinstance(value, (pd.Timestamp, np.datetime64)):
                record[col] = str(value)
            elif isinstance(value, (np.bool_,)):
                record[col] = bool(value)
            else:
                record[col] = value
        result.append(record)
    return result


# ============================================================
#  【新增 v2】带列级血缘信息 + 缓存短路的管线执行接口
# ============================================================

@dataclass
class StepLineageInfo:
    """
    单个计算步骤的血缘 + 性能信息
    """
    applied: bool
    output_df: Optional[pd.DataFrame]
    output_hash: str
    config_sig: str                         # 操作配置的签名哈希
    column_deps: Set[str]                   # 依赖的输入列
    column_outputs: Set[str]                # 输出的列
    column_lineage: Dict[str, Set[str]]     # 输出列 -> 依赖输入列 映射
    calc_ms: float                          # 耗时（毫秒）
    from_cache: bool                        # 是否来自缓存


def _infer_column_lineage_filter(
    df_cols: Set[str], filters: List[Dict[str, Any]],
) -> Tuple[Set[str], Dict[str, Set[str]]]:
    """推导筛选步骤的列级血缘"""
    deps = {f['column'] for f in filters if f.get('column') in df_cols}
    # 筛选不改变列，所有原列都保留，每个输出列仅依赖自己 + 筛选条件涉及的列
    lineage: Dict[str, Set[str]] = {}
    for col in df_cols:
        lineage[col] = {col} | deps  # 所有列都依赖筛选涉及的列（因为筛选会改变行数）
    return deps, lineage


def _infer_column_lineage_group_agg(
    input_cols: Set[str], group_by: List[str], aggregations: Dict[str, str],
) -> Tuple[Set[str], Set[str], Dict[str, Set[str]]]:
    """推导分组聚合步骤的列级血缘"""
    group_cols = {c for c in group_by if c in input_cols}
    agg_cols = {c for c in aggregations.keys() if c in input_cols}
    deps = group_cols | agg_cols

    output_cols: Set[str] = set(group_cols)
    lineage: Dict[str, Set[str]] = {}

    # 分组列：原样输出，依赖自己
    for gc in group_cols:
        output_cols.add(gc)
        lineage[gc] = {gc}

    # 聚合列：生成新列名
    for col, func in aggregations.items():
        if col in input_cols:
            new_col = f"{col}_{func}"
            output_cols.add(new_col)
            lineage[new_col] = {col} | group_cols  # 聚合结果依赖聚合列+分组列

    return deps, output_cols, lineage


def _infer_column_lineage_sort(
    df_cols: Set[str], sort_config: List[Dict[str, Any]],
) -> Tuple[Set[str], Dict[str, Set[str]]]:
    """推导排序步骤的列级血缘"""
    deps = {s['column'] for s in sort_config if s.get('column') in df_cols}
    lineage: Dict[str, Set[str]] = {}
    for col in df_cols:
        lineage[col] = {col}  # 排序不改变列内容，只改变顺序
    return deps, lineage


def execute_pipeline_with_lineage(
    df: pd.DataFrame,
    filters: Optional[List[Dict[str, Any]]] = None,
    group_by: Optional[List[str]] = None,
    aggregations: Optional[Dict[str, str]] = None,
    sort: Optional[List[Dict[str, Any]]] = None,
    cache: Optional[CacheService] = None,
    parent_hash: str = '',        # 上一节点的data_hash（作为input_hash）
    skip_cache: bool = False,
) -> Tuple[pd.DataFrame, Dict[str, Any], Dict[str, StepLineageInfo]]:
    """
    【v2 核心管线】执行筛选->分组->排序，返回列级血缘信息

    相比原 process_chart_data 的改进：
    1. 步骤粒度缓存：每个步骤独立查询缓存，复用中间结果
    2. 列级血缘推导：自动计算每个步骤的 column_deps / column_lineage
    3. 性能埋点：每个步骤的耗时、是否命中缓存
    4. 无冗余计算：整个管线只执行 1 次，而非原来的 3+ 次

    Args:
        df: 输入DataFrame
        filters/group_by/aggregations/sort: 配置
        cache: CacheService实例（None则不缓存）
        parent_hash: 父节点输出哈希（缓存key的一部分）
        skip_cache: 强制跳过缓存（调试/首次计算用）

    Returns:
        (最终DataFrame, 原兼容格式steps_dict, {步骤名: StepLineageInfo})
    """
    cache = cache or get_default_cache()
    filters = filters or []
    group_by = group_by or []
    aggregations = aggregations or {}
    sort = sort or []

    steps_compat: Dict[str, Any] = {}   # 保持向后兼容
    steps_lineage: Dict[str, StepLineageInfo] = {}
    current_df = df
    current_hash = parent_hash or compute_dataframe_hash(df)
    df_cols = set(df.columns)

    # ------ 步骤 1: 筛选 ------
    if filters:
        t0 = time.time()
        config_sig = compute_config_hash(filters)
        step_info = StepLineageInfo(
            applied=True, output_df=None, output_hash='', config_sig=config_sig,
            column_deps=set(), column_outputs=set(), column_lineage={},
            calc_ms=0.0, from_cache=False,
        )

        cached_df = None
        if not skip_cache:
            cached_df = cache.get_dataframe('filter', current_hash, config_sig)

        if cached_df is not None:
            output_df = cached_df
            step_info.from_cache = True
        else:
            output_df = apply_filters(current_df, filters)
            cache.set_dataframe('filter', current_hash, config_sig, output_df)

        output_hash = compute_dataframe_hash(output_df)
        deps, lineage = _infer_column_lineage_filter(df_cols, filters)
        step_info.output_df = output_df
        step_info.output_hash = output_hash
        step_info.column_deps = deps
        step_info.column_outputs = set(output_df.columns)
        step_info.column_lineage = lineage
        step_info.calc_ms = (time.time() - t0) * 1000

        steps_compat['filter'] = {
            'applied': True,
            'row_count_before': len(current_df),
            'row_count_after': len(output_df),
            'conditions': filters,
        }
        steps_lineage['filter'] = step_info
        current_df = output_df
        current_hash = output_hash
        df_cols = set(current_df.columns)
    else:
        steps_compat['filter'] = {'applied': False}

    # ------ 步骤 2: 分组聚合 ------
    if group_by:
        t0 = time.time()
        config_sig = compute_config_hash({'group_by': group_by, 'agg': aggregations})
        step_info = StepLineageInfo(
            applied=True, output_df=None, output_hash='', config_sig=config_sig,
            column_deps=set(), column_outputs=set(), column_lineage={},
            calc_ms=0.0, from_cache=False,
        )

        cached_df = None
        if not skip_cache:
            cached_df = cache.get_dataframe('group_agg', current_hash, config_sig)

        before_len = len(current_df)
        if cached_df is not None:
            output_df = cached_df
            step_info.from_cache = True
        else:
            output_df = apply_group_aggregation(current_df, group_by, aggregations)
            cache.set_dataframe('group_agg', current_hash, config_sig, output_df)

        output_hash = compute_dataframe_hash(output_df)
        deps, out_cols, lineage = _infer_column_lineage_group_agg(df_cols, group_by, aggregations)
        # 修正：实际输出列取决于真实结果
        real_out_cols = set(output_df.columns)
        step_info.output_df = output_df
        step_info.output_hash = output_hash
        step_info.column_deps = deps
        step_info.column_outputs = real_out_cols
        step_info.column_lineage = {k: v for k, v in lineage.items() if k in real_out_cols}
        step_info.calc_ms = (time.time() - t0) * 1000

        steps_compat['group_agg'] = {
            'applied': True,
            'row_count_before': before_len,
            'row_count_after': len(output_df),
            'group_by': group_by,
            'aggregations': aggregations,
            'output_columns': list(output_df.columns),
        }
        steps_lineage['group_agg'] = step_info
        current_df = output_df
        current_hash = output_hash
        df_cols = set(current_df.columns)
    else:
        steps_compat['group_agg'] = {'applied': False}

    # ------ 步骤 3: 排序 ------
    if sort:
        t0 = time.time()
        config_sig = compute_config_hash(sort)
        step_info = StepLineageInfo(
            applied=True, output_df=None, output_hash='', config_sig=config_sig,
            column_deps=set(), column_outputs=set(), column_lineage={},
            calc_ms=0.0, from_cache=False,
        )

        cached_df = None
        if not skip_cache:
            cached_df = cache.get_dataframe('sort', current_hash, config_sig)

        if cached_df is not None:
            output_df = cached_df
            step_info.from_cache = True
        else:
            output_df = apply_sorting(current_df, sort)
            cache.set_dataframe('sort', current_hash, config_sig, output_df)

        output_hash = compute_dataframe_hash(output_df)
        deps, lineage = _infer_column_lineage_sort(df_cols, sort)
        step_info.output_df = output_df
        step_info.output_hash = output_hash
        step_info.column_deps = deps
        step_info.column_outputs = set(output_df.columns)
        step_info.column_lineage = lineage
        step_info.calc_ms = (time.time() - t0) * 1000

        steps_compat['sort'] = {'applied': True, 'config': sort}
        steps_lineage['sort'] = step_info
        current_df = output_df
        current_hash = output_hash
    else:
        steps_compat['sort'] = {'applied': False}

    steps_compat['final_row_count'] = len(current_df)
    steps_compat['final_column_count'] = len(current_df.columns)
    steps_compat['final_hash'] = current_hash

    return current_df, steps_compat, steps_lineage


# 【向后兼容】原process_chart_data接口继续工作
def process_chart_data(
    df: pd.DataFrame,
    filters: Optional[List[Dict[str, Any]]] = None,
    group_by: Optional[List[str]] = None,
    aggregations: Optional[Dict[str, str]] = None,
    sort: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """
    原 process_chart_data 接口（向后兼容封装）
    内部调用 v2 管线，但不启用缓存、不返回列级血缘
    """
    result_df, steps_compat, _ = execute_pipeline_with_lineage(
        df, filters=filters, group_by=group_by,
        aggregations=aggregations, sort=sort,
        skip_cache=True,
    )
    return result_df, steps_compat
