"""
Flask应用主入口

数据血缘可视化平台后端服务
启动命令: python app.py
"""

import os
import json
import numpy as np
import pandas as pd
from flask import Flask
from flask.json.provider import DefaultJSONProvider
from flask_cors import CORS

from src.models import DAGManager
from src.data_service import DatasetManager
from src.lineage_service import LineageService
from src.api_routes import api_bp, register_services
from src.cache_service import CacheService
from src.story_service import StoryManager


class NumpyJSONProvider(DefaultJSONProvider):
    @staticmethod
    def default(o):
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return float(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
        if isinstance(o, np.ndarray):
            return o.tolist()
        if isinstance(o, (pd.Timestamp,)):
            return str(o)
        if pd.isna(o):
            return None
        return DefaultJSONProvider.default(o)


def create_app() -> Flask:
    """
    创建并配置Flask应用

    Returns:
        配置好的Flask应用实例
    """
    app = Flask(__name__)
    app.json = NumpyJSONProvider(app)

    # 启用CORS跨域支持
    CORS(
        app,
        resources={
            r"/api/*": {
                "origins": "*",
                "methods": ["GET", "POST", "PUT", "DELETE", "OPTIONS"],
                "allow_headers": [
                    "Content-Type",
                    "Authorization",
                    "X-Requested-With",
                ],
                "expose_headers": [
                    "Content-Disposition",
                ],
                "supports_credentials": True,
            }
        },
    )

    # ---- v2: 初始化 CacheService ----
    # 优先从环境变量 REDIS_URL 读取，未配置则回退到内存缓存
    redis_url = os.environ.get('REDIS_URL')
    cache = CacheService(redis_url=redis_url, use_memory_fallback=True, ttl=24*3600)
    print(f"[CacheService] Backend: {'redis' if cache.is_redis_available else 'memory-fallback'}")

    # 初始化全局服务实例
    dataset_manager = DatasetManager()
    dag_manager = DAGManager()
    lineage_service = LineageService(dataset_manager, dag_manager, cache=cache)
    story_manager = StoryManager()

    # 将服务实例存储到app.config中
    app.config['DATASET_MANAGER'] = dataset_manager
    app.config['DAG_MANAGER'] = dag_manager
    app.config['LINEAGE_SERVICE'] = lineage_service
    app.config['CACHE_SERVICE'] = cache
    app.config['STORY_MANAGER'] = story_manager

    # 注册API蓝图 + 传递服务引用
    register_services(dataset_manager, dag_manager, lineage_service, story_manager)
    app.register_blueprint(api_bp)

    # 根路由
    @app.route('/', methods=['GET'])
    def index():
        return {
            'name': '数据血缘可视化平台后端',
            'version': '1.0.0',
            'status': 'running',
            'endpoints': {
                'upload': 'POST /api/upload',
                'get_dataset': 'GET /api/dataset/<id>',
                'update_dataset': 'POST /api/dataset/<id>/update',
                'create_chart': 'POST /api/chart/create',
                'get_chart': 'GET /api/chart/<id>',
                'get_dag': 'GET /api/dag',
                'get_impact': 'GET /api/impact/<dataset_id>',
                'get_lineage': 'GET /api/lineage/<chart_id>',
                'list_datasets': 'GET /api/datasets',
                'list_charts': 'GET /api/charts',
                'health': 'GET /api/health',
            }
        }, 200

    return app


def main():
    """
    主函数，启动Flask开发服务器
    """
    app = create_app()

    host = '0.0.0.0'
    port = 5000
    debug = True

    print("=" * 60)
    print("  数据血缘可视化平台后端服务")
    print("=" * 60)
    print(f"  服务地址: http://{host}:{port}")
    print(f"  健康检查: http://{host}:{port}/api/health")
    print(f"  API文档:  http://{host}:{port}/")
    print(f"  调试模式: {debug}")
    print("=" * 60)

    app.run(
        host=host,
        port=port,
        debug=debug,
        threaded=True,
    )


if __name__ == '__main__':
    main()
