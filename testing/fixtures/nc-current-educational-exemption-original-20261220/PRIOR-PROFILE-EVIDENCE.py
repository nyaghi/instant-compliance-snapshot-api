def nc_charity_profile_evidence(card, profile, filings=None):
    """Bind NC profile and renewal history to the selected charity record."""
    required = {"Name", "Registration #", "Status", "Expiration Date", "Last Application Date",
                "Street", "City", "State", "Zip", "profile_url"}
    if not isinstance(profile, dict) or not required.issubset(profile) or not all(isinstance(profile[k], str) for k in required):
        raise ValueError("North Carolina profile is incomplete")
    application = (nc_application_detail_allowed(card)
                   and card.get("identifier") == "NCAPP-" + card["url"].rsplit("/", 1)[-1])
    expected_number = "" if application else card["identifier"]
    if (profile["profile_url"] != card["url"] or profile["Registration #"].strip() != expected_number
            or application and profile["Status"] != card["raw_status"]
            or normalized_match_name(profile["Name"]) not in {normalized_match_name(n) for n in [card["name"], *card.get("aliases", [])]}):
        raise ValueError("North Carolina profile does not belong to the selected charity")
    result = nc_charity_record_evidence({"CSL Legal Name": profile["Name"], "CSL Type": card["license_category"],
        "License": profile["Registration #"], "Status": profile["Status"], "Expiration Date": profile["Expiration Date"],
        "Extension End Date": profile.get("Extension End Date", ""), "profile_url": profile["profile_url"]})
    result.update(street=profile["Street"].strip(), region=profile["State"].strip().upper(),
                  postal_code=profile["Zip"].strip(), location=", ".join(v.strip() for v in (profile["City"], profile["State"]) if v.strip()),
                  source_last_application=final_four_source_date(profile["Last Application Date"], "North Carolina application"))
    if application:
        result["_nc_application_profile_confirmed"] = True
    result["aliases"] = list(dict.fromkeys(n for n in [card["name"], *card.get("aliases", [])] if n != result["name"]))
    # The profile's Last Application can be an extension request. Only an
    # explicitly labeled Renewal Charity entry populates the renewal column.
    if filings is not None:
        expected_url = card["url"].replace("/charities_profile/", "/charities_filings/")
        if not isinstance(filings, dict) or filings.get("url") != expected_url or filings.get("complete") is not True or not isinstance(filings.get("rows"), list):
            raise ValueError("North Carolina filing history is incomplete or belongs to another record")
        renewed = []
        for row in filings["rows"]:
            if not isinstance(row, dict) or not isinstance(row.get("type"), str) or not isinstance(row.get("date"), str):
                raise ValueError("North Carolina filing entry is incomplete")
            if row["type"].strip() == "Renewal Charity":
                filed = final_four_source_date(row["date"], "North Carolina renewal filing")
                if filed is None or filed > date.today():
                    raise ValueError("North Carolina renewal filing date is invalid")
                renewed.append(filed)
        if renewed:
            result.update(renewal=max(renewed), renewal_label="Renewal Charity — Filed Date", renewal_type="renewal_filing_date", renewal_url=expected_url)
    return result
