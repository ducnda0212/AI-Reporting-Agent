import io, json
from server.app.modules.mapping.rules.engine import run_pipeline, p_datepart
def t(steps, v): return run_pipeline(steps, [v]).value
def test_new_primitives():
    assert t([{"op":"datepart","part":"quarter","template":"Q<q>/<y>"}],"2026-11-15")=="Q4/2026"
    assert t([{"op":"datepart","part":"month","template":"<mm>/<y>"}],"05/03/2026")=="03/2026"
    assert t([{"op":"datepart","part":"week"}],"2026-12-03")=="W49"
    assert t([{"op":"wrap","prefix":"KM26 - "}],"Mùa Đông")=="KM26 - Mùa Đông" and t([{"op":"wrap","prefix":"x"}],"")==""
    n="Nguyễn Thị Minh Anh"
    assert [t([{"op":"namepart","part":p}],n) for p in ("ho","dem","ten","ho_dem")]==["Nguyễn","Thị Minh","Anh","Nguyễn Thị Minh"]


def test_template_op_and_auto_columns():
    assert t([{"op": "template", "text": "KM26-{0} - {1}"}], "017") == "KM26-017 - "  # ô 1 không có: chỉ ghép phần có
    assert run_pipeline([{"op": "template", "text": "KM26-{0} - {1}"}], ["017", "Xanh"]).value == "KM26-017 - Xanh"
    assert t([{"op": "template", "text": "KM26-{0}"}], "") == ""
    from server.app.modules.mapping.convert_run import run_full
    out = run_full(["A"], [{"A": "x"}, {"A": "y"}, {"A": ""}],
                   [{"target": "STT", "source": None, "transform": {"kind": "auto", "what": "stt"}},
                    {"target": "Ngày", "source": None, "transform": {"kind": "auto", "what": "today", "fmt": "%Y"}}])
    assert [r[0] for r in out["rows"]] == ["1", "2"] and out["rows"][0][1].isdigit() and len(out["rows"][0][1]) == 4  # dòng trống hẳn không đánh STT


def _tpl(names, ex=None):
    from server.app.modules.mapping.template_reader import read_template
    import openpyxl
    wb = openpyxl.Workbook(); ws = wb.active; ws.append(names)
    for r in ex or []:
        ws.append(r)
    b = io.BytesIO(); wb.save(b)
    return read_template(b.getvalue(), "m.xlsx")


def test_matcher_picks_auto_period_name_join_and_prefix():
    from server.app.modules.mapping import ai_matcher
    heads = ["Mã số", "Tên chiến dịch", "Họ và tên", "Ngày đặt"]
    rows = [{"Mã số": f"0{i}7", "Tên chiến dịch": f"CD {i}", "Họ và tên": f"Nguyễn Văn {chr(65 + i)}", "Ngày đặt": f"2026-1{i % 3}-1{i}"} for i in range(5)]
    tpl = _tpl(["STT", "Ngày lập báo cáo (dd/mm/yyyy)", "Quý (Qn/yyyy)", "Họ", "Tên", "Chiến dịch (Mã - Tên)", "Mã chiến dịch"],
               [["1", "01/12/2026", "Q4/2026", "A", "B", "007 - X", "KM26-001"], ["2", "01/12/2026", "Q1/2026", "A", "B", "008 - Y", "KM26-002"]])
    by = {p.target: p for p in ai_matcher.analyze(heads, rows, tpl)}
    assert by["STT"].transform == {"kind": "auto", "what": "stt"} and by["Ngày lập báo cáo (dd/mm/yyyy)"].transform["what"] == "today"
    assert by["Quý (Qn/yyyy)"].transform["steps"][0] == {"op": "datepart", "part": "quarter", "template": "Q<q>/<y>"}
    assert [by[k].transform["steps"][0]["part"] for k in ("Họ", "Tên")] == ["ho", "ten"]
    assert by["Chiến dịch (Mã - Tên)"].sources == ["Mã số", "Tên chiến dịch"] and by["Chiến dịch (Mã - Tên)"].transform["sep"] == " - "
    assert by["Mã chiến dịch"].transform["steps"][0] == {"op": "template", "text": "KM26-{0}"}
