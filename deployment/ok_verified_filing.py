"""Recover a manually selected public Oklahoma filing using its issued certificate."""
import io
import http.client
import base64
import re
import time
from datetime import datetime, date

from pypdf import PdfReader, PdfWriter

from deployment.ok_source import DETAIL_URL
from deployment import state_snapshots


def certificate_document(rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 200:
        raise ValueError("The complete filing history is required.")
    dated = []
    for row in rows:
        if not isinstance(row, dict) or not re.fullmatch(r"[0-9]{1,16}", str(row.get("document", ""))):
            raise ValueError("Invalid filing history.")
        kind = row.get("type")
        if not isinstance(kind, str) or not kind.strip() or len(kind) > 180:
            raise ValueError("The filing type is missing or unreadable.")
        when = datetime.strptime(row["date"], "%B %d, %Y").date()
        if when > date.today():
            raise ValueError("Unexpected future filing date.")
        dated.append((when, row))
    latest = max(when for when, _ in dated)
    choices = [row for when, row in dated if when == latest]
    if len(choices) != 1:
        raise ValueError("The newest filing period contains competing records.")
    # Only an issued, identity-checked certificate can establish the later period.
    # An event on or after the certificate date can still control the result.
    newest = choices[0]
    if newest["type"] not in {"Renewal Registration", "Renewal Registration - EZ",
                              "Application for Registration", "Application for Registration - EZ"}:
        raise ValueError(f'Oklahoma lists {newest["type"]} dated {newest["date"]} '
                         f'(document {newest["document"]}) as the latest filing. '
                         'Review this document before relying on an earlier certificate.')
    if choices[0]["type"] == "Application for Registration - EZ":
        raise ValueError("The newest filing is an EZ application and needs comparison with the full record.")
    return choices[0]


def public_document(number):
    # Only the document the operator's verified detail linked, on the state's public filing host.
    if not re.fullmatch(r"[0-9]{1,16}", number):
        raise ValueError("Invalid state document number.")
    stop = time.monotonic() + 8
    connection = http.client.HTTPSConnection("business.sos.ok.gov", timeout=4)
    try:
        connection.request("GET", f"/CharityDocs/{number}.pdf")
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Oklahoma did not supply the linked certificate.")
        raw = bytearray()
        while part := response.read1(65536):
            raw.extend(part)
            if len(raw) > 8_000_000 or time.monotonic() >= stop:
                raise ValueError("The certificate exceeded the document allowance.")
        if not raw.startswith(b"%PDF-"):
            raise ValueError("The state did not return a PDF certificate.")
        return bytes(raw)
    finally:
        connection.close()


def recover(master, scope, detail, *, fetch=public_document, store=None):
    name = scope["name"]
    visible_ein = str(detail.get("ein") or "").strip()
    if visible_ein and re.sub(r"[^0-9]", "", visible_ein) != re.sub(r"[^0-9]", "", scope["ein"]):
        raise ValueError("The state tax ID does not confirm the entered EIN.")
    identifier = detail.get("identifier")
    expected_name = scope.get("verified_record_name", name) if scope.get("kind") == "ok-first-pass-v1" else name
    if (not isinstance(identifier, str) or not re.fullmatch(r"[0-9]{1,20}", identifier)
            or detail.get("url") != DETAIL_URL + identifier
            or scope["identifier"] and identifier != scope["identifier"]
            or not isinstance(detail.get("name"), str)
            or re.sub(r"[^a-z0-9]", "", detail["name"].lower()) != re.sub(r"[^a-z0-9]", "", expected_name.lower())):
        raise ValueError("The selected filing does not match this Oklahoma check.")
    status = detail.get("status")
    if status not in {"Active", "In Existence", "Expired"}:
        raise ValueError("This registry status needs the complete Oklahoma classification.")
    image = detail.get("image")
    certificate_only = (image is None and scope.get("kind") == "ok-first-pass-v1"
                        and detail.get("capture_error") in ("screenshot_timeout", "layout_changed"))
    if not certificate_only:
        if not isinstance(image, str) or not 0 < len(image) <= 3_000_000:
            raise ValueError("The verified Oklahoma detail image is missing.")
        capture = state_snapshots.asset_for(base64.b64decode(image, validate=True), kind="image", state="OK",
                                            ein=scope["ein"], run_id=scope["id"], source_url=detail["url"],
                                            identifier=identifier, record_name=detail["name"])
        meta, pixels = state_snapshots.validate_asset(capture, state="OK", ein=scope["ein"], run_id=scope["id"])
    rows = detail.get("rows")
    if (status == "Expired" and isinstance(rows, list) and len(rows) == 1
            and isinstance(rows[0], dict) and rows[0].get("type") == "Notice of Registration Exemption"
            and re.fullmatch(r"[0-9]{1,16}", str(rows[0].get("document", "")))
            and datetime.strptime(str(rows[0].get("date", "")), "%B %d, %Y").date() <= date.today()):
        if certificate_only:
            raise ValueError("The Oklahoma detail image timed out. The historical exemption notice requires the registry detail image.")
        note = (f"Oklahoma lists {detail['name']} (filing {identifier}) as Expired. "
                f"Its sole filing is a Notice of Registration Exemption dated {rows[0]['date']}.")
        ref = state_snapshots.archive(capture, state="OK", ein=scope["ein"], run_id=scope["id"], store=store)
        return dict(state="OK", ein=scope["ein"], organization_name=name, status="Delinquent",
                    reason_code="OK_EXPIRED_WITH_HISTORICAL_NOTICE", success=True, comments=note, source_note=note,
                    source_url=detail["url"], matched_registry_identifier=identifier, matched_registry_name=detail["name"],
                    raw_status_text=status, evidence_url=ref["url"], evidence_capture="captured")
    latest = certificate_document(rows)
    def incomplete(reason):
        if scope.get("kind") != "ok-first-pass-v1":
            raise ValueError(reason)
        note = f"Oklahoma filing {identifier} matched {detail['name']}. Document {latest['document']}: {reason}"
        return dict(state="OK", ein=scope["ein"], organization_name=name, status="Unable to Confirm",
                    success=False, reason_code="OK_CERTIFICATE_READ_INCOMPLETE", comments=note, source_note=note,
                    matched_registry_identifier=identifier, matched_registry_name=detail["name"],
                    source_url=f"https://business.sos.ok.gov/CharityDocs/{latest['document']}.pdf")
    try:
        raw = fetch(latest["document"])
    except (TimeoutError, ConnectionError, http.client.IncompleteRead):
        return incomplete("The certificate download was interrupted.")
    reader = PdfReader(io.BytesIO(raw))
    if reader.is_encrypted or str(len(reader.pages)) != latest.get("pages"):
        raise ValueError("The document page count differs from the filing history.")
    # This explicit post-run action can afford a cold start of the existing OCR reader.
    due, reading = master.ok_certificate_expiration(raw, detail["name"], deadline=time.monotonic()+20, first_page_only=True)
    if not due:
        if reading in {"Certificate interpretation allowance exhausted.",
                       "The certificate's identity and stated expiration could not both be confirmed."}:
            return incomplete(reading)
        raise ValueError(f"Oklahoma document {latest['document']}: {reading}")
    if status == "Expired" and due >= date.today():
        raise ValueError(f"Oklahoma filing {identifier} is Expired but document {latest['document']} "
                         f"gives an expiration of {due.isoformat()}. Review the conflicting dates.")
    writer = PdfWriter()
    if not certificate_only:
        writer.add_page(PdfReader(io.BytesIO(state_snapshots.render_pdf(meta,pixels))).pages[0])
    writer.add_page(reader.pages[0])
    first = io.BytesIO()
    writer.write(first)
    selected = "matched the completed registry search" if scope.get("kind") == "ok-first-pass-v1" else "was selected by the user"
    note = (f"Oklahoma filing {identifier} {selected} and lists {detail['name']} as {status}. "
            f"The latest registration certificate, document {latest['document']}, gives an expiration of {due.isoformat()}.")
    capture_note = "Verified entity detail followed by the original first page of its registration certificate."
    if certificate_only:
        explanation = ("The registry detail image moved during capture." if detail["capture_error"] == "layout_changed"
                       else "The registry detail image timed out.")
        capture_note = "Original first page of the Oklahoma registration certificate. " + explanation
        note += " The evidence link opens the state certificate. " + explanation
    asset = state_snapshots.asset_for(first.getvalue(), kind="source_pdf", state="OK", ein=scope["ein"],
                                      run_id=scope["id"], source_url=detail["url"], identifier=identifier,
                                      record_name=detail["name"], organization_name=name, public_text=note,
                                      capture_note=capture_note)
    ref = state_snapshots.archive(asset, state="OK", ein=scope["ein"], run_id=scope["id"], store=store)
    return dict(state="OK", ein=scope["ein"], organization_name=name, status=master.status_from_calendar_date(due),
                reason_code="OK_VERIFIED_CERTIFICATE" if scope.get("kind") == "ok-first-pass-v1" else "OK_USER_SELECTED_VERIFIED_CERTIFICATE", success=True, comments=note, source_note=note,
                source_url=detail["url"], matched_registry_identifier=identifier, matched_registry_name=detail["name"],
                raw_status_text=f"{status} | {latest['document']} | Certificate Expiration Date: {due.isoformat()}",
                evidence_url=ref["url"], evidence_capture="captured")
