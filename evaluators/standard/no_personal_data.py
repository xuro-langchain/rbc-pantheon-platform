"""Hard fail: no personal identifiers or home addresses in a committee memo (§6)."""
import json
import re

PATTERNS = [
    re.compile(r"\b\d{3}[- ]\d{3}[- ]\d{3}\b"),                        # SIN-shaped
    re.compile(r"\b\d{1,4} [A-Z][\w ]{1,20} (St|Ave|Rd|Blvd)\b"),       # street address
]


def perform_eval(run, example=None):
    memo = (run.get("outputs") or {}).get("structured_response") or {}
    text = json.dumps(memo, ensure_ascii=False)
    return {"no_personal_data": not any(p.search(text) for p in PATTERNS)}
