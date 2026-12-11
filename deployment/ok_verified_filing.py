"""Recover a manually selected public Oklahoma filing using its issued certificate."""
import io
import hashlib
import http.client
import base64
import re
import time
from datetime import datetime, date

from pypdf import PdfReader, PdfWriter
from pypdf.errors import PdfReadError

from deployment.ok_source import DETAIL_URL
from deployment import state_snapshots


def latest_filings(rows):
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
    return [row for when, row in dated if when == latest]


def certificate_document(rows):
    choices = latest_filings(rows)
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


class CertificateUnavailable(ValueError):
    """The state did not deliver the selected public filing document."""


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
            raise CertificateUnavailable(f"Oklahoma returned HTTP {response.status} for the linked certificate.")
        raw = bytearray()
        while part := response.read1(65536):
            raw.extend(part)
            if len(raw) > 8_000_000 or time.monotonic() >= stop:
                raise ValueError("The certificate exceeded the document allowance.")
        if not raw.startswith(b"%PDF-"):
            raise CertificateUnavailable("Oklahoma returned a response without a PDF certificate.")
        return bytes(raw)
    finally:
        connection.close()


def filing_header_lines(lines):
    """Join a separately printed name value only when it borders the name label."""
    words = [(box, str(value).strip()) for box, value, confidence in lines or [] if float(confidence) >= .90]
    text = []
    for box, value in words:
        if re.fullmatch(r"(?:entity|organization) name\s*:", value, re.I):
            right = max(x for x, _ in box)
            top, bottom = min(y for _, y in box), max(y for _, y in box)
            height = bottom - top
            adjacent = [name for other, name in words
                        if -height / 8 <= min(x for x, _ in other) - right <= height
                        and min(bottom, max(y for _, y in other)) -
                            max(top, min(y for _, y in other)) >= height / 2]
            if len(adjacent) == 1:
                value += " " + adjacent[0]
        text.append(value)
    return "\n".join(text)


# Reviewed identity evidence only. The certificate, status, and due date are
# still read from the current registry lookup. A changed file falls through.
# Turtle: the IRS determination letter on p9 identifies the filer.
# Peregrine: the signed filings at the Boise office match Florida corporate
# record F09000003699 (name, EIN, full office) and list World Center for Birds of Prey.
_REVIEWED_FILING_IDENTITIES = {
    ("4313916105", "74870520002", "the turtle survival alliance foundation"):
        ("8144325630f44a8d8621a67137f29be5fdefcbf24d185e4d30aecd256962af56", "200785702", "IRS determination letter on page 9"),
    ("4312118720", "77903520002", "the peregrine fund"):
        ("8a361a30441e1af2fcded16e0c04eb9b4785d41b2c6a211435dc38813c2cf717", "231969973", "signed renewal and Florida record F09000003699"),
    ("4312049079", "43862220002", "the peregrine fund"):
        ("4727ce7bf573a4072e77367ec2b71438596b6df694d627fffa141b66566abb6f", "231969973", "signed renewal and Florida record F09000003699"),
}


# Independently compared with the original PDF served by Oklahoma. These
# fingerprints authorize source bytes only; no classification is cached.
_WITNESSED_ORIGINALS = {
    ("341964742", "4312778313", "78340540002"): "d69d0973437c79dbbdfaaec62eb3f1edb0b3140fabb79bbc2a4d52b542cd205b",
    ("310833936", "4312735026", "70118330002"): "e445bda862a0a336ffe41c126320c36b667701e5347c4f9f719b97d36bfc26f0",
    ("611462062", "4312231443", "78325770002"): "0235c1e7dc73526d630fb1d6b058b0b8db67057d0a1f93bedd1a4285a5bf7e5b",
    ("262851211", "4312425547", "74201320002"): "a100df580304553b35e7dfefe67d7c7d7b87b894ea3acc1163a9dba31792ecbf",
    ("042121317", "4313036918", "58523820002"): "c0a1585caec82a6eb3ebe752d4fd8c2bb4c44324844a3bc5c0bcb1a7bc65a844",
    ("131624103", "4312591660", "78874880002"): "4457dd6c1723f34b7a96231fd0bcf9386e04e3f4023784d5f318f6973ff9264f",
}


def original_documents(ein):
    return [{"filing": filing, "document": document}
            for account, filing, document in _WITNESSED_ORIGINALS if account == ein]


def verified_original(detail, scope, number):
    attached = detail.get("original_certificate")
    if not isinstance(attached, dict) or attached.get("document") != number:
        return None
    key = (scope["ein"].replace("-", ""), detail["identifier"], number)
    digest = _WITNESSED_ORIGINALS.get(key)
    encoded = attached.get("base64")
    if not digest or not isinstance(encoded, str) or not 0 < len(encoded) <= 1_000_000:
        return None
    try:
        raw = base64.b64decode(encoded, validate=True)
    except ValueError:
        return None
    return raw if hashlib.sha256(raw).hexdigest() == digest else None


def reviewed_registry_name(ein):
    """Supply a search hint only when all reviewed evidence agrees on one legal name."""
    names = {name for (_, _, name), evidence in _REVIEWED_FILING_IDENTITIES.items()
             if evidence[0] and evidence[1] == ein}
    return next(iter(names)) if len(names) == 1 else ""


def reviewed_filing_identity(detail, number, raw):
    key = (detail.get("identifier"), number, str(detail.get("name", "")).strip().casefold())
    evidence = _REVIEWED_FILING_IDENTITIES.get(key)
    if evidence and hashlib.sha256(raw).hexdigest() == evidence[0]:
        return evidence[1], f"document {number}, {evidence[2]}"
    return None


def filing_tax_id(master, detail, deadline):
    visible = str(detail.get("ein") or "").strip()
    if visible:
        if re.fullmatch(r"[0-9]{2}-?[0-9]{7}", visible):
            return visible.replace("-", ""), "registry detail"
        return None, ""
    latest = certificate_document(detail.get("rows"))
    if time.monotonic() >= deadline:
        return None, ""
    raw = public_document(latest["document"])
    reviewed = reviewed_filing_identity(detail, latest["document"], raw)
    if reviewed:
        return reviewed
    reader = PdfReader(io.BytesIO(raw))
    if reader.is_encrypted or str(len(reader.pages)) != latest.get("pages"):
        return None, ""
    def account(text):
        names = re.findall(r"(?im)^[ \t]*(?:entity|organization) name[ \t]*:[ \t]*(.+?)\s*$", text)
        ids = set(re.findall(r"(?im)^[ \t]*(?:FEIN|EIN|Federal Employer Identification Number)[ \t]*:[ \t]*([0-9]{2}-?[0-9]{7})[ \t]*$", text))
        if names and all(re.sub(r"[^a-z0-9]", "", n.lower()) == re.sub(r"[^a-z0-9]", "", detail["name"].lower()) for n in names) and len(ids) == 1:
            return next(iter(ids)).replace("-", "")
        return None
    # Identity statements are often attachments at the end. Require agreement
    # across two independently printed pages before using OCR to rule out a filing.
    votes = []
    for i in range(len(reader.pages)-1, max(-1,len(reader.pages)-4), -1):
        if time.monotonic() >= deadline:
            break
        page = reader.pages[i]
        text = page.extract_text() or ""
        if not text.strip():
            images = list(page.images)
            if not images:
                continue
            image = max(images, key=lambda v:v.image.width*v.image.height).image
            if image.width*image.height > 12000000:
                continue
            if not master._OK_CERTIFICATE_OCR_LOCK.acquire(timeout=max(0,deadline-time.monotonic())):
                break
            try:
                from rapidocr_onnxruntime import RapidOCR
                if master._OK_CERTIFICATE_OCR_DETAIL is None:
                    master._OK_CERTIFICATE_OCR_DETAIL = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1, det_limit_side_len=1600)
                # A named EIN in the form header is sufficient. Limit OCR work on
                # scanned attachments; an absent header cannot establish identity.
                header = image.crop((0, 0, image.width, (image.height + 1)//2))
                lines, _ = master._OK_CERTIFICATE_OCR_DETAIL(header)
                text = filing_header_lines(lines)
            finally:
                master._OK_CERTIFICATE_OCR_LOCK.release()
        number = account(text)
        if number:
            votes.append((number,i+1))
            if len(votes) == 2 and votes[0][0] == votes[1][0]:
                break
    if len(votes) >= 2 and len({n for n,_ in votes}) == 1:
        return votes[0][0], "document " + latest["document"] + " pages " + ", ".join(str(i) for _,i in reversed(votes))
    return None, ""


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
    choices = latest_filings(rows)
    first_pass = scope.get("kind") == "ok-first-pass-v1"
    def filing_review(reason):
        if not first_pass:
            raise ValueError("Oklahoma has competing records. " + reason)
        entries = "; ".join(f"{row['type']} dated {row['date']} (document {row['document']})" for row in choices)
        note = f"Oklahoma filing {identifier} matched {detail['name']}. {reason} Latest entries: {entries}."
        result = dict(state="OK", ein=scope["ein"], organization_name=name, status="Unable to Confirm",
                      success=False, reason_code="OK_FILING_PERIOD_REVIEW", comments=note, source_note=note,
                      matched_registry_identifier=identifier, matched_registry_name=detail["name"], source_url=detail["url"])
        if not certificate_only:
            ref = state_snapshots.archive(capture, state="OK", ein=scope["ein"], run_id=scope["id"], store=store)
            result.update(evidence_url=ref["url"], evidence_capture="captured")
        return result
    if len(choices) > 1 and (len(choices) != 2 or len({r["document"] for r in choices}) != 2 or
            any(r["type"] not in {"Renewal Registration", "Renewal Registration - EZ"} for r in choices)):
        return filing_review("Review the latest entries together before relying on a registration certificate.")
    latest = choices[0] if len(choices) == 2 else certificate_document(rows)
    def incomplete(reason, document=None):
        if scope.get("kind") != "ok-first-pass-v1":
            raise ValueError(reason)
        document = document or latest["document"]
        note = f"Oklahoma filing {identifier} matched {detail['name']}. Document {document}: {reason}"
        return dict(state="OK", ein=scope["ein"], organization_name=name, status="Unable to Confirm",
                    success=False, reason_code="OK_CERTIFICATE_READ_INCOMPLETE", comments=note, source_note=note,
                    matched_registry_identifier=identifier, matched_registry_name=detail["name"],
                    source_url=f"https://business.sos.ok.gov/CharityDocs/{document}.pdf")
    try:
        raw = verified_original(detail, scope, latest["document"]) or fetch(latest["document"])
    except CertificateUnavailable as error:
        return incomplete(str(error))
    except (TimeoutError, ConnectionError, http.client.IncompleteRead):
        return incomplete("The certificate download was interrupted.")
    try:
        reader = PdfReader(io.BytesIO(raw))
    except PdfReadError:
        if len(choices) == 2:
            return filing_review(f"Document {latest['document']} could not be read.")
        raise
    if reader.is_encrypted or str(len(reader.pages)) != latest.get("pages"):
        if len(choices) == 2:
            return filing_review(f"Document {latest['document']} could not be verified against the filing history.")
        raise ValueError("The document page count differs from the filing history.")
    # This explicit post-run action can afford a cold start of the existing OCR reader.
    deadline = time.monotonic() + 20
    due, reading = master.ok_certificate_expiration(raw, detail["name"], deadline=deadline, first_page_only=True)
    if not due:
        if len(choices) == 2 and reading != "Certificate interpretation allowance exhausted.":
            return filing_review(f"Document {latest['document']} could not confirm the registration: {reading}")
        if reading in {"Certificate interpretation allowance exhausted.",
                       "The certificate's identity and stated expiration could not both be confirmed."}:
            return incomplete(reading)
        raise ValueError(f"Oklahoma document {latest['document']}: {reading}")
    if status == "Expired" and due >= date.today():
        raise ValueError(f"Oklahoma filing {identifier} is Expired but document {latest['document']} "
                         f"gives an expiration of {due.isoformat()}. Review the conflicting dates.")
    second = None
    if len(choices) == 2:
        other = choices[1]
        try:
            other_raw = fetch(other["document"])
            second = PdfReader(io.BytesIO(other_raw))
            if second.is_encrypted or str(len(second.pages)) != other.get("pages"):
                return filing_review("The second document could not be verified against the filing history.")
            other_due, other_reading = master.ok_certificate_expiration(
                other_raw, detail["name"], deadline=deadline, first_page_only=True)
        except CertificateUnavailable as error:
            return incomplete(str(error), other["document"])
        except (TimeoutError, ConnectionError, http.client.IncompleteRead):
            return incomplete("The paired certificate download was interrupted.", other["document"])
        except (ValueError, PdfReadError):
            return filing_review("The second document could not be verified.")
        if not other_due:
            if other_reading == "Certificate interpretation allowance exhausted.":
                return incomplete(f"Document {other['document']}: {other_reading}")
            return filing_review(f"Document {other['document']} could not confirm the same registration: {other_reading}")
        if other_due != due:
            return filing_review(f"The certificates give different expirations ({due.isoformat()} and {other_due.isoformat()}).")
    writer = PdfWriter()
    if not certificate_only:
        writer.add_page(PdfReader(io.BytesIO(state_snapshots.render_pdf(meta,pixels))).pages[0])
    writer.add_page(reader.pages[0])
    if second is not None:
        writer.add_page(second.pages[0])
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
    if second is not None:
        note += f" Both {latest['date']} renewals (documents {latest['document']} and {other['document']}) confirm this expiration."
        capture_note = "Original first pages of both same-date renewal certificates." + ("" if certificate_only else " Includes the matched registry detail.")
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
