"""Recover a manually selected public Oklahoma filing using its issued certificate."""
import io
import hashlib
import json
import os
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils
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
        # A zero-page trade-name index entry is not a registration action.
        if when > date.today() and kind == "Trade Name Report" and str(row.get("pages")) == "0":
            continue
        if when > date.today():
            raise ValueError("Unexpected future filing date.")
        dated.append((when, row))
    if not dated:
        raise ValueError("No dated registration filing was available.")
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


def control_sheet_tax_id(lines, registry_name, width, height, *, name_lines=()):
    """Read the charity header, never a fundraiser's name/EIN in its table.

    The control-sheet template prints its charity identifier at upper right
    and charity name below the statement heading. Continuation sheets with
    blank headers cannot supply another identity vote.
    """
    words = [(box, str(value).strip()) for box, value, confidence in lines or []
             if float(confidence) >= .90]
    key = lambda value: re.sub(r'[^a-z0-9]', '', value.casefold())
    if not any(key(value) == 'controlsheet' and max(y for _, y in box) < height*.05
               for box, value in words):
        return None
    if not any('urscomplianceservices' in key(value) for _, value in words):
        return None
    if not any('professional' in key(value) and 'coventurers' in key(value)
               and min(y for _, y in box) < height*.07 for box, value in words):
        return None
    identifiers = [value.replace('-', '') for box, value in words
                   if re.fullmatch(r'[0-9]{2}-?[0-9]{7}', value)
                   and min(x for x, _ in box) > width*.60
                   and max(y for _, y in box) < height*.05]
    names = [value for box, value in words
             if min(x for x, _ in box) < width*.60
             and min(y for _, y in box) >= height*.08
             and max(y for _, y in box) <= height*.105
             and key(value) == key(registry_name)]
    # A short typed name can overlap the italic instruction immediately above
    # it. Re-reading only that original field keeps the instruction out of OCR.
    # The independent header anchors and upper-right EIN remain mandatory.
    if not names and len(name_lines or ()) == 1:
        _, value, confidence = name_lines[0]
        if float(confidence) >= .90 and key(str(value)) == key(registry_name):
            names = [str(value)]
    return identifiers[0] if len(identifiers) == 1 and len(names) == 1 else None


def read_line_again(engine, image, box):
    """Read the original line pixels at native size, with room for italic glyphs."""
    xs, ys = zip(*box)
    crop = image.crop((max(0, int(min(xs))-10), max(0, int(min(ys))-10),
                       min(image.width, int(max(xs))+10), min(image.height, int(max(ys))+10)))
    lines, _ = engine(crop)
    if lines and len(lines) == 1 and float(lines[0][2]) >= .90:
        return str(lines[0][1]).strip()
    return ""


_APPLICATION_IDENTITY_OCR = None


def bounded_native_reader():
    """Called under the existing Oklahoma OCR lock; keep small crops native."""
    global _APPLICATION_IDENTITY_OCR
    if _APPLICATION_IDENTITY_OCR is None:
        from rapidocr_onnxruntime import RapidOCR
        _APPLICATION_IDENTITY_OCR = RapidOCR(
            intra_op_num_threads=1, inter_op_num_threads=1,
            det_limit_type='max', det_limit_side_len=1600)
    return _APPLICATION_IDENTITY_OCR


def certificate_identity_reread(image, lines, deadline):
    """Re-read original name lines between the certificate's printed anchors.

    No expected organization spelling is supplied to this reader. Low-confidence
    whole-page glyphs must be confirmed by a separate native-pixel field read.
    """
    before = [(i, box) for i, (box, value, confidence) in enumerate(lines or [])
              if float(confidence) >= .90 and re.search(r'Registration\s*of\s*$', str(value), re.I)]
    after = [(i, box) for i, (box, value, confidence) in enumerate(lines or [])
             if float(confidence) >= .90 and re.match(r'\s*has\s*been\s*filed\b', str(value), re.I)]
    if len(before) != 1 or len(after) != 1 or time.monotonic() >= deadline:
        return {}
    low = max(y for _, y in before[0][1])
    high = min(y for _, y in after[0][1])
    fields = [(i, box) for i, (box, _, _) in enumerate(lines or [])
              if min(y for _, y in box) > low and max(y for _, y in box) < high]
    if not 1 <= len(fields) <= 3:
        return {}
    # Read the complete bounded name field together, including wrapped names.
    # A tight single-line crop can omit adjacent glyph context in this template.
    xs = [x for _, box in fields for x, _ in box]
    ys = [y for _, box in fields for _, y in box]
    crop = image.crop((max(0, int(min(xs))-10), max(0, int(min(ys))-10),
                       min(image.width, int(max(xs))+10), min(image.height, int(max(ys))+10)))
    fresh, _ = bounded_native_reader()(crop)
    if (time.monotonic() >= deadline or not fresh or len(fresh) != len(fields)
            or any(float(row[2]) < .90 for row in fresh)):
        return {}
    ordered = sorted(fields, key=lambda item: min(y for _, y in item[1]))
    readings = sorted(fresh, key=lambda row: min(y for _, y in row[0]))
    return {i: str(row[1]).strip() for (i, _), row in zip(ordered, readings)}


def registration_application_identity(master, reader, identifier, document, deadline):
    """Read only the linked packet's labeled first application page.

    Some state packets have a correctly named certificate attached to another
    charity's application. A certificate name alone cannot resolve those pairs.
    The older paper form prints its EIN just above/right of question one.
    Unknown layouts and unreadable fields remain unresolved.
    """
    if len(reader.pages) < 2 or time.monotonic() >= deadline:
        return None
    images = list(reader.pages[1].images)
    if len(images) != 1 or images[0].image.width * images[0].image.height > 12_000_000:
        return None
    if not master._OK_CERTIFICATE_OCR_LOCK.acquire(timeout=max(0, deadline-time.monotonic())):
        return None
    try:
        engine = bounded_native_reader()
        image = images[0].image
        width, height = image.size
        # Read the filed header, document barcode value, form heading and
        # question-one fields from this known paper layout. Keep original
        # coordinates and confidence; no value is supplied for an absent field.
        lines = []
        for left, top, right, bottom in [(0, 0, 1, .085), (0, .14, .35, .215),
                                         (0, .20, 1, .28), (0, .315, 1, .405)]:
            if time.monotonic() >= deadline:
                return None
            x, y = round(width*left), round(height*top)
            found, _ = engine(image.crop((x, y, round(width*right), round(height*bottom))))
            lines.extend(([[px+x, py+y] for px, py in box], value, confidence)
                         for box, value, confidence in found or [])
        words = [(box, str(value).strip()) for box, value, confidence in lines or []
                 if float(confidence) >= .90]
        key = lambda value: re.sub(r'[^a-z0-9]', '', value.casefold())
        agency = 'oklahomasecretaryofstate'
        if not any(key(value) == agency for _, value in words):
            # Older stamped lettering can need a native-size isolated reread.
            # The second read still requires the normal confidence threshold.
            headers = [box for box, value, _ in lines if key(str(value)) == agency]
            if len(headers) == 1:
                fresh = read_line_again(engine, image, headers[0])
                if key(fresh) == agency:
                    words.append((headers[0], fresh))
        if (not any(key(value) == 'registrationstatementofcharitableorganization' for _, value in words)
                or not any(key(value) == agency for _, value in words)
                or not any(re.search(r'FILED.*Secretary\s*of\s*State\s*#\s*'
                                     + re.escape(identifier) + r'\b', value, re.I)
                           for _, value in words)
                or sum(value == document for _, value in words) != 1):
            return None
        labels = [box for box, value in words
                  if key(value) == 'thelegalnameofthecharitableorganization']
        if len(labels) != 1:
            return None
        label = labels[0]
        top, bottom = min(y for _, y in label), max(y for _, y in label)
        names = [value for box, value in words
                 if min(y for _, y in box) > bottom
                 and max(y for _, y in box) < bottom + height*.04
                 and min(x for x, _ in box) < width*.5
                 and not re.fullmatch(r'[0-9]+\.?', value)]
        ids = [(box, value) for box, value in words
               if re.fullmatch(r'[0-9]{2}-?[0-9]{7}', value)
               and min(x for x, _ in box) >= width*.5
               and min(y for _, y in box) >= top-height*.04
               and max(y for _, y in box) <= bottom]
        if len(names) != 1 or len(ids) > 1 or time.monotonic() >= deadline:
            return None
        ein = None
        if ids:
            box, value = ids[0]
            reread = read_line_again(engine, image, box)
            if (not re.fullmatch(r'[0-9]{2}-?[0-9]{7}', reread)
                    or reread.replace('-', '') != value.replace('-', '')
                    or time.monotonic() >= deadline):
                return None
            ein = value.replace('-', '')
        return {'name': names[0], 'ein': ein, 'page': 1}
    finally:
        master._OK_CERTIFICATE_OCR_LOCK.release()


def application_office(master, scope, detail, offices, deadline):
    """Confirm the labeled legal name and office on the linked electronic filing."""
    if not offices or detail.get("ein") or time.monotonic() >= deadline:
        return False
    latest = certificate_document(detail["rows"])
    raw = verified_original(detail, scope, latest["document"])
    if not raw:
        return False
    reader = PdfReader(io.BytesIO(raw))
    if reader.is_encrypted or str(len(reader.pages)) != latest.get("pages") or len(reader.pages) < 2:
        return False
    images = list(reader.pages[1].images)
    if len(images) != 1 or images[0].image.width * images[0].image.height > 12_000_000:
        return False
    if not master._OK_CERTIFICATE_OCR_LOCK.acquire(timeout=max(0, deadline-time.monotonic())):
        return False
    try:
        if time.monotonic() >= deadline:
            return False
        from rapidocr_onnxruntime import RapidOCR
        if master._OK_CERTIFICATE_OCR is None:
            master._OK_CERTIFICATE_OCR = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1)
        engine = master._OK_CERTIFICATE_OCR
        image = images[0].image
        lines, _ = engine(image)
        # Preserve positions: dropping a low-confidence field could bind the next value.
        fields = [str(t).strip() if float(c) >= .90 else "" for _,t,c in lines or []]
        keys = [re.sub(r"[^a-z0-9]", "", t.lower()) for t in fields]
        legal = "thelegalnameofthecharitableorganization"
        street = "thestreetaddressofthecharitableorganization"
        if keys.count(legal) != 1 or keys.count(street) != 1:
            return False
        n, a = keys.index(legal), keys.index(street)
        if (n+1 >= a or keys[n+1] != re.sub(r"[^a-z0-9]", "", detail["name"].lower())
                or keys[a+1:a+2] != ["address"] or keys[a+3:a+6] != ["city","state","zip"]
                or len(fields) < a+9 or time.monotonic() >= deadline):
            return False
        city, state, zip_code = fields[a+6:a+9]
        candidates = [r for r in offices if city.casefold() == r["city"].strip().casefold()
                      and state.upper() == r["state"].strip().upper()
                      and re.fullmatch(r"\d{5}(?:-\d{4})?", zip_code)
                      and zip_code[:5] == r["postal_code"][:5]]
        if not candidates:
            return False
        address = read_line_again(engine, image, lines[a+2][0])
        return (time.monotonic() < deadline and bool(re.match(r"^\d+\s+\S", address))
                and any(master.registry_street_key(address) == master.registry_street_key(r["street"])
                        for r in candidates))
    finally:
        master._OK_CERTIFICATE_OCR_LOCK.release()


def enrolled_source_keys():
    return os.environ.get("CC_OK_SOURCE_PUBLIC_KEYS", "").split()


def verified_original(detail, scope, number):
    """Only an enrolled connector can attest a source read for this signed lookup."""
    keys = enrolled_source_keys()
    if not keys or not scope or not scope.get("id"):
        return None
    attachments = detail.get("source_originals")
    if not isinstance(attachments, list) or len(attachments) > 2:
        return None
    for entry in attachments:
        if not isinstance(entry, dict) or entry.get("document") != number or entry.get("key") not in keys:
            continue
        encoded = entry.get("base64")
        if not isinstance(encoded, str) or not 0 < len(encoded) <= 4_000_000:
            continue
        try:
            raw = base64.b64decode(encoded, validate=True)
            sig = base64.b64decode(entry["signature"], validate=True)
            if len(sig) != 64 or not raw.startswith(b"%PDF-"):
                continue
            point = base64.b64decode(entry["key"], validate=True)
            public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point)
            fields = ["ok-source-v1", scope["id"], scope["ein"].replace("-", ""), detail["identifier"],
                      detail["url"], detail["name"], detail["status"], detail.get("ein") or "", detail.get("address") or "",
                      [[r[k] for k in ("document", "type", "date", "pages")] for r in detail["rows"]],
                      number, hashlib.sha256(raw).hexdigest()]
            payload = json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode()
            signature = utils.encode_dss_signature(int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big"))
            public.verify(signature, payload, ec.ECDSA(hashes.SHA256()))
            return raw
        except (InvalidSignature, ValueError, TypeError, KeyError):
            continue
    return None


_CONTROL_SHEET_OCR = None


def filing_tax_id(master, detail, deadline, *, scope=None, control_headers=False):
    global _CONTROL_SHEET_OCR
    visible = str(detail.get("ein") or "").strip()
    if visible:
        if re.fullmatch(r"[0-9]{2}-?[0-9]{7}", visible):
            return visible.replace("-", ""), "registry detail"
        return None, ""
    latest = certificate_document(detail.get("rows"))
    if time.monotonic() >= deadline:
        return None, ""
    raw = verified_original(detail, scope, latest["document"]) or public_document(latest["document"])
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
    for i in range(len(reader.pages)-1, max(-1,len(reader.pages)-(7 if control_headers else 4)), -1):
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
                if control_headers:
                    if _CONTROL_SHEET_OCR is None:
                        # Do not enlarge a short control-sheet header to1600px
                        # high. The existing general-form reader is separate.
                        _CONTROL_SHEET_OCR = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1,
                                                     det_limit_type='max', det_limit_side_len=1600)
                    header = image.crop((0, 0, image.width, round(image.height*.105)))
                    lines, _ = _CONTROL_SHEET_OCR(header)
                    control = control_sheet_tax_id(lines, detail['name'], image.width, image.height)
                    if (not control and time.monotonic() < deadline
                            and any('professional' in str(value).casefold()
                                    and 'co-venturers' in str(value).casefold()
                                    for _, value, confidence in lines or [] if float(confidence) >= .90)):
                        field = image.crop((round(image.width*.125), round(image.height*.085),
                                            round(image.width*.50), round(image.height*.103)))
                        name_lines, _ = _CONTROL_SHEET_OCR(field)
                        control = control_sheet_tax_id(lines, detail['name'], image.width, image.height,
                                                       name_lines=name_lines)
                    text = ('Entity Name: ' + detail['name'] + '\nFEIN: ' + control
                            if control else filing_header_lines(lines))
                else:
                    # Preserve the established reader, crop and page bound for
                    # other source forms; native-size OCR misses small fields.
                    if master._OK_CERTIFICATE_OCR_DETAIL is None:
                        master._OK_CERTIFICATE_OCR_DETAIL = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1,
                                                                    det_limit_side_len=1600)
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


def recover(master, scope, detail, *, fetch=public_document, store=None, deadline=None, identity_pages=()):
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
    first_pass = scope.get("kind") == "ok-first-pass-v1"
    if not isinstance(status, str) or not status.strip() or len(status) > 100:
        raise ValueError("The matched Oklahoma filing did not display a readable status.")
    if not first_pass and status not in {"Active", "In Existence", "Expired"}:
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
    if status not in {"Active", "In Existence", "Expired"}:
        # Use only the selected entity's status field. A historical cancellation
        # elsewhere on the page cannot override the current registration.
        terminal = status.strip().casefold() in {
            "withdrawn", "terminated", "canceled", "cancelled", "closed", "dissolved", "revoked", "inactive"
        }
        note = f"Oklahoma lists {detail['name']} (filing {identifier}) as {status}."
        if not terminal:
            note += " Review the displayed status and filing history to confirm the registration outcome."
        result = dict(state="OK", ein=scope["ein"], organization_name=name,
                      status="Closed / Withdrawn / Canceled" if terminal else "Unable to Confirm",
                      reason_code="OK_TERMINAL_FILING_STATUS" if terminal else "OK_FILING_PERIOD_REVIEW",
                      success=terminal, matched_registry_identifier=identifier, matched_registry_name=detail["name"],
                      raw_status_text=status, source_url=detail["url"], source_note=note, comments=note)
        if not certificate_only:
            ref = state_snapshots.archive(capture, state="OK", ein=scope["ein"], run_id=scope["id"], store=store)
            result.update(evidence_url=ref["url"], evidence_capture="captured")
        return result
    if (status == "Expired" and isinstance(rows, list) and len(rows) == 1
            and isinstance(rows[0], dict) and rows[0].get("type") == "Notice of Registration Exemption"
            and re.fullmatch(r"[0-9]{1,16}", str(rows[0].get("document", "")))
            and datetime.strptime(str(rows[0].get("date", "")), "%B %d, %Y").date() <= date.today()):
        if certificate_only:
            reason = "moved during capture" if detail["capture_error"] == "layout_changed" else "timed out"
            raise ValueError(f"The Oklahoma detail image {reason}. The historical exemption notice requires the registry detail image.")
        note = (f"Oklahoma lists {detail['name']} (filing {identifier}) as Expired. "
                f"Its sole filing is a Notice of Registration Exemption dated {rows[0]['date']}.")
        ref = state_snapshots.archive(capture, state="OK", ein=scope["ein"], run_id=scope["id"], store=store)
        return dict(state="OK", ein=scope["ein"], organization_name=name, status="Delinquent",
                    reason_code="OK_EXPIRED_WITH_HISTORICAL_NOTICE", success=True, comments=note, source_note=note,
                    source_url=detail["url"], matched_registry_identifier=identifier, matched_registry_name=detail["name"],
                    raw_status_text=status, evidence_url=ref["url"], evidence_capture="captured")
    choices = latest_filings(rows)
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
        result = dict(state="OK", ein=scope["ein"], organization_name=name, status="Unable to Confirm",
                    success=False, reason_code="OK_CERTIFICATE_READ_INCOMPLETE", comments=note, source_note=note,
                    matched_registry_identifier=identifier, matched_registry_name=detail["name"],
                    source_url=f"https://business.sos.ok.gov/CharityDocs/{document}.pdf")
        if not certificate_only and (store or state_snapshots.STORE_OVERRIDE.get() or state_snapshots.STORE):
            try:
                ref = state_snapshots.archive(capture, state="OK", ein=scope["ein"], run_id=scope["id"], store=store)
                result.update(evidence_url=ref["url"], evidence_capture="captured")
            except (RuntimeError, OSError):
                result["evidence_capture"] = "unavailable"
        return result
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
    deadline = min(deadline, time.monotonic()+20) if deadline is not None else time.monotonic()+20
    second = None
    paired_selection = None
    if len(choices) == 2:
        other = choices[1]
        try:
            other_raw = verified_original(detail, scope, other["document"]) or fetch(other["document"])
            second = PdfReader(io.BytesIO(other_raw))
            if second.is_encrypted or str(len(second.pages)) != other.get("pages"):
                return filing_review("The second document could not be verified against the filing history.")
        except CertificateUnavailable as error:
            return incomplete(str(error), other["document"])
        except (TimeoutError, ConnectionError, http.client.IncompleteRead):
            return incomplete("The paired certificate download was interrupted.", other["document"])
        except (ValueError, PdfReadError):
            return filing_review("The second document could not be verified.")
        applications = [registration_application_identity(master, pdf, identifier, row['document'], deadline)
                        for pdf, row in [(reader, latest), (second, other)]]
        if time.monotonic() >= deadline:
            return incomplete("Certificate interpretation allowance exhausted while checking the paired applications.")
        target = re.sub(r'[^0-9]', '', scope['ein'])
        matches = [i for i, app in enumerate(applications) if app and app['ein'] == target
                   and master.ok_certificate_name_matches(app['name'], detail['name'])]
        if len(matches) == 1:
            selected = matches[0]
            excluded = applications[1-selected]
            if excluded and excluded['ein'] and excluded['ein'] != target:
                if selected:
                    if identity_pages:
                        return filing_review("The supplied identity pages belong to the other document; compare the original applications.")
                    latest, other = other, latest
                    reader, second = second, reader
                    raw, other_raw = other_raw, raw
                paired_selection = {'matched': applications[selected], 'excluded': excluded}
    # After two explicit application EINs distinguish the entities, only the
    # matched entity's certificate can control its deadline. Preserve the other
    # original without spending the interpretation budget reading its date.
    due, reading = master.ok_certificate_expiration(raw, detail["name"], deadline=deadline, first_page_only=True)
    if not due:
        if len(choices) == 2 and reading != "Certificate interpretation allowance exhausted.":
            return filing_review(f"Document {latest['document']} could not confirm the registration: {reading}")
        if reading in {"Certificate interpretation allowance exhausted.",
                       "The certificate's identity and stated expiration could not both be confirmed."}:
            return incomplete(reading)
        raise ValueError(f"Oklahoma document {latest['document']}: {reading}")
    if second is not None and not paired_selection:
        try:
            other_due, other_reading = master.ok_certificate_expiration(
                other_raw, detail["name"], deadline=deadline, first_page_only=True)
        except (ValueError, PdfReadError):
            return filing_review("The second document could not be verified.")
        if not other_due:
            if other_reading == "Certificate interpretation allowance exhausted.":
                return incomplete(f"Document {other['document']}: {other_reading}")
            return filing_review(f"Document {other['document']} could not confirm the same registration: {other_reading}")
        if other_due != due:
            return filing_review("The certificates give different expirations and the attached applications do not establish one matching EIN/name and a different competing EIN.")
    if status == "Expired" and due > date.today():
        raise ValueError(f"Oklahoma filing {identifier} is Expired but document {latest['document']} "
                         f"gives an expiration of {due.isoformat()}. Review the conflicting dates.")
    writer = PdfWriter()
    if not certificate_only:
        writer.add_page(PdfReader(io.BytesIO(state_snapshots.render_pdf(meta,pixels))).pages[0])
    writer.add_page(reader.pages[0])
    # The caller supplied these page indices only after two matching named-EIN
    # source reads. Retain those original pages alongside the certificate.
    if (not isinstance(identity_pages, tuple) or len(identity_pages) > 6
            or any(type(i) is not int or not 0 < i < len(reader.pages) for i in identity_pages)):
        raise ValueError('The identity evidence pages do not belong to this filing.')
    for index in dict.fromkeys(identity_pages):
        writer.add_page(reader.pages[index])
    if paired_selection and 1 not in identity_pages:
        writer.add_page(reader.pages[1])
    if second is not None:
        writer.add_page(second.pages[0])
        if paired_selection:
            writer.add_page(second.pages[1])
    first = io.BytesIO()
    writer.write(first)
    selected = "matched the completed registry search" if scope.get("kind") == "ok-first-pass-v1" else "was selected by the user"
    note = (f"Oklahoma filing {identifier} {selected} and lists {detail['name']} as {status}. "
            f"The latest registration certificate, document {latest['document']}, gives an expiration of {due.isoformat()}.")
    final_status = master.status_from_calendar_date(due)
    if status == "Expired" and due == date.today():
        # An explicit expiry on the certificate's own expiration day is not a
        # future-period conflict. Use the master's existing adverse-status rule.
        final_status = master.licensed_charity_status(status, due)
        note += (" The registry already reports Expired on the certificate's expiration date; "
                 "CharityClarity therefore reports Delinquent from that explicit state status.")
    capture_note = "Verified entity detail followed by the original first page of its registration certificate."
    if certificate_only:
        explanation = ("The registry detail image moved during capture." if detail["capture_error"] == "layout_changed"
                       else "The registry detail image timed out.")
        capture_note = "Original first page of the Oklahoma registration certificate. " + explanation
        note += " The evidence link opens the state certificate. " + explanation
    if second is not None:
        if paired_selection:
            note += (f" Its attached application confirms {paired_selection['matched']['name']} and EIN {target}. "
                     f"The other same-date certificate, document {other['document']}, is attached to an application for "
                     f"{paired_selection['excluded']['name']}"
                     + (f" (EIN {paired_selection['excluded']['ein']})" if paired_selection['excluded']['ein'] else "")
                     + "; that document does not determine this organization's deadline. Both original certificates and application identity pages are retained.")
            capture_note = "Original certificates and application identity pages for both same-date documents." + ("" if certificate_only else " Includes the matched registry detail.")
        else:
            note += f" Both {latest['date']} renewals (documents {latest['document']} and {other['document']}) confirm this expiration."
            capture_note = "Original first pages of both same-date renewal certificates." + ("" if certificate_only else " Includes the matched registry detail.")
    asset = state_snapshots.asset_for(first.getvalue(), kind="source_pdf", state="OK", ein=scope["ein"],
                                      run_id=scope["id"], source_url=detail["url"], identifier=identifier,
                                      record_name=detail["name"], organization_name=name, public_text=note,
                                      capture_note=capture_note)
    ref = state_snapshots.archive(asset, state="OK", ein=scope["ein"], run_id=scope["id"], store=store)
    return dict(state="OK", ein=scope["ein"], organization_name=name, status=final_status,
                reason_code="OK_VERIFIED_CERTIFICATE" if scope.get("kind") == "ok-first-pass-v1" else "OK_USER_SELECTED_VERIFIED_CERTIFICATE", success=True, comments=note, source_note=note,
                source_url=detail["url"], matched_registry_identifier=identifier, matched_registry_name=detail["name"],
                computed_due_date=due.isoformat(), raw_status_text=f"{status} | {latest['document']} | Certificate Expiration Date: {due.isoformat()}",
                evidence_url=ref["url"], evidence_capture="captured")
