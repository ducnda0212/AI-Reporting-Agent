import json

import pytest

from server.app.core.database import Base, SessionLocal, engine
from server.app.modules.mapping.seed import seed_default_mapping
from server.app.modules.mapping.service import (
    clone_mapping, create_mapping, delete_mapping, get_mapping, list_mappings, set_default_mapping, update_mapping,
)
from server.app.schemas.mapping import MappingConfigCreate, MappingConfigUpdate, ValueMappings


@pytest.fixture
def db():
    Base.metadata.create_all(bind=engine)
    s = SessionLocal()
    seed_default_mapping(s)
    yield s
    s.close()


def test_mapping_clone_and_protection(db):
    cloned = clone_mapping(db, "map_default_pmo_49col", new_name="Bản sao Test")
    assert cloned.id != "map_default_pmo_49col"
    assert cloned.is_default is False
    assert cloned.name == "Bản sao Test"
    assert cloned.status == "draft"

    with pytest.raises(ValueError, match="E_CANNOT_DELETE_DEFAULT_MAPPING"):
        delete_mapping(db, "map_default_pmo_49col")

    assert delete_mapping(db, cloned.id) is True
    assert get_mapping(db, cloned.id) is None


def test_clone_default_name_and_isolation(db):
    cloned = clone_mapping(db, "map_default_pmo_49col")
    assert cloned.name.endswith("(Bản sao)")
    update_mapping(db, cloned.id, MappingConfigUpdate(value_mappings=ValueMappings(status_map={"Pending": "Tạm dừng"})))
    original = get_mapping(db, "map_default_pmo_49col")
    assert json.loads(original.value_mappings_json)["status_map"]["In Progress"] == "Đang thực hiện"
    assert get_mapping(db, cloned.id).version == 2 and original.version == 1
    assert json.loads(get_mapping(db, cloned.id).value_mappings_json)["status_map"] == {"Pending": "Tạm dừng"}
    delete_mapping(db, cloned.id)


def test_create_list_set_default_and_missing(db):
    new = create_mapping(db, MappingConfigCreate(name="N", columns=[], value_mappings=ValueMappings()))
    assert new.id in {m.id for m in list_mappings(db)} and new.is_default is False
    assert set_default_mapping(db, new.id).is_default is True
    assert get_mapping(db, "map_default_pmo_49col").is_default is False
    with pytest.raises(ValueError, match="E_CANNOT_DELETE_DEFAULT_MAPPING"):
        delete_mapping(db, new.id)
    set_default_mapping(db, "map_default_pmo_49col")
    assert delete_mapping(db, new.id) is True
    assert delete_mapping(db, "nope") is False
    with pytest.raises(LookupError, match="E_MAPPING_NOT_FOUND"):
        update_mapping(db, "nope", MappingConfigUpdate(name="x"))


def test_seed_upgrades_old_system_default(db):
    from server.app.models.mapping import MappingConfig
    cfg = db.get(MappingConfig, "map_default_pmo_49col")
    cols = json.loads(cfg.columns_json)
    for c in cols:
        if c["field_id"] == "phong":
            c["source_field"], c["fallbacks"] = "Custom field (Department)", []
    vm = json.loads(cfg.value_mappings_json)
    for k in ("Monitoring",):
        vm["status_map"].pop(k, None)
    vm["progress_map"].pop("Not tracking", None)
    vm["progress_map"].update({"On Hold": "Tạm dừng", "Tạm dừng": "Tạm dừng"})
    vm["progress_map"]["Late"] = "Tùy chỉnh"  # user customization must survive
    vm["phase_map"] = {str(n): f"{n}.Cũ" for n in range(1, 13)}
    cfg.columns_json, cfg.value_mappings_json = json.dumps(cols), json.dumps(vm)
    db.commit()
    for _ in range(2):  # idempotent
        seed_default_mapping(db)
    db.refresh(cfg)
    phong = next(c for c in json.loads(cfg.columns_json) if c["field_id"] == "phong")
    assert phong["source_field"] == "Team Name" and phong["fallbacks"] == ["Custom field (Team Name)"]  # upgraded to the Team-Name-only rule
    vm = json.loads(cfg.value_mappings_json)
    assert vm["status_map"]["Monitoring"] == "Đang thực hiện"
    assert vm["progress_map"]["Not tracking"] == "Không theo dõi"
    assert "On Hold" not in vm["progress_map"] and "Tạm dừng" not in vm["progress_map"]
    assert vm["progress_map"]["Late"] == "Tùy chỉnh"
    assert vm["phase_map"]["7"] == "7. Đóng gói mô hình và phát triển API"
    vm["progress_map"]["Late"] = "Chậm tiến độ"  # restore: the default mapping lives in the shared test DB
    cfg.value_mappings_json = json.dumps(vm, ensure_ascii=False)
    db.commit()
