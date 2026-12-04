"""Bảng mẫu riêng: lưu nháp, chốt phiên bản theo bộ cột, xoá mềm."""
from fastapi.testclient import TestClient

from server.app.main import app

client = TestClient(app)
API = '/api/v1/tables'


def new(columns, rows, name='a.xlsx'):
    return client.post(API, json={'file_name': name, 'columns': columns, 'rows': rows}).json()['id']


def test_save_reopen_and_versions_per_template():
    a = new(['Khoản', 'Tiền'], [['Điện', '10']])
    assert client.put(f'{API}/{a}', json={'rows': [['Điện', '12']], 'state': {'lockBy': 'An'}}).status_code == 200
    got = client.get(f'{API}/{a}').json()
    assert got['rows'] == [['Điện', '12']] and got['state'] == {'lockBy': 'An'}
    assert client.post(f'{API}/{a}/versions', json={'by': ' ', 'rows': []}).status_code == 422
    assert client.post(f'{API}/{a}/versions', json={'by': 'An', 'rows': got['rows']}).json()[0]['v'] == 1

    same = new(['khoản', 'Tiền'], [['Nước', '5']])   # cùng bộ cột: chung dãy phiên bản
    other = new(['Mã', 'Tên'], [['1', 'x']])
    assert [v['v'] for v in client.post(f'{API}/{same}/versions', json={'by': 'Bình', 'rows': [['Nước', '5']]}).json()] == [2, 1]
    assert client.get(f'{API}/{other}/versions').json() == []

    top = client.get(f'{API}/{a}/versions').json()[0]
    assert client.delete(f'{API}/{other}/versions/{top["id"]}').status_code == 404   # bản của mẫu khác
    assert [v['v'] for v in client.delete(f'{API}/{a}/versions/{top["id"]}').json()] == [1]
    assert client.post(f'{API}/{a}/versions', json={'by': 'An', 'rows': []}).json()[0]['v'] == 3   # số bản không dùng lại
    assert client.get(f'{API}/khong-co').status_code == 404
