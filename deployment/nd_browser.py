"""Translate the public FirstStop form into the existing North Dakota matcher."""

import re

SOURCE = "https://firststop.sos.nd.gov/search/charitable"
DETAIL_FIELDS = {"Status", "AR Due Date", "AR Extended Due Date", "Inactive Date",
                 "Principal Address", "Registration Date"}


def clean(payload, query):
    def require(condition):
        if not condition:
            raise ValueError("Incomplete North Dakota browser evidence")

    require(isinstance(payload, dict) and payload.get("query") == query
            and payload.get("source_url") == SOURCE and payload.get("complete") is True)
    def label(value, limit):
        return isinstance(value, str) and 0 < len(value.strip()) <= limit

    if query["operation"] == "search":
        rows = payload.get("rows")
        require(payload.get("term") == query["name"] and payload.get("contains") is True
                and payload.get("active_only") is False and isinstance(rows, list)
                and type(payload.get("total")) is int and payload["total"] == len(rows) <= 250)
        if not rows:
            require(payload.get("empty_term") == query["name"])
        seen = set()
        for row in rows:
            require(isinstance(row, dict) and set(row) == {"identifier", "name", "raw_status"}
                    and re.fullmatch(r"[0-9]{10}", str(row["identifier"]))
                    and isinstance(row["identifier"], str) and row["identifier"] not in seen
                    and label(row["name"], 500) and label(row["raw_status"], 120))
            seen.add(row["identifier"])
        return dict(query=query, complete=True, total=len(rows), rows=rows)
    fields = payload.get("fields")
    require(query["operation"] == "detail" and payload.get("identifier") == query["identifier"]
            and payload.get("name") == query["name"] and isinstance(fields, dict)
            and set(fields) <= DETAIL_FIELDS and label(fields.get("Status"), 120)
            and all(isinstance(v, str) and len(v) <= 1000 for v in fields.values()))
    return dict(query=query, complete=True, name=query["name"], identifier=query["identifier"], fields=fields)


def firststop_response(evidence, *, name, identifier=None):
    if identifier is None:
        data = evidence(dict(state="ND", operation="search", name=name))
        return {"template": ["Form Info", "SOS Control ID#", "Status"],
                "rows": {r["identifier"]: {"ID": r["identifier"], "RECORD_NUM": r["identifier"],
                                           "TITLE": [r["name"]], "STATUS": r["raw_status"]}
                         for r in data["rows"]}}
    data = evidence(dict(state="ND", operation="detail", name=name, identifier=identifier))
    return {"DRAWER_DETAIL_LIST": [{"LABEL": k, "VALUE": v} for k, v in data["fields"].items()]}
