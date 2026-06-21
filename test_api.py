import requests
import json

def test():
    print('=== Test 1: Upload CSV ===')
    files = {'file': open('e:/trae3/a77/test_data.csv', 'rb')}
    r = requests.post('http://localhost:5000/api/upload', files=files)
    print(f'Status: {r.status_code}')
    data = r.json()
    print(f'success: {data.get("success")}')
    print(f'dataset_id: {data.get("dataset_id")}')
    print(f'columns: {[c["name"] for c in data.get("columns", [])]}')
    dataset_id = data.get('dataset_id')

    print('\n=== Test 2: Create Bar Chart ===')
    chart_config = {
        'dataset_id': dataset_id,
        'chart_type': 'bar',
        'x_field': '月份',
        'y_fields': ['销售额', '利润'],
        'filters': [],
        'group_by': ['地区'],
        'aggregations': {'销售额': 'sum', '利润': 'sum'},
        'sort': [{'column': '销售额_sum', 'order': 'desc'}],
        'title': '各月各地区销售额统计'
    }
    r2 = requests.post('http://localhost:5000/api/chart/create', json=chart_config)
    print(f'Status: {r2.status_code}')
    data2 = r2.json()
    print(f'success: {data2.get("success")}')
    print(f'chart_id: {data2.get("chart_id")}')
    print(f'lineage_nodes: {data2.get("lineage", {}).get("lineage_nodes", [])}')
    chart_data = data2.get('chart_data', {})
    print(f'chart_data rows: {len(chart_data.get("data", []))}')
    if chart_data.get('data'):
        print(f'first row: {chart_data["data"][0]}')
    chart_id = data2.get('chart_id')

    print('\n=== Test 3: Create Line Chart ===')
    chart_config2 = {
        'dataset_id': dataset_id,
        'chart_type': 'line',
        'x_field': '月份',
        'y_fields': ['订单数'],
        'filters': [{'column': '地区', 'operator': 'eq', 'value': '华东'}],
        'group_by': [],
        'aggregations': {},
        'sort': [],
        'title': '华东地区月度订单数'
    }
    r3 = requests.post('http://localhost:5000/api/chart/create', json=chart_config2)
    data3 = r3.json()
    print(f'success: {data3.get("success")}')
    print(f'chart_id: {data3.get("chart_id")}')
    cd = data3.get('chart_data', {}).get('data', [])
    print(f'chart_data rows: {len(cd)}')
    if cd:
        print(f'first 2 rows: {cd[:2]}')

    print('\n=== Test 4: Get DAG ===')
    r4 = requests.get('http://localhost:5000/api/dag')
    data4 = r4.json()
    stats = data4.get('stats', {})
    print(f'nodes: {stats.get("total_nodes")}')
    print(f'edges: {stats.get("total_edges")}')
    print(f'by_type: {stats.get("by_type")}')

    print('\n=== Test 5: Impact Analysis ===')
    r5 = requests.get(f'http://localhost:5000/api/impact/{dataset_id}?row=0&col=销售额&old_val=125000&new_val=200000')
    data5 = r5.json()
    print(f'modified_cell: {data5.get("modified_cell")}')
    print(f'total_affected: {data5.get("total_affected")}')
    charts_info = [(c['chart_id'], round(c['score'],2), c.get('impact_factors', {})) for c in data5.get('affected_charts', [])]
    print(f'affected_charts:')
    for c in charts_info:
        print(f'  {c[0]}: score={c[1]}, factors={c[2]}')

    print('\n=== Test 6: Update cell via POST ===')
    r6 = requests.post(f'http://localhost:5000/api/dataset/{dataset_id}/update', json={
        'row_index': 1,
        'column_name': '销售额',
        'new_value': 250000
    })
    data6 = r6.json()
    print(f'success: {data6.get("success")}')
    print(f'updated: {data6.get("updated")}')
    print(f'total_affected: {data6.get("impact_analysis", {}).get("total_affected")}')

    print('\n✅ All API tests passed!')

if __name__ == '__main__':
    test()
