"""See what the reader makes of a rule: python tools/check_rule.py "If ..." """
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")
from app.rule_reader import read_rule  # noqa: E402

print(json.dumps(read_rule(sys.argv[1]), indent=1, ensure_ascii=False))
