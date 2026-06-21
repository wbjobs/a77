"""
数据服务模块

负责数据的读取、处理、转换和哈希计算：
- CSV/Excel文件解析
- 数据筛选
- 分组聚合
- 排序
- 数据哈希计算（用于血缘追踪和变更检测）
"""

import os
import io
import uuid
import hashlib
import pandas as pd
import numpy as np
from typing import List, Dict, Any, Optional, Tuple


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
            info['data_hash'] = compute_dataframe_hash(df)
        return info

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

        # 更新元信息中的哈希
        if dataset_id in self._dataset_info:
            self._dataset_info[dataset_id]['data_hash'] = compute_dataframe_hash(df)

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


def compute_dataframe_hash(df: pd.DataFrame) -> str:
    """
    计算DataFrame的哈希值

    使用内容哈希来检测数据是否发生变化。
    包含：列名、数据类型、数据内容。

    Args:
        df: pandas DataFrame

    Returns:
        SHA-256哈希字符串（前16位）
    """
    hasher = hashlib.sha256()

    # 1. 哈希列名
    hasher.update(','.join(map(str, df.columns)).encode('utf-8'))
    hasher.update(b'|')

    # 2. 哈希数据类型
    hasher.update(','.join(map(str, df.dtypes)).encode('utf-8'))
    hasher.update(b'|')

    # 3. 哈希数据内容（使用pandas的内部哈希）
    try:
        # 对值进行哈希，处理NaN
        values_str = df.fillna('__NA__').astype(str).to_csv(index=False, header=False)
        hasher.update(values_str.encode('utf-8'))
    except Exception:
        # 备用方案：使用形状信息
        hasher.update(f"shape:{df.shape}".encode('utf-8'))

    return hasher.hexdigest()[:16]


def compute_value_hash(value: Any) -> str:
    """
    计算单个值的哈希

    Args:
        value: 任意值

    Returns:
        SHA-256哈希字符串（前8位）
    """
    hasher = hashlib.sha256()

    if pd.isna(value):
        hasher.update(b'__NA__')
    else:
        hasher.update(str(value).encode('utf-8'))

    return hasher.hexdigest()[:8]
