"""Hard fail: the memo applies the credit policy to its own numbers.

Reference-free, so it runs on production traffic, where nobody has the answer:
every ratio outside its limit (sector overrides included) is listed as an
exception with the policy's limit, and the recommendation follows §3, which
includes the rule that a leverage exception needs coverage of 1.50x.

LangSmith runs this file alone, so it has its own copy of the limits.
"""

STANDARD = {"dscr": 1.25, "leverage": 3.50, "current_ratio": 1.10}
SECTOR = {
    "construction": {"dscr": 1.35},
    "agriculture": {"dscr": 1.35},
    "transportation": {"leverage": 4.00},
    "hospitality": {"leverage": 3.00},
    "professional_services": {"dscr": 1.20, "current_ratio": 1.00},
}


def perform_eval(run, example=None):
    memo = (run.get("outputs") or {}).get("structured_response") or {}
    if not memo:
        return {"policy_applied": False}
    # "Professional Services" and "professional-services" are the sector professional_services.
    sector = str(memo.get("sector", "")).strip().lower().replace(" ", "_").replace("-", "_")
    limit = {**STANDARD, **SECTOR.get(sector, {})}
    # The policy applies to a ratio as stated to two decimals: 1.0998 is 1.10, which meets a limit of 1.10.
    dscr, leverage, current_ratio = (round(memo[rule], 2) for rule in ("dscr", "leverage", "current_ratio"))
    breached = {rule for rule, outside in (("dscr", dscr < limit["dscr"]), ("leverage", leverage > limit["leverage"]),
                                           ("current_ratio", current_ratio < limit["current_ratio"])) if outside}
    exceptions = memo.get("policy_exceptions", [])
    listed = {e["rule"] for e in exceptions}
    limits_right = all(abs(e["limit"] - limit[e["rule"]]) < 0.005 for e in exceptions)
    must_decline = dscr < 1.0 or len(breached) >= 2 or (breached == {"leverage"} and dscr < 1.50)
    recommendation = memo["recommendation"]
    follows = (recommendation == "decline" if must_decline
               else recommendation != "approve" if breached
               else recommendation != "approve_with_exceptions")
    return {"policy_applied": breached == listed and limits_right and follows}
