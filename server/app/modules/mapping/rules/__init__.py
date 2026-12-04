"""Rule chuyển đổi dạng file .md (playbook mục 5–6): primitive → pattern → rule. Xem engine.py (chạy), loader.py (đọc .md), library.py (rule có sẵn)."""
from .engine import PRIMITIVES, RuleError, run_pipeline  # noqa: F401
from .loader import Rule, all_rules, get_rule, parse_rule, run_rule, user_rules_dir, validate_rule  # noqa: F401
