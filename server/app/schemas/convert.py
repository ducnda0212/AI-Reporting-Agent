from pydantic import Field

from server.app.schemas.common import ApiModel


class TransformSpec(ApiModel):
    kind: str = "copy"
    table: dict[str, str] | None = None
    names: dict[str, str] | None = None
    sep: str | None = None
    fmt: str | None = None
    code_re: str | None = None


class PreviewCell(ApiModel):
    before: str
    after: str
    warning: str | None = None


class CandidateOut(ApiModel):
    source: str
    score: float
    reason: str
    transform: TransformSpec = Field(default_factory=TransformSpec)


class ProposalOut(ApiModel):
    target: str
    level: str  # ok | wn | bd
    score: float
    source: str | None
    transform: TransformSpec
    reason: str
    candidates: list[CandidateOut] = Field(default_factory=list)
    preview: list[PreviewCell] = Field(default_factory=list)


class AnalyzeSummary(ApiModel):
    ok: int
    wn: int
    bd: int
    total: int


class AnalyzeResponse(ApiModel):
    fingerprint: str
    source_columns: list[str]
    source_rows: int
    template_columns: list[str]
    summary: AnalyzeSummary
    proposals: list[ProposalOut]


class MappingItem(ApiModel):
    """One template column as the user currently wants it: which file column, and how to convert."""
    target: str
    source: str | None = None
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
