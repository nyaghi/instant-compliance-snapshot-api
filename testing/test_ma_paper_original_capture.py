"""Original paper-source regressions; these are historical replays, not live checks."""
import base64
import copy
import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
import ast
import os
import subprocess
from unittest.mock import Mock, patch

from PIL import Image
from deployment import state_snapshots as snapshots
from deployment import ma_view_more_evidence as evidence_selector

ROOT = Path(__file__).resolve().parent / 'fixtures'


class PaperOriginalCapture(unittest.TestCase):
    def sources(self):
        for directory, image, text, url in [
            ('ma-conservation-2021', 'form-pc-first-page.png', None,
             'https://masscharities.my.site.com/FilingSearch/sfc/servlet.shepherd/document/download/0694U00000KCXxHQAX'),
            ('ma-handwritten-account', 'form-pc.tiff', 'ocr.txt',
             'https://masscharities.my.site.com/FilingSearch/sfc/servlet.shepherd/document/download/0694U00000Gw1vtQAB'),
        ]:
            folder = ROOT / directory
            completed = json.loads((folder / 'completed-evidence.json').read_bytes())
            if text:
                original_text = (folder / text).read_text(encoding='utf-8')
            else:
                original_text = (ROOT / 'ma-submitted-period-original-20261231/conservation-original-ocr.txt').read_text(encoding='utf-8')
            yield completed['record'], (folder / image).read_bytes(), original_text, url
        source = json.loads((ROOT / 'ma-submitted-period-original-20261231/paper-sources.json').read_bytes())
        lines = json.loads((ROOT / 'gates22-23/cleveland-ma-ocr-lines.json').read_bytes())
        original_text = '\n'.join(str(line[1]) for line in lines if float(line[2]) >= .85)
        yield source['record'], (ROOT / 'gates22-23/cleveland-ma-2020.tiff').read_bytes(), original_text, source['source_url']

    def capture(self, record, raw, text, url, run_ein=None):
        run = SimpleNamespace(state='MA', ein=run_ein or record['ein'], documents=[], errors=[])
        run.document = lambda u, data, kind, public, note: run.documents.append(
            (u, data, kind, public, 'image/png', note))
        token = snapshots.DEADLINE.set(float('inf'))
        try:
            with Image.open(io.BytesIO(raw)) as original:
                snapshots.capture_ma_scan(run, original, record, url, text)
        finally:
            snapshots.DEADLINE.reset(token)
        return run

    def test_real_suffix_and_handwritten_account_sources_preserve_pixels(self):
        for record, raw, text, url in self.sources():
            with self.subTest(account=record['ago_account']):
                run = self.capture(record, raw, text, url)
                self.assertEqual(len(run.documents), 1)
                with Image.open(io.BytesIO(raw)) as original, Image.open(io.BytesIO(run.documents[0][1])) as kept:
                    self.assertEqual(original.convert('RGB').tobytes(), kept.convert('RGB').tobytes())
                binding = run.ma_scan_bindings[hashlib.sha256(run.documents[0][1]).hexdigest()]
                self.assertEqual(binding['ein'], record['ein'])
                self.assertEqual(binding['ago_account'], record['ago_account'])
                self.assertEqual(binding['url'], url)

    def test_conflicting_ein_labeled_account_and_nonpublic_url_rejected(self):
        for record, raw, text, url in self.sources():
            for changed_text, changed_url, ein in [
                (text, url, '999999999'),
                (text + '\nFederal ID # 99-9999999', url, record['ein']),
                (text + '\nAttorney General Account # 999999', url, record['ein']),
                (text, url + '?unbound=1', record['ein']),
            ]:
                with self.subTest(account=record['ago_account'], ein=ein, url=changed_url):
                    self.assertEqual(self.capture(record, raw, changed_text, changed_url, ein).documents, [])

    def test_real_selected_reader_did_not_capture_before_and_captures_now(self):
        import registry_snapshot_server as reader
        source = json.loads((ROOT / 'ma-submitted-period-original-20261231/paper-sources.json').read_bytes())
        record = source['record']; account = record['ago_account']; url = source['source_url']
        completed = {'record': record, 'filings': {account: {'annual_scans': [
            {'year': '2020', 'title': 'FY2020 PC - Form PC/Annual RPT.tiff', 'url': url}]}}}
        page = Mock(); page.context.request.get.return_value.ok = True
        page.context.request.get.return_value.body.return_value = (ROOT / 'gates22-23/cleveland-ma-2020.tiff').read_bytes()
        lines = json.loads((ROOT / 'gates22-23/cleveland-ma-ocr-lines.json').read_bytes())
        env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_CONFIG_')}
        before = subprocess.check_output(['git','show','2c3128e139a64fb948b97dc23c54925cffc1c3bf:registry_snapshot_server.py'],
            cwd=ROOT.parents[1], env=env).decode('utf-8-sig')
        function = next(n for n in ast.parse(before).body if isinstance(n, ast.FunctionDef) and n.name == 'ma_read_legacy_form_pc')
        scope = dict(vars(reader)); scope['_MA_LEGACY_OCR'] = Mock(return_value=(lines, None))
        exec(compile(ast.Module(body=[function], type_ignores=[]), '<prior-real-paper-reader>', 'exec'), scope)
        with patch.object(snapshots, 'capture_ma_scan') as capture:
            previous = scope['ma_read_legacy_form_pc'](page, completed, account)
            self.assertEqual(previous['period_end'], '12/31/2020')
            capture.assert_not_called()
        with patch.object(reader, '_MA_LEGACY_OCR', Mock(return_value=(lines, None))), patch.object(snapshots, 'capture_ma_scan') as capture:
            current = reader.ma_read_legacy_form_pc(page, completed, account)
            self.assertEqual(current['period_end'], previous['period_end'])
            capture.assert_called_once()
            self.assertEqual(capture.call_args.args[3], url)

    def test_selected_scan_requires_same_original_url_and_listing_identity(self):
        # The image pair is real source content. This is a selector boundary
        # control, not a claim of a fresh full-workflow registry search.
        for record, raw, text, url in self.sources():
            run = self.capture(record, raw, text, url)
            listing = ('https://masscharities.my.site.com/FilingSearch/s/', raw, 'image',
                f"{record['name']} {record['ein']} {record['ago_account']}", 'image/png', 'Boundary control')
            row = dict(state='MA', ein=record['ein'], success=True, status='Delinquent',
                matched_registry_identifier=record['ago_account'], matched_registry_name=record['name'], source_url=url)
            chosen = snapshots.ma_selected_scan(run, [listing, *run.documents], row, require_bound=True)
            self.assertEqual(chosen[0][2], 'image_pages')
            self.assertEqual(base64.b64decode(json.loads(chosen[0][1])[1]), run.documents[0][1])
            wrong = copy.deepcopy(row); wrong['source_url'] = url[:-1] + ('A' if url[-1] != 'A' else 'B')
            self.assertEqual(snapshots.ma_selected_scan(run, [listing, *run.documents], wrong, require_bound=True), [])
            self.assertEqual(snapshots.ma_selected_scan(run, [listing], row, require_bound=True), [])

    def test_three_preserved_cohort_failures_keep_their_own_original_filing(self):
        folders = sorted((ROOT / 'ma-submitted-period-original-20261231/paper-cohort').iterdir())
        self.assertEqual(len(folders), 3)
        for folder in folders:
            source = json.loads((folder / 'source.json').read_bytes()); row = source['row']
            ein = snapshots.digits(row['ein']); documents = []
            for name, digest in source['images'].items():
                raw = (folder / name).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), digest)
                url = row['source_url'] if name.startswith('form.') else 'https://masscharities.my.site.com/FilingSearch/s/'
                documents.append((url, raw, 'image', source['original_combined_text'], 'image/png', 'Original source'))
            form = next(d for d in documents if d[0] == row['source_url'])
            record = dict(ein=ein, ago_account=row['matched_registry_identifier'], name=row['matched_registry_name'], url=row['source_url'])
            run = SimpleNamespace(state='MA', ein=ein, errors=[], documents=documents,
                ma_scan_bindings={hashlib.sha256(form[1]).hexdigest(): record})
            chosen = evidence_selector.select(run, documents, row)
            self.assertEqual(len(chosen), 1)
            self.assertEqual(base64.b64decode(json.loads(chosen[0][1])[1]), form[1])
            self.assertIn(row['ma_filing_evidence']['period_end'].split('/')[-1], chosen[0][3])


if __name__ == '__main__':
    unittest.main()
