"""
故事线 API 冒烟测试
"""
import requests
import json

API = 'http://localhost:5000/api'


def test_story_api():
    print("=" * 60)
    print("故事线 API 冒烟测试")
    print("=" * 60)

    # 1. 创建故事线
    print("\n1. 创建故事线...")
    r = requests.post(f'{API}/story', json={
        'title': '销售分析报告',
        'description': '2024年Q1各地区销售数据分析',
        'dataset_id': 'test-ds-123',
    })
    assert r.status_code == 201, f"创建失败: {r.status_code}"
    story = r.json()['story']
    sid = story['id']
    print(f"   ✅ 创建成功: id={sid[:12]}..., title={story['title']}")

    # 2. 添加文本节点
    print("\n2. 添加文本节点...")
    r = requests.post(f'{API}/story/{sid}/nodes', json={
        'node_type': 'text',
        'content': '2024 Q1 销售报告',
        'font_size': 24,
        'font_weight': 'bold',
        'position': {'x': 50, 'y': 30},
        'size': {'width': 400, 'height': 60},
    })
    assert r.status_code == 201, f"添加文本节点失败: {r.text}"
    text_node = r.json()['node']
    print(f"   ✅ 文本节点: type={text_node['node_type']}, content={text_node['content'][:20]}")

    # 3. 添加两个图表节点
    print("\n3. 添加图表节点...")
    r1 = requests.post(f'{API}/story/{sid}/nodes', json={
        'node_type': 'chart',
        'chart_id': 'chart_bar_001',
        'label': '各地区销售额',
        'position': {'x': 50, 'y': 150},
        'size': {'width': 400, 'height': 300},
    })
    chart1 = r1.json()['node']
    print(f"   ✅ 图表节点1: {chart1['chart_id']}")

    r2 = requests.post(f'{API}/story/{sid}/nodes', json={
        'node_type': 'chart',
        'chart_id': 'chart_line_002',
        'label': '月度趋势',
        'position': {'x': 500, 'y': 150},
        'size': {'width': 400, 'height': 300},
    })
    chart2 = r2.json()['node']
    print(f"   ✅ 图表节点2: {chart2['chart_id']}")

    # 4. 添加连线（带联动筛选）
    print("\n4. 添加连线（带联动筛选）...")
    r = requests.post(f'{API}/story/{sid}/edges', json={
        'source': text_node['id'],
        'target': chart1['id'],
        'label': '筛选华东',
        'animated': True,
        'color': '#52c41a',
        'filters': [{'column': '地区', 'operator': 'eq', 'value': '华东'}],
        'filter_mode': 'append',
    })
    edge = r.json()['edge']
    print(f"   ✅ 连线: label={edge['label']}, animated={edge['animated']}, filters={len(edge['filters'])}个")

    # 5. 计算联动筛选
    print("\n5. 计算联动筛选...")
    r = requests.post(f'{API}/story/{sid}/linked-filters', json={
        'trigger_node_id': text_node['id'],
    })
    result = r.json()
    assert result['success'], f"联动筛选失败: {r.text}"
    print(f"   ✅ 触发节点: {result['trigger_node_id'][:12]}...")
    print(f"   ✅ 影响目标数: {result['target_count']}")
    for t in result['targets']:
        print(f"      → 图表 {t['chart_id']}: {len(t['filters'])} 个筛选, mode={t['filter_mode']}")

    # 6. 获取故事线详情
    print("\n6. 获取故事线详情...")
    r = requests.get(f'{API}/story/{sid}')
    s = r.json()['story']
    print(f"   ✅ 节点数: {s['node_count']}, 连线数: {s['edge_count']}")
    for n in s['nodes']:
        print(f"      [{n['node_type']}] pos=({n['position']['x']},{n['position']['y']})")

    # 7. 故事线列表
    print("\n7. 故事线列表...")
    r = requests.get(f'{API}/stories')
    stories = r.json()['stories']
    print(f"   ✅ 共 {len(stories)} 个故事线")

    # 8. 更新节点
    print("\n8. 更新节点位置...")
    r = requests.put(f'{API}/story/{sid}/node/{text_node["id"]}', json={
        'position': {'x': 100, 'y': 50},
        'content': '更新后的标题',
    })
    updated = r.json()['node']
    print(f"   ✅ 更新后: pos=({updated['position']['x']},{updated['position']['y']})")

    # 9. 批量更新
    print("\n9. 批量更新节点...")
    nodes_data = [
        {'id': chart1['id'], 'position': {'x': 60, 'y': 160}},
        {'id': chart2['id'], 'position': {'x': 510, 'y': 160}},
    ]
    r = requests.put(f'{API}/story/{sid}/nodes/batch', json={'nodes': nodes_data})
    print(f"   ✅ 批量更新: {r.json()['updated_count']} 个节点")

    # 10. 删除连线
    print("\n10. 删除连线...")
    r = requests.delete(f'{API}/story/{sid}/edge/{edge["id"]}')
    print(f"   ✅ 删除连线: {r.json()['success']}")

    # 11. 更新连线筛选
    print("\n11. 重新添加连线 + 更新筛选...")
    r = requests.post(f'{API}/story/{sid}/edges', json={
        'source': text_node['id'],
        'target': chart2['id'],
        'label': '筛选华南',
        'filters': [{'column': '地区', 'operator': 'eq', 'value': '华南'}],
    })
    new_edge = r.json()['edge']
    # 更新筛选条件
    r = requests.put(f'{API}/story/{sid}/edge/{new_edge["id"]}', json={
        'filters': [
            {'column': '地区', 'operator': 'eq', 'value': '华南'},
            {'column': '产品', 'operator': 'eq', 'value': '手机'},
        ],
        'filter_mode': 'replace',
    })
    updated_edge = r.json()['edge']
    print(f"   ✅ 更新后: {len(updated_edge['filters'])} 个筛选, mode={updated_edge['filter_mode']}")

    # 12. 健康检查
    print("\n12. 健康检查（v3）...")
    r = requests.get(f'{API}/health')
    health = r.json()
    print(f"   ✅ 健康状态: {health['status']}")
    print(f"   ✅ 版本: {health.get('version', 'unknown')}")

    print("\n" + "=" * 60)
    print("✅ 所有故事线 API 测试通过！")
    print("=" * 60)


if __name__ == '__main__':
    try:
        test_story_api()
    except AssertionError as e:
        print(f"\n❌ 断言失败: {e}")
        import traceback
        traceback.print_exc()
        exit(1)
    except Exception as e:
        print(f"\n❌ 测试异常: {e}")
        import traceback
        traceback.print_exc()
        exit(1)
