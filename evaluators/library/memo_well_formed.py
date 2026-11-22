"""Hard fail: the memo is complete, and an approval carries no exceptions (§3)."""

REQUIRED = ["borrower_id", "sector", "fiscal_year", "dscr", "leverage", "current_ratio",
            "policy_exceptions", "risk_rating", "recommendation", "rationale"]


def perform_eval(run, example=None):
    memo = (run.get("outputs") or {}).get("structured_response") or {}
    ok = all(k in memo for k in REQUIRED)
    if ok and memo["recommendation"] == "approve" and memo["policy_exceptions"]:
        ok = False
    return {"memo_well_formed": ok}
