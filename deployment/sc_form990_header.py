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
