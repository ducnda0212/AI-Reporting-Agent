"""Master catalog of standard DA codes, read from the template sheet "Mẫu_báo_cáo.xlsx"."""
from functools import lru_cache
from pathlib import Path

import openpyxl

from server.app.core.config import settings

TEMPLATE_NAME = "report_template.xlsx"
SHEET = "Mẫu_báo_cáo.xlsx"


def _read(path: Path) -> dict[str, dict]:
    """{ma_da: {"mang_viec": str, "template_row": int}}; column A is blank under merged workstreams."""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        catalog: dict[str, dict] = {}
        workstream = ""
        for n, (a, b) in enumerate(wb[SHEET].iter_rows(min_row=3, max_col=2, values_only=True), start=3):
            workstream = (a or workstream).strip() if isinstance(a, str) else workstream
            code = str(b).strip() if b else ""
            if code and code not in catalog:  # first occurrence wins
                catalog[code] = {"mang_viec": workstream, "template_row": n}
        return catalog
    finally:
        wb.close()


@lru_cache(maxsize=1)
def _load_default() -> dict[str, dict]:
    return _read(Path(settings.TEMPLATES_DIR) / TEMPLATE_NAME)


def load_catalog(template_path: Path | None = None) -> dict[str, dict]:
    """Default template is cached; a custom path is read fresh."""
    return _load_default() if template_path is None else _read(template_path)


load_catalog.cache_clear = _load_default.cache_clear
