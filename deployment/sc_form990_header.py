"""Read the identifying field on a Form 990 whose embedded text is corrupt."""
import re
import time


def employer_ein(engine, picture, deadline):
    import numpy as np

    def read(box, detect=False):
        if time.monotonic() >= deadline:
            return []
        rows, _ = engine(np.asarray(picture.crop(box).convert("RGB")),
                         use_det=detect, use_cls=False)
        return rows or []

    # Coordinates are in the standard form at a normalized width of 980.
    # Validate the printed form and field labels before reading any digits.
    title = read((229, 53, 795, 80))
    if not any("".join(s.lower().split()) == "returnoforganizationexemptfromincometax"
               and score >= .95 for s, score in title):
        return ""
    if not any(s.strip() == "990" and score >= .98 for s, score in read((85, 64, 156, 99))):
        return ""
    rows = read((625, 133, 940, 240), detect=True)
    labels = [box for box, s, score in rows if score >= .95
              and "".join(s.lower().split()) in {"employeridentificationnumber", "demployeridentificationnumber"}]
    if len(labels) != 1:
        return ""
    label = labels[0]
    numbers = [(s, score) for box, s, score in rows if re.fullmatch(r"[0-9]{2}-[0-9]{7}", s)
               and box[0][1] >= label[2][1] and box[0][0] >= label[0][0] - 16]
    if time.monotonic() < deadline and len(numbers) == 1 and numbers[0][1] >= .985:
        return numbers[0][0].replace("-", "")
    return ""


def scanned_employer_ein(engine, picture, deadline, *, high_resolution=None):
    """Read the same printed field when a scanned page shifts the form header.

    Locate the form title and employer-field label in the original header.
    Never use a preparer's number or an unlabelled nine-digit value.
    """
    import numpy as np
    if time.monotonic() >= deadline:
        return ""
    rows, _ = engine(np.asarray(picture.convert("RGB")), use_cls=False)
    rows = rows or []
    key = lambda text: re.sub(r"[^a-z0-9]", "", str(text).casefold())
    titles = [box for box, text, confidence in rows if confidence >= .95
              and key(text) == "returnoforganizationexemptfromincometax"]
    forms = [box for box, text, confidence in rows if confidence >= .98
             and key(text) in {"990", "form990"}]
    labels = [(box, confidence) for box, text, confidence in rows if confidence >= .85
              and key(text) in {"employeridentificationnumber", "demployeridentificationnumber"}]
    if len(titles) != 1 or len(forms) != 1 or len(labels) != 1:
        return ""
    title, form = titles[0], forms[0]
    label, label_confidence = labels[0]
    if not (form[0][0] < title[0][0] and abs(form[0][1]-title[0][1]) < 100
            and label[0][0] > picture.width/2 and label[0][1] > title[0][1]):
        return ""
    if label_confidence < .95:
        # Locate a small source label at low resolution, then require the
        # original higher-resolution pixels to meet the same .95 threshold.
        # A low-confidence label alone never authorizes an EIN.
        if high_resolution is None or time.monotonic() >= deadline:
            return ""
        scale = high_resolution.width / picture.width
        box = (max(0,min(point[0] for point in label)*scale-3),
               max(0,min(point[1] for point in label)*scale-2),
               min(high_resolution.width,max(point[0] for point in label)*scale+3),
               min(high_resolution.height,max(point[1] for point in label)*scale+2))
        confirmed, _ = engine(np.asarray(high_resolution.crop(box).convert("RGB")),use_det=False,use_cls=False)
        if (not confirmed or len(confirmed) != 1 or confirmed[0][1] < .95
                or key(confirmed[0][0]) not in {"employeridentificationnumber", "demployeridentificationnumber"}):
            return ""
    height = max(1, label[2][1]-label[0][1])
    numbers = [(text, confidence) for box, text, confidence in rows
               if re.fullmatch(r"[0-9]{2}-[0-9]{7}", text)
               and label[2][1] <= box[0][1] <= label[2][1]+max(50, 3*height)
               and box[0][0] >= label[0][0]-16
               and box[2][0] <= picture.width]
    if time.monotonic() < deadline and len(numbers) == 1 and numbers[0][1] >= .985:
        return numbers[0][0].replace("-", "")
    return ""
