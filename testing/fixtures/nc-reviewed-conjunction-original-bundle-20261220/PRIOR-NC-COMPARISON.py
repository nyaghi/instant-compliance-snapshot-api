def nc_apostrophe_comparison_names(names, entered_name, ein):
    """NC comparison only: an intra-word source backtick may be an apostrophe.

    Admit only an existing exact full-name/reviewed-name match after that
    one punctuation substitution. Preserve raw names, identity safeguards,
    source bindings, search planning, and every other state's behavior.
    """
    alternatives = []
    for name in names:
        comparison = re.sub(r"(?<=[A-Za-z])`(?=[A-Za-z])", "'", name)
        if comparison == name:
            continue
        decision = score_candidate(entered_name, ein, {"name": comparison})
        if decision.get("reason") in {"MATCH_NAME_EXACT", "MATCH_REVIEWED_ALTERNATE_NAME"}:
            alternatives.append(comparison)
    return list(dict.fromkeys(alternatives))
