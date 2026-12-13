"""Per-organization replay through the real classifier and original-PDF archive."""
import io
import base64
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
from reportlab.pdfgen import canvas
from PIL import Image, ImageDraw

import registry_snapshot_server as master
from deployment import ok_verified_filing as ok
from deployment.state_snapshots import SQLiteStore, saved_pdf
from deployment.staging_workflows import public_result


def certificate(name, expiry='February 14, 2024'):
    buffer = io.BytesIO()
    doc = canvas.Canvas(buffer)
    for i, line in enumerate(["CERTIFICATE OF REGISTRATION", "Registration of", name,
                              "has been filed", f"will expire on {expiry}"]):
        doc.drawString(12, 750 - 18*i, line)
    doc.save()
    return buffer.getvalue()


def case(name, ein, number="4313036918"):
    row = dict(document="58523820002", type="Renewal Registration", date="February 14, 2023", pages="1")
    visual = Image.new("RGB", (680,390), "white")
    ImageDraw.Draw(visual).text((25,25), name+" "+number+" Expired", fill="black")
    pixels = io.BytesIO()
    visual.save(pixels, format="JPEG")
    detail = dict(url=ok.DETAIL_URL+number, identifier=number, name=name, status="Expired", rows=[row],
                  image=base64.b64encode(pixels.getvalue()).decode())
    scope = dict(id="test-ok-run-000000000000", name=name, ein=ein, identifier=number)
    return scope, detail


class VerifiedFiling(unittest.TestCase):
    def test_nonrenewal_status_preserves_the_selected_record(self):
        scope, detail = case("Registry Sample Foundation", "123456789")
        scope["kind"] = "ok-first-pass-v1"
        with tempfile.TemporaryDirectory() as tmp:
            store = SQLiteStore(str(Path(tmp)/"snapshots.sqlite"))
            for label, expected in (("Canceled", "Closed / Withdrawn / Canceled"), ("Pending", "Unable to Confirm")):
                row = ok.recover(master, scope, dict(detail, status=label), store=store)
                self.assertEqual(row["status"], expected)
                self.assertEqual(row["source_url"], detail["url"])
                self.assertIn(label, row["comments"])
                self.assertTrue(saved_pdf(Path(row["evidence_url"]).stem, store)[1].startswith(b"%PDF-"))
                with self.assertRaisesRegex(ValueError, "tax ID"):
                    ok.recover(master, scope, dict(detail, status=label, ein="999999999"), store=store)

    def test_unavailable_document_retains_selected_filing_for_document_only_recovery(self):
        roster = os.getenv("CC_OK_TEST_ROSTER")
        orgs = json.loads(Path(roster).read_text(encoding="utf-8-sig")) if roster else [dict(name="YWCA USA, Inc", ein="13-1624103")]
        for org in orgs:
            with self.subTest(ein=org["ein"]):
                scope, detail = case(org["name"], org["ein"])
                scope["kind"] = "ok-first-pass-v1"
                response = Mock(status=403)
                with patch.object(ok.http.client, "HTTPSConnection") as connect:
                    connect.return_value.getresponse.return_value = response
                    row = ok.recover(master, scope, detail)
                    connect.return_value.request.assert_called_once_with("GET", "/CharityDocs/58523820002.pdf")
                self.assertFalse(row["success"])
                self.assertEqual(row["reason_code"], "OK_CERTIFICATE_READ_INCOMPLETE")
                self.assertIn("HTTP 403", row["comments"])
                self.assertEqual(row["matched_registry_identifier"], detail["identifier"])
                self.assertEqual(row["source_url"], "https://business.sos.ok.gov/CharityDocs/58523820002.pdf")

    def test_browser_original_requires_independent_source_bytes_and_current_row(self):
        roster = os.getenv("CC_OK_TEST_ROSTER")
        orgs = json.loads(Path(roster).read_text(encoding="utf-8-sig")) if roster else [dict(name="Example", ein="123456789")]
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec, utils
        import hashlib
        private = ec.generate_private_key(ec.SECP256R1())
        point = private.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        key = base64.b64encode(point).decode()
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"CC_OK_SOURCE_PUBLIC_KEYS":key}):
            store = SQLiteStore(str(Path(folder)/"originals.sqlite"))
            for index, org in enumerate(orgs):
                scope, detail = case(org["name"], org["ein"], str(8000000000 + index))
                scope.update(kind="ok-first-pass-v1", id=f"test-ok-run-{index:016d}")
                row = detail["rows"][0]
                row["document"] = doc = str(90000000000 + index)
                raw = certificate(org["name"])
                history = [[row[k] for k in ("document","type","date","pages")]]
                fields = ["ok-source-v1", scope["id"], scope["ein"].replace("-",""), detail["identifier"],
                          detail["url"], detail["name"], detail["status"], "", "", history, doc, hashlib.sha256(raw).hexdigest()]
                payload = json.dumps(fields, ensure_ascii=False, separators=(",",":")).encode()
                r, s = utils.decode_dss_signature(private.sign(payload, ec.ECDSA(hashes.SHA256())))
                data = dict(document=doc, key=key, signature=base64.b64encode(r.to_bytes(32,"big")+s.to_bytes(32,"big")).decode(),
                            base64=base64.b64encode(raw).decode())
                detail["source_originals"] = [data]
                denied = Mock(side_effect=ok.CertificateUnavailable("HTTP 403"))
                with self.subTest(ein=scope["ein"]):
                    result = ok.recover(master, scope, detail, fetch=denied, store=store)
                    self.assertEqual(result["status"], "Delinquent")
                    _, pdf = saved_pdf(Path(result["evidence_url"]).stem, store)
                    self.assertIn(org["name"], ok.PdfReader(io.BytesIO(pdf)).pages[-1].extract_text())
                    denied.assert_not_called()
                    for invalid in (dict(data,key="unenrolled"),dict(data,document="1"),dict(data,signature="**"),
                                    dict(data,base64=base64.b64encode(raw+b"changed").decode())):
                        bad = ok.recover(master, scope, dict(detail, source_originals=[invalid]), fetch=denied)
                        self.assertEqual(bad["reason_code"], "OK_CERTIFICATE_READ_INCOMPLETE")
                    for wrong in (dict(scope,ein="000000000"), dict(scope,id="another-run")):
                        self.assertIsNone(ok.verified_original(detail, wrong, doc))
                    for wrong in (dict(detail,status="Active"), dict(detail, name="Other Filer"), dict(detail,ein="000000001"),
                                  dict(detail,rows=[dict(row,date="February 15, 2023")])):
                        self.assertIsNone(ok.verified_original(wrong, scope, doc))
                    newer = dict(row, document="123", date="February 15, 2023")
                    bad = ok.recover(master, scope, dict(detail, rows=[row, newer]), fetch=denied)
                    self.assertEqual(bad["reason_code"], "OK_CERTIFICATE_READ_INCOMPLETE")
                    self.assertTrue(bad["source_url"].endswith("/123.pdf"))

    def test_recovery_is_bound_to_the_failed_check_and_its_owner(self):
        scope, detail = case("Northeast Hospital Corporation","042121317")
        account = "operator@example.com"
        origin = "https://charityclarity-final-four-29-2.onrender.com"
        record = dict(scope,version=master.APP_VERSION,owner=[account,"device-001"],issued=int(time.time()),
                      expires=int(time.time())+900,mode="standard",states=["OK"])
        original = dict(state="OK",ein=scope["ein"],app_version=master.APP_VERSION,status="Unable to Confirm",
                        success=False,reason_code="OK_DETAIL_VERIFICATION_PENDING",source_url=detail["url"])
        with patch.dict(os.environ,{"CE_STAGING_WORKFLOW_VERSION":master.APP_VERSION}), \
                patch.object(master,"trial_identity",return_value={"origin":origin}), \
                patch.object(master,"NY_CONNECTOR_SIGNING_KEY","T"*36), \
                patch.object(master,"is_verified_internal_passcode",return_value=True):
            publish = lambda result: public_result(master,dict(phase="done",state="OK",result=result),record)
            for reason in ("OK_SEARCH_VERIFICATION_PENDING", "OK_DETAIL_VERIFICATION_PENDING"):
                blocked = publish(dict(original, reason_code=reason))
                self.assertEqual(blocked["status"], "Site Not Reachable")
                self.assertFalse(blocked["success"])
                self.assertEqual(blocked["reason_code"], reason)
            self.assertEqual(publish(dict(original, success=True, status="Current"))["status"], "Current")
            token = publish(original)["ok_verified_filing"]
            self.assertNotIn("ok_verified_filing",publish(dict(original,success=True,status="Current")))
            self.assertNotIn("ok_verified_filing",publish(dict(original,reason_code="NO_CANDIDATES")))
            request = dict(action="ok-verified-filing",device_id="device-001",email=account,token=token,detail=detail)
            expected = dict(state="OK",status="Delinquent")
            with patch.object(ok,"recover",return_value=expected) as recover:
                self.assertEqual(master.final_four_connector_request(request,origin),(200,expected))
                bound = recover.call_args.args[1]
                self.assertEqual((bound["ein"],bound["identifier"]),(scope["ein"],scope["identifier"]))
                with self.assertRaises(ValueError):
                    master.final_four_connector_request(dict(request,device_id="device-002"),origin)
                self.assertEqual(master.final_four_connector_request(request,"https://example.org")[0],404)
                self.assertEqual(recover.call_count,1)

    def test_issued_certificate_reaches_exportable_result(self):
        roster = os.getenv("CC_OK_TEST_ROSTER")
        cases = json.loads(Path(roster).read_text(encoding="utf-8-sig")) if roster else [dict(name="Northeast Hospital Corporation", ein="04-2121317")]
        with tempfile.TemporaryDirectory() as folder:
            store = SQLiteStore(str(Path(folder)/"proof.sqlite"))
            for c in cases:
                with self.subTest(ein=c["ein"]):
                    scope, detail = case(c["name"], c["ein"])
                    result = ok.recover(master, scope, detail, fetch=lambda _:certificate(c["name"]), store=store)
                    self.assertEqual(result["status"], "Delinquent")
                    self.assertEqual(result["matched_registry_identifier"], scope["identifier"])
                    doc_id = Path(result["evidence_url"]).stem
                    meta, raw = saved_pdf(doc_id,store)
                    self.assertEqual(meta["ein"], c["ein"].replace("-",""))
                    self.assertEqual(meta["source_url"], detail["url"])
                    pages = ok.PdfReader(io.BytesIO(raw)).pages
                    self.assertEqual(len(pages), 2)
                    self.assertIn(c["name"],pages[1].extract_text())

    def test_first_pass_capture_timeout_requires_an_original_matching_certificate(self):
        roster = os.getenv("CC_OK_TEST_ROSTER")
        orgs = json.loads(Path(roster).read_text(encoding="utf-8-sig")) if roster else [dict(name="YWCA", ein="13-1624103")]
        with tempfile.TemporaryDirectory() as folder:
            store = SQLiteStore(str(Path(folder)/"test.sqlite"))
            for org in orgs:
                with self.subTest(ein=org["ein"]):
                    scope, detail = case(org["name"], org["ein"])
                    scope["kind"] = "ok-first-pass-v1"
                    del detail["image"]
                    detail["capture_error"] = "screenshot_timeout"
                    result = ok.recover(master, scope, detail, fetch=lambda _:certificate(org["name"]), store=store)
                    _, raw = saved_pdf(Path(result["evidence_url"]).stem, store)
                    pages = ok.PdfReader(io.BytesIO(raw)).pages
                    self.assertEqual(result["status"], "Delinquent")
                    self.assertIn("detail image timed out", result["comments"])
                    self.assertEqual(len(pages), 1)
                    self.assertIn(org["name"], pages[0].extract_text())

    def test_secondary_evidence_rejects_invalid_or_ambiguous_sources(self):
        scope, detail = case("YWCA USA", "13-1624103")
        del detail["image"]
        detail["capture_error"] = "screenshot_timeout"
        with self.assertRaises(ValueError):
            ok.recover(master, scope, detail, fetch=self.fail)
        scope["kind"] = "ok-first-pass-v1"
        for changes in (dict(capture_error=""), dict(ein="990000001"), dict(image=""), dict(identifier="555"),
                        dict(rows=[dict(detail["rows"][0], type="Notice of Registration Exemption")])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                ok.recover(master, scope, dict(detail, **changes), fetch=self.fail)
        with self.assertRaises(ValueError):
            ok.recover(master, scope, detail, fetch=lambda _:certificate("Different charity"))

    def test_moving_image_and_superseded_event_use_the_newest_verified_certificate(self):
        scope, detail = case("Pet Partners", "91-1158281")
        scope["kind"] = "ok-first-pass-v1"
        del detail["image"]
        detail["capture_error"] = "layout_changed"
        renewal = detail["rows"][0]
        old = dict(renewal, type="Historical amendment", date="January 1, 2018", document="123")
        with tempfile.TemporaryDirectory() as folder:
            store = SQLiteStore(str(Path(folder) / "test.sqlite"))
            detail["rows"] = [old, renewal]
            row = ok.recover(master, scope, detail, fetch=lambda _: certificate(detail["name"]), store=store)
            self.assertIn("moved during capture", row["comments"])
            self.assertTrue(row["evidence_url"])
            detail["rows"] = [renewal, dict(old, date="January 1, 2024")]
            with self.assertRaisesRegex(ValueError, "document 123"):
                ok.recover(master, scope, detail, fetch=self.fail, store=store)
            detail["rows"] = [old, dict(renewal, date=old["date"])]
            review = ok.recover(master, scope, detail, fetch=self.fail, store=store)
            self.assertEqual(review["reason_code"], "OK_FILING_PERIOD_REVIEW")
            self.assertIn("Historical amendment", review["comments"])
            self.assertEqual(review["source_url"], detail["url"])

    def test_paired_renewal_certificates_across_roster(self):
        roster = os.getenv("CC_OK_TEST_ROSTER")
        orgs = json.loads(Path(roster).read_text(encoding="utf-8-sig")) if roster else [{"name":"Music Will, Inc.","ein":"943396568"}]
        with tempfile.TemporaryDirectory() as folder:
            store = SQLiteStore(str(Path(folder) / "test.sqlite"))
            for org in orgs:
                scope, detail = case(org["name"], org["ein"])
                scope["kind"] = "ok-first-pass-v1"
                first = detail["rows"][0]
                detail["rows"].append(dict(first, document="123"))
                raw = certificate(org["name"])
                result = ok.recover(master, scope, detail, fetch=lambda _:raw, store=store)
                self.assertEqual(result["status"], "Delinquent")
                self.assertIn("123", result["comments"])
                _, evidence = saved_pdf(Path(result["evidence_url"]).stem, store)
                self.assertEqual(len(ok.PdfReader(io.BytesIO(evidence)).pages), 3)
                result = ok.recover(master, scope, detail, fetch=lambda n:raw if n==first["document"] else certificate("Different Entity"), store=store)
                self.assertEqual(result["reason_code"], "OK_FILING_PERIOD_REVIEW")
                self.assertTrue(result["evidence_url"])
                self.assertEqual(result["source_url"], detail["url"])
                result = ok.recover(master, scope, detail, fetch=lambda n:raw if n==first["document"] else certificate(org["name"],"April 15, 2025"), store=store)
                self.assertEqual(result["reason_code"], "OK_FILING_PERIOD_REVIEW")
                self.assertIn("different expirations",result["comments"])

    def test_conflicts_never_start_document_retrieval(self):
        scope, detail = case("Northeast Hospital Corporation","04-2121317")
        for changes in [dict(identifier="1111111111"),dict(name="Northeast Hospital Foundation"),
                        dict(url="https://example.com/"),dict(status="Canceled"),
                        dict(rows=detail["rows"]*2), dict(rows=[]),
                        dict(status="In Existence", rows=[dict(detail["rows"][0],type="Notice of Registration Exemption")])]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                ok.recover(master,scope,dict(detail,**changes),fetch=self.fail)

    def test_in_existence_with_a_historical_ez_renewal_uses_newest_certificate(self):
        roster = os.getenv("CC_OK_TEST_ROSTER")
        cases = json.loads(Path(roster).read_text(encoding="utf-8-sig")) if roster else [
            dict(name="Partnership for Civil Justice Fund", ein="26-2851211")]
        with tempfile.TemporaryDirectory() as folder:
            store = SQLiteStore(str(Path(folder)/"proof.sqlite"))
            for org in cases:
                with self.subTest(org=org["name"]):
                    scope, detail = case(org["name"], org["ein"])
                    newest = detail["rows"][0]
                    older = dict(newest, document="56690870002", type="Renewal Registration - EZ",
                                 date="October 7, 2022")
                    detail.update(status="In Existence", rows=[older, newest])
                    fetch = Mock(return_value=certificate(org["name"]))
                    result = ok.recover(master, scope, detail, fetch=fetch, store=store)
                    fetch.assert_called_once_with(newest["document"])
                    self.assertEqual(result["status"], "Delinquent")
                    self.assertEqual(result["evidence_capture"], "captured")
                    detail.update(status="Expired", rows=[dict(older, type="Notice of Registration Exemption")])
                    expired = ok.recover(master, scope, detail, fetch=self.fail, store=store)
                    self.assertEqual(expired["status"], "Delinquent")
                    self.assertEqual(expired["raw_status_text"], "Expired")
                    self.assertEqual(expired["matched_registry_identifier"], detail["identifier"])
                    _, raw = saved_pdf(Path(expired["evidence_url"]).stem, store)
                    self.assertEqual(len(ok.PdfReader(io.BytesIO(raw)).pages), 1)

    def test_joined_ocr_names_keep_identity_and_expiration_guards(self):
        cases = [("THEAMERICANALPINECLUB", "THE AMERICAN ALPINE CLUB", "Jamuary 02, 2027", "2027-01-02"),
                 ("THEAMERICAN CHESTNUTFOUNDATION", "THE AMERICAN CHESTNUT FOUNDATION", "June 22, 2027", "2027-06-22")]
        for printed, name, expiry, expected in cases:
            text = f"RENEWAL CERTIFICATE OF REGISTRATION\nRegistration of\n{printed}\nhas been filed\nwill expire on {expiry}"
            self.assertEqual(master.ok_certificate_date_from_text(text, name).isoformat(), expected)
            for other in (name + " FOUNDATION", name + " CHAPTER", name.replace("AMERICAN", "NATIONAL")):
                self.assertIsNone(master.ok_certificate_date_from_text(text, other))
            self.assertIsNone(master.ok_certificate_date_from_text(text + "\nwill expire on May 02, 2027", name))
            self.assertIsNone(master.ok_certificate_date_from_text(text.replace("CERTIFICATE OF REGISTRATION","APPLICATION"), name))

    def test_wrong_certificate_name_or_page_count_never_archived(self):
        scope, detail = case("Northeast Hospital Corporation","04-2121317")
        store = Mock()
        for pdf in [certificate("Different Organization"),certificate(scope["name"])]:
            with self.assertRaises(ValueError):
                ok.recover(master,scope,detail,fetch=lambda _: pdf,store=store)
            detail["rows"][0]["pages"]="4"
        store.save.assert_not_called()
