import time
import unittest
from unittest.mock import Mock
from PIL import Image
from deployment.sc_form990_header import employer_ein


def row(text, x, y, confidence=.999):
    return ([[x,y],[x+50,y],[x+50,y+11],[x,y+11]],text,confidence)


class FilingHeaderTest(unittest.TestCase):
    def read(self, fields, *, title="Return of Organization Exempt From Income Tax", form="990"):
        engine = Mock(side_effect=[([[title, .99]], None), ([[form, .99]], None), (fields, None)])
        return employer_ein(engine, Image.new("RGB", (980,245)), time.monotonic()+10)

    def test_bound_field(self):
        label = row("Employer identification number", 42, 28)
        ein = row("84-0580665", 55, 80)
        self.assertEqual(self.read([label, ein]), "840580665")
        for fields in ([ein], [label, row("84-0580665",55,20)],
                       [label, row("84-0580665",55,80,.9)], [label, ein, ein],
                       [row("Preparer identification number",42,28),ein]):
            self.assertEqual(self.read(fields), "")
        self.assertEqual(self.read([label,ein], form="990-T"), "")
        self.assertEqual(self.read([label,ein], title="Schedule of contributors"), "")
