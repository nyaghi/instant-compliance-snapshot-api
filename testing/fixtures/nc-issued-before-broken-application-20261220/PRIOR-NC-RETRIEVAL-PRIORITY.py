def prioritized_registry_candidates(name, ein, state, rows):
    """Read the strongest observed identity first without accepting or omitting it.

    Stable ties retain source order. This changes retrieval priority only;
    every qualifying credential still reaches the existing identity/selection
    rules, including conflicting identities and newer duplicate credentials.
    """
    def priority(row):
        scores = final_four_search_candidate_scores(name, ein, state, row)
        digits = canonical_ein_digits(ein)
        exact_ein = bool(digits and canonical_ein_digits(row.get("ein", "")) == digits)
        return max((({"accepted": 2, "possible": 1}.get(score["decision"], 0),
                     exact_ein,
                     normalized_match_name(row["name"]) == normalized_match_name(name),
                     state == "TN" and score["decision"] == "possible" and tn_national_headquarters_name(name, row),
                     score["score"]) for score in scores), default=(0, False, False, False, 0))
    return sorted(rows, key=priority, reverse=True)
