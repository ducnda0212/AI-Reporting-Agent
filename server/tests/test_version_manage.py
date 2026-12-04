"""Quản lý phiên bản (hệ thống, không AI): sửa tên / ghi chú / nhãn, bản chính thức của tuần, xoá mềm + khôi phục, bản sửa nội dung (Bản 2.1)."""
import pytest
from fastapi.testclient import TestClient

from server.app.core.config import settings
from server.app.core.database import SessionLocal
from server.app.main import app
from server.app.modules.reporting.service import (
    delete_version, list_versions, lock_report, patch_version, restore_version, revise_version, set_official,
)
from server.app.schemas.reporting import LockReportRequest, ReviseVersionRequest, VersionPatchRequest

MONTH, CYCLE = "2026_09", "2026_09_w2"


@pytest.fixture(scope="module")
def sid():
    with open(f"{settings.FIXTURES_DIR}/golden_dataset.csv", "rb") as f:
        up = TestClient(app).post("/api/v1/ingest/upload", files={"file": ("g.csv", f, "text/csv")},
                                  data={"cycle_id": "2026_11_w3", "force_reload": "true"}).json()
    return up["session_id"]


def _lock(db, sid, pic):
    return lock_report(db, LockReportRequest(session_id=sid, cycle_id=CYCLE, wk="w2", by="Khuê", snap={"I.C.1.2|ma": "I.C.1.2", "I.C.1.2|pic": pic}))


def _ids(db, **kw):
    return {v.id: v for v in list_versions(db, cycle_month=MONTH, **kw)}


def test_manage_versions(sid):
    with SessionLocal() as db:
        v1, v2 = _lock(db, sid, "An"), _lock(db, sid, "Bình")
        got = _ids(db)
        assert got[v2.id].official and not got[v2.id].pinned and not got[v1.id].official   # chưa chọn: bản mới nhất là chính thức

        patch_version(db, v1.id, VersionPatchRequest(by="Khuê", title=" Bản  gửi khối ", note="Gửi họp", tags=["Gửi khối", "gửi khối", " Họp "]))
        one = _ids(db)[v1.id]
        assert (one.title, one.note, one.tags) == ("Bản gửi khối", "Gửi họp", ["Gửi khối", "Họp"])
        assert [h.a for h in one.history] == ["Đổi tên", "Sửa ghi chú", "Sửa nhãn"]

        set_official(db, v1.id, "Khuê")
        got = _ids(db)
        assert got[v1.id].official and got[v1.id].pinned and not got[v2.id].official

        delete_version(db, v1.id, "Khuê")
        got = _ids(db)
        assert v1.id not in got and got[v2.id].official   # bản chính thức bị xoá: bản mới nhất còn lại thay
        trash = _ids(db, include_deleted=True)[v1.id]
        assert trash.deleted and not trash.official
        with pytest.raises(ValueError, match="E_VERSION_DELETED"):
            patch_version(db, v1.id, VersionPatchRequest(by="Khuê", title="x"))
        restore_version(db, v1.id, "Khuê")
        assert not _ids(db)[v1.id].deleted

        r1 = revise_version(db, v2.id, ReviseVersionRequest(by="Huy", snap={"I.C.1.2|ma": "I.C.1.2", "I.C.1.2|pic": "Chi"}))
        assert r1.id == f"ver_{MONTH}_w2_v2_r1" and r1.rev_no == 1 and r1.parent_id == v2.id
        out = _ids(db)[r1.id]
        assert out.v == 2 and out.rev == 1 and out.official and out.changes == [["I.C.1.2", "F PIC", "Bình", "Chi"]]
        assert out.history[0].a == "Tạo bản sửa"
        assert revise_version(db, v2.id, ReviseVersionRequest(by="Huy", snap={})).rev_no == 2   # sửa tiếp: 2.2
        v3 = _lock(db, sid, "Dũng")
        assert v3.v == 3   # chốt tiếp vẫn đánh số tiếp sau bản 2 (bản sửa 2.1, 2.2 không chiếm số)


def test_manage_api(sid):
    c = TestClient(app)
    with SessionLocal() as db:
        v = _lock(db, sid, "An")
    r = c.patch(f"/api/v1/reports/versions/{v.id}", json={"by": "Khuê", "title": "Bản chốt"})
    assert r.status_code == 200 and any(x["id"] == v.id and x["title"] == "Bản chốt" for x in r.json())
    assert c.post(f"/api/v1/reports/versions/{v.id}/delete", json={"by": "Khuê"}).status_code == 200
    assert any(x["id"] == v.id and x["deleted"] for x in c.get(f"/api/v1/reports/versions?cycle_month={MONTH}&include_deleted=true").json())
    assert all(x["id"] != v.id for x in c.get(f"/api/v1/reports/versions?cycle_month={MONTH}").json())
    assert c.post(f"/api/v1/reports/versions/{v.id}/restore", json={"by": "Khuê"}).status_code == 200
    assert c.post(f"/api/v1/reports/versions/{v.id}/official", json={"by": " "}).status_code == 422
    assert c.post("/api/v1/reports/versions/ver_x/official", json={"by": "Khuê"}).status_code == 404
