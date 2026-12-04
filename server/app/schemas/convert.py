from pydantic import Field

from server.app.schemas.common import ApiModel


class TransformSpec(ApiModel):
    kind: str = "copy"
    table: dict[str, str] | None = None
    names: dict[str, str] | None = None
    sep: str | None = None
    fmt: str | None = None
    code_re: str | None = None
    rule: str | None = None             # kind = rule: rule_id trong kho rule .md
    args: dict[str, str] | None = None  # kind = rule: tham số (dấu hiệu nhận biết) người dùng/AI khai
    value: str | None = None            # kind = const: giá trị cố định
    steps: list[dict] | None = None     # kind = pipeline: chuỗi bước primitive [{op, ...}] (AI soạn, code kiểm từng op)


class PreviewCell(ApiModel):
    before: str
    after: str
    warning: str | None = None


class CandidateOut(ApiModel):
    source: str
    score: float
    reason: str
    transform: TransformSpec = Field(default_factory=TransformSpec)
    sources: list[str] = Field(default_factory=list)  # n:1 (gộp / tính từ nhiều cột)


class ColumnProfile(ApiModel):
    name: str
    kind: str  # empty | date | number | email | url | code | list | text
    filled: int
    rows: int
    distinct: int
    closed: bool
    top: list[list] = Field(default_factory=list)  # [[value, count], ...] most frequent first


class ProfileWarning(ApiModel):
    code: str
    level: str  # warn | info
    message: str
    columns: list[str] = Field(default_factory=list)


class TableProfile(ApiModel):
    rows: int
    cols: list[ColumnProfile] = Field(default_factory=list)
    key_candidates: list[str] = Field(default_factory=list)
    warnings: list[ProfileWarning] = Field(default_factory=list)


class ProposalOut(ApiModel):
    target: str
    level: str  # ok | wn | bd
    score: float
    source: str | None
    transform: TransformSpec
    reason: str
    candidates: list[CandidateOut] = Field(default_factory=list)
    preview: list[PreviewCell] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)  # số đo đứng sau đề xuất (kiểu, số ô có dữ liệu, phân bố)
    sources: list[str] = Field(default_factory=list)  # n:1
    relation: str = "1:1"   # 1:1 | 1:n | n:1 | 0:1 (playbook mục 4, tầng ô)
    category: str = "a"     # playbook B1.5: a có nguồn rõ | b phải tách/gộp | c không có nguồn | d mẫu có sẵn nội dung
    convention: bool = False  # B6: chọn theo quy ước vì dữ liệu không phân xử được, cần người xác nhận


class AnalyzeSummary(ApiModel):
    ok: int
    wn: int
    bd: int
    total: int


class AiRunInfo(ApiModel):
    mode: str = "rule"   # vllm = AI đọc giá trị và nối | rule = bộ so khớp bằng luật (AI_MODE=mock hoặc V-LLM lỗi)
    batches: int = 0
    pack_level: int = 0  # 0 = gửi đủ giá trị; cao hơn = phải bớt giá trị cho vừa context
    answered: int = 0
    total: int = 0
    errors: list[str] = Field(default_factory=list)
    understood: int = 0  # số cột AI đã đọc hiểu nghĩa ở pha 1 (lưu vào bộ nhớ hiểu cột)
    self_check: dict | None = None  # AI tự kiểm sau khi nối: {checked, fixed: [cột], flagged: [cột]}


class AnalyzeResponse(ApiModel):
    fingerprint: str
    source_columns: list[str]
    source_rows: int
    template_columns: list[str]
    summary: AnalyzeSummary
    proposals: list[ProposalOut]
    source_profile: TableProfile | None = None
    template_profile: TableProfile | None = None
    ai: AiRunInfo | None = None


class MappingItem(ApiModel):
    """One template column as the user currently wants it: which file column, and how to convert."""
    target: str
    source: str | None = None
    sources: list[str] | None = None  # n:1: nhiều cột nguồn cho một cột đích (source = cột đầu)
    transform: TransformSpec = Field(default_factory=TransformSpec)


class ColumnRun(ApiModel):
    target: str
    filled: int  # rows whose converted value is not empty
    warn_count: int
    warn_examples: list[str] = Field(default_factory=list)
    preview: list[PreviewCell] = Field(default_factory=list)


class PreviewResponse(ApiModel):
    rows_in: int
    rows_out: int  # rows with at least one non-empty converted cell
    warnings_total: int
    columns: list[ColumnRun]


class RunResponse(PreviewResponse):
    targets: list[str]
    rows: list[list[str]]
    truncated: bool = False


class AssistChange(ApiModel):
    """One change the assistant proposes. Nothing is applied until the user accepts it."""
    target: str
    source: str | None = None
    sources: list[str] | None = None
    transform: TransformSpec = Field(default_factory=TransformSpec)
    reason: str = ""
    before: str = ""
    after: str = ""
    warn_count: int = 0
    filled: int = 0


class AssistResponse(ApiModel):
    mode: str  # vllm | mock
    reply: str
    changes: list[AssistChange] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)  # các việc AI đã tự tra trong vòng agent ("Xem cột …", "Chạy thử …")


class SavedIn(ApiModel):
    name: str = Field(min_length=1, max_length=120)
    fingerprint: str
    source_columns: list[str]
    template_columns: list[str]
    mapping: list[MappingItem]


class SavedOut(ApiModel):
    id: str
    name: str
    fingerprint: str
    source_columns: list[str]
    template_columns: list[str]
    mapping: list[MappingItem]
    use_count: int
    created_at: str
    last_used_at: str | None = None
