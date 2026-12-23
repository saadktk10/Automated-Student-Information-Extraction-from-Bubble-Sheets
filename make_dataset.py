"""Synthetic bubble-sheet dataset generator.

Makes fictional student-information sheets in 3 layouts, with printed and
handwritten fields, filled ID bubbles (roll / registration number), and
scan / photo style captures. Writes ground truth JSON per sheet.

Usage: python make_dataset.py OUT_DIR FONT_DIR [--per-layout 12] [--seed 7]
"""
import argparse, json, math, os, random
import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont

W, H = 1240, 1754  # A4 at 150 DPI
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SANS_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"

FIRST = ["Muhammad Ali", "Ayesha Khan", "Hamza Tariq", "Fatima Noor", "Usman Raza", "Zainab Iqbal",
         "Bilal Ahmed", "Hira Saeed", "Ahmed Hassan", "Maryam Javed", "Saad Malik", "Iqra Shahid",
         "Hassan Farooq", "Sana Rauf", "Danish Akram", "Amna Yousaf", "Talha Nadeem", "Rabia Aslam",
         "Faizan Haider", "Mahnoor Abbas", "Owais Qureshi", "Laiba Zafar", "Shahzaib Butt", "Komal Riaz",
         "Arslan Mirza", "Noor Fatima", "Waleed Anwar", "Kiran Sohail", "Junaid Akhtar", "Areeba Siddiqui",
         "Taha Rehman", "Minahil Asif", "Zohaib Latif", "Esha Kamran", "Huzaifa Rashid", "Sidra Imran"]
FATHERS = ["Tariq Mehmood", "Khalid Hussain", "Javed Iqbal", "Abdul Rauf", "Nadeem Akhtar", "Shahid Latif",
           "Rashid Ali", "Imran Saleem", "Zafar Ullah", "Aslam Pervaiz", "Saeed Anwar", "Riaz Ahmed",
           "Farooq Azam", "Kamran Haider", "Yousaf Khan", "Akram Shah", "Sohail Abbas", "Anwar Ul Haq"]
SUBJECTS = [("Physics", "PHY-101"), ("Mathematics", "MTH-201"), ("Chemistry", "CHM-110"),
            ("Computer Science", "CS-301"), ("English", "ENG-102"), ("Biology", "BIO-150"),
            ("Statistics", "STA-220"), ("Pakistan Studies", "PST-100")]
SECTIONS = ["A", "B", "C", "D"]
SEMS = ["1st", "2nd", "3rd", "4th", "5th", "6th", "7th", "8th"]
CLASSES = ["9th", "10th", "11th", "12th"]
INK = [(20, 30, 120), (25, 25, 25), (10, 50, 140)]


def font(path, size):
    return ImageFont.truetype(path, size)


# ---------------------------------------------------------------- drawing helpers
def draw_markers(d):
    """Four solid corner squares: fiducials for perspective correction."""
    s, m = 40, 40
    for x, y in [(m, m), (W - m - s, m), (m, H - m - s), (W - m - s, H - m - s)]:
        d.rectangle([x, y, x + s, y + s], fill=0)


def text_hand(img, box, text, fonts, rng):
    """Render handwritten-looking text inside box (x0,y0,x1,y1), char by char."""
    if not text:
        return
    x0, y0, x1, y1 = box
    fpath = rng.choice(fonts)
    size = rng.randint(30, 40)
    if "Nanum" in fpath:
        size = int(size * 1.35)  # this font draws small glyphs
    ink = rng.choice(INK)
    layer = Image.new("L", (x1 - x0, y1 - y0), 0)
    ld = ImageDraw.Draw(layer)
    x = rng.randint(8, 22)
    base = (y1 - y0) // 2 - size // 2 - 4
    for ch in text:
        fs = font(fpath, max(18, size + rng.randint(-3, 3)))
        ld.text((x, base + rng.randint(-3, 3)), ch, font=fs, fill=255)
        x += ld.textlength(ch, font=fs) + rng.uniform(-1, 2)
        if x > layer.width - 10:
            break
    layer = layer.rotate(rng.uniform(-2.5, 2.5), resample=Image.BICUBIC, fillcolor=0)
    color = Image.new("RGB", layer.size, ink)
    img.paste(color, (x0, y0), layer)


def text_print(d, box, text, rng, size=26):
    if not text:
        return
    x0, y0, x1, y1 = box
    f = font(rng.choice([SANS, SERIF]), size)
    d.text((x0 + 12, (y0 + y1) // 2 - size // 2 - 2), text, font=f, fill=(15, 15, 15))


def field_value(img, d, box, text, mode, fonts, rng):
    if mode == "hand":
        text_hand(img, box, text, fonts, rng)
    else:
        text_print(d, box, text, rng)


def bubble_grid(img, d, x0, y0, digits, rng, label, fill_plan, cell=34, r=12, vertical=True):
    """Digit bubble grid. One column per digit, rows 0-9.
    Top row holds write-in boxes. fill_plan: list per column of 'one'|'none'|'double'|'faint'.
    Returns grid bbox and what was actually marked per column."""
    n = len(digits)
    f = font(SANS, 15)
    fl = font(SANS_B, 18)
    d.text((x0, y0 - 30), label, font=fl, fill=0)
    # write-in boxes
    for c in range(n):
        bx = x0 + 28 + c * cell
        d.rectangle([bx - cell // 2 + 2, y0, bx + cell // 2 - 2, y0 + cell], outline=0, width=2)
    gy = y0 + cell + 12
    marked = []
    for c in range(n):
        bx = x0 + 28 + c * cell
        plan = fill_plan[c]
        true_digit = int(digits[c])
        to_fill = []
        if plan in ("one", "faint"):
            to_fill = [true_digit]
        elif plan == "double":
            other = (true_digit + rng.randint(1, 9)) % 10
            to_fill = [true_digit, other]
        for row in range(10):
            by = gy + row * cell + cell // 2
            d.ellipse([bx - r, by - r, bx + r, by + r], outline=(60, 60, 60), width=2)
            tw = d.textlength(str(row), font=f)
            d.text((bx - tw / 2, by - 9), str(row), font=f, fill=(90, 90, 90))
            if row in to_fill:
                shade = rng.randint(15, 45) if plan != "faint" else rng.randint(150, 175)
                jx, jy = rng.randint(-2, 2), rng.randint(-2, 2)
                rr = r - rng.randint(0, 2)
                d.ellipse([bx - rr + jx, by - rr + jy, bx + rr + jx, by + rr + jy], fill=(shade, shade, shade + 10))
        marked.append(to_fill)
    # row digits legend on left
    for row in range(10):
        by = gy + row * cell + cell // 2
        d.text((x0 - 2, by - 9), str(row), font=f, fill=(120, 120, 120))
    bbox = [x0 - 6, y0 - 34, x0 + 28 + n * cell, gy + 10 * cell + 6]
    d.rectangle(bbox[:2] + bbox[2:], outline=(80, 80, 80), width=1)
    return bbox, marked


def write_in(img, d, x0, y0, digits, mode, fonts, rng, cell=34):
    """Digits written in the boxes above the bubble columns."""
    for c, ch in enumerate(digits):
        bx = x0 + 28 + c * cell
        if mode == "hand":
            fp = rng.choice(fonts)
            f = font(fp, int(rng.randint(26, 32) * (1.35 if "Nanum" in fp else 1)))
            d.text((bx - 8 + rng.randint(-2, 2), y0 + 1 + rng.randint(-2, 2)), ch, font=f, fill=rng.choice(INK))
        else:
            f = font(SANS, 22)
            d.text((bx - 7, y0 + 4), ch, font=f, fill=(15, 15, 15))


def mcq_block(d, x0, y0, rows, cols_groups, rng):
    """Answer bubbles (out of scope; there to be ignored). Randomly filled."""
    f = font(SANS, 14)
    for g in range(cols_groups):
        gx = x0 + g * 270
        for q in range(rows):
            qn = g * rows + q + 1
            y = y0 + q * 30
            d.text((gx, y - 8), f"{qn:>2}", font=f, fill=0)
            pick = rng.randint(0, 3)
            for o, opt in enumerate("ABCD"):
                cx = gx + 50 + o * 45
                d.ellipse([cx - 11, y - 11, cx + 11, y + 11], outline=(70, 70, 70), width=2)
                if o == pick:
                    d.ellipse([cx - 9, y - 9, cx + 9, y + 9], fill=(30, 30, 30))
                else:
                    tw = d.textlength(opt, font=f)
                    d.text((cx - tw / 2, y - 8), opt, font=f, fill=(110, 110, 110))
    return [x0 - 10, y0 - 20, x0 + cols_groups * 270, y0 + rows * 30]


# ---------------------------------------------------------------- record generation
def make_record(i, rng, layout):
    name = FIRST[i % len(FIRST)]
    father = rng.choice(FATHERS)
    year = rng.choice(["2024", "2025", "2026"])
    lead_zero = rng.random() < 0.3
    roll = ("0" if lead_zero else str(rng.randint(1, 9))) + "".join(str(rng.randint(0, 9)) for _ in range(7))
    reg = f"{year}-{rng.choice(['GCU','UET','PU','FAST'])}-{rng.randint(0, 99999):05d}"
    subj, code = rng.choice(SUBJECTS)
    day, mon = rng.randint(1, 28), rng.randint(1, 12)
    date = f"{day:02d}/{mon:02d}/{year}"
    rec = {
        "student_name": name,
        "father_name": father,
        "roll_number": roll,
        "registration_number": reg,
        "section": rng.choice(SECTIONS),
        "subject_name": subj,
        "subject_code": code,
        "exam_date": date,
    }
    if layout == "C":
        rec["class"] = rng.choice(CLASSES)
        rec["semester"] = None
    else:
        rec["semester"] = rng.choice(SEMS)
        rec["class"] = None
    return rec


def plan_bubbles(n, rng, kind):
    plan = ["one"] * n
    if kind == "double":
        plan[rng.randint(0, n - 1)] = "double"
    elif kind == "blank":
        plan[rng.randint(0, n - 1)] = "none"
    elif kind == "faint":
        plan[rng.randint(0, n - 1)] = "faint"
    return plan


# ---------------------------------------------------------------- layouts
def header(d, title, sub, rng):
    d.text((110, 110), title, font=font(SANS_B, 40), fill=0)
    d.text((110, 162), sub, font=font(SANS, 22), fill=(40, 40, 40))
    d.line([100, 205, W - 100, 205], fill=0, width=3)


def layout_A(img, d, rec, modes, fonts, rng, bub):
    """Form style: label on the left, value box on the right; roll bubbles at right."""
    header(d, "Northfield College of Sciences", "Terminal Examination  -  Candidate Information & Answer Sheet", rng)
    fl = font(SANS_B, 22)
    rows = [("student_name", "Student Name"), ("father_name", "Father's Name"),
            ("registration_number", "Registration No."), ("semester", "Semester"),
            ("section", "Section"), ("subject_name", "Subject"), ("subject_code", "Subject Code"),
            ("exam_date", "Exam Date")]
    fields = {}
    y = 250
    for key, lab in rows:
        d.text((110, y + 14), lab, font=fl, fill=0)
        box = (330, y, 800, y + 56)
        d.rectangle(box, outline=0, width=2)
        field_value(img, d, box, rec[key], modes[key], fonts, rng)
        fields[key] = {"label": lab, "label_text": lab, "box": list(box)}
        y += 72
    bbox, marked = bubble_grid(img, d, 860, 290, rec["roll_number"], rng, "ROLL NUMBER", bub)
    write_in(img, d, 860, 290, rec["roll_number"], modes["roll_number"], fonts, rng)
    fields["roll_number"] = {"label": "ROLL NUMBER", "label_text": "ROLL NUMBER", "box": bbox, "type": "omr"}
    mb = mcq_block(d, 120, 960, 20, 4, rng)
    d.text((110, 900), "ANSWERS (do not write outside the bubbles)", font=fl, fill=0)
    return fields, marked, mb


def layout_B(img, d, rec, modes, fonts, rng, bub):
    """Grid style: two columns of cells, label printed small above each value."""
    header(d, "Riverside Board of Intermediate Education", "Annual Examination 2026  -  OMR Answer Sheet", rng)
    fl = font(SANS, 17)
    cells = [("student_name", "Name of Candidate"), ("father_name", "Father / Guardian Name"),
             ("registration_number", "Registration #"), ("roll_number_written", "Roll # (in words/digits)"),
             ("semester", "Semester"), ("section", "Section"),
             ("subject_name", "Paper / Subject"), ("subject_code", "Paper Code"),
             ("exam_date", "Date of Exam"), ("signature", "Candidate Signature")]
    fields = {}
    cw, ch = 520, 86
    for i, (key, lab) in enumerate(cells):
        cx = 110 + (i % 2) * (cw + 0)
        cy = 240 + (i // 2) * ch
        d.rectangle([cx, cy, cx + cw, cy + ch], outline=0, width=2)
        d.text((cx + 8, cy + 4), lab, font=fl, fill=(50, 50, 50))
        vbox = (cx + 4, cy + 26, cx + cw - 4, cy + ch - 4)
        if key == "signature":
            text_hand(img, vbox, rec["student_name"].split()[0], fonts, rng)
            continue
        val = rec["roll_number"] if key == "roll_number_written" else rec[key]
        mode = modes.get(key, modes["student_name"])
        field_value(img, d, vbox, val, mode, fonts, rng)
        k = "roll_number" if key == "roll_number_written" else key
        fields[k if key != "roll_number_written" else "roll_number_written"] = {"label": lab, "label_text": lab, "box": list(vbox)}
    bbox, marked = bubble_grid(img, d, 160, 750, rec["roll_number"], rng, "ROLL NO. (fill bubbles)", bub)
    write_in(img, d, 160, 750, rec["roll_number"], modes["roll_number"], fonts, rng)
    fields["roll_number"] = {"label": "ROLL NO. (fill bubbles)", "label_text": "ROLL NO.", "box": bbox, "type": "omr"}
    mb = mcq_block(d, 520, 760, 25, 2, rng)
    return fields, marked, mb


def layout_C(img, d, rec, modes, fonts, rng, bub):
    """Compact strip: inline 'Label: ____' lines, school class instead of semester,
    roll bubbles on the left, different label wording."""
    header(d, "Greenwood Public School", "Monthly Assessment  -  Bubble Sheet", rng)
    fl = font(SERIF, 22)
    bbox, marked = bubble_grid(img, d, 130, 280, rec["roll_number"], rng, "Seat / Roll No.", bub, cell=32, r=11)
    write_in(img, d, 130, 280, rec["roll_number"], modes["roll_number"], fonts, rng, cell=32)
    fields = {"roll_number": {"label": "Seat / Roll No.", "label_text": "Seat / Roll No.", "box": bbox, "type": "omr"}}
    lines = [("student_name", "Candidate:"), ("father_name", "S/O, D/O:"), ("class", "Class:"),
             ("section", "Sec:"), ("registration_number", "Reg. No:"), ("subject_name", "Subject:"),
             ("subject_code", "Code:"), ("exam_date", "Date:")]
    x0, y = 470, 280
    for key, lab in lines:
        d.text((x0, y + 12), lab, font=fl, fill=0)
        lw = int(d.textlength(lab, font=fl)) + 10
        box = (x0 + lw, y - 4, W - 110, y + 50)
        d.line([box[0], box[3] - 6, box[2], box[3] - 6], fill=(70, 70, 70), width=2)
        field_value(img, d, box, rec[key], modes[key], fonts, rng)
        fields[key] = {"label": lab, "label_text": lab, "box": list(box)}
        y += 66
    mb = mcq_block(d, 120, 900, 24, 4, rng)
    return fields, marked, mb


# ---------------------------------------------------------------- capture simulation
def capture(sheet_bgr, kind, rng):
    """Turn a clean sheet into a scan or a photo. Returns image + homography used."""
    h, w = sheet_bgr.shape[:2]
    if kind == "scan_clean":
        out = sheet_bgr.copy()
        out = cv2.GaussianBlur(out, (3, 3), 0.4)
        return out, np.eye(3).tolist()
    if kind == "scan_skewed":
        ang = rng.uniform(-6, 6)
        if rng.random() < 0.2:
            ang += 180  # upside-down scan
        M = cv2.getRotationMatrix2D((w / 2, h / 2), ang, 1.0)
        out = cv2.warpAffine(sheet_bgr, M, (w, h), borderValue=(255, 255, 255))
        noise = np.random.default_rng(rng.randint(0, 1 << 30)).normal(0, 6, out.shape)
        out = np.clip(out.astype(np.float32) + noise, 0, 255).astype(np.uint8)
        H3 = np.vstack([M, [0, 0, 1]])
        return out, H3.tolist()
    # photos: sheet on a table, perspective, uneven light, blur, jpeg
    OW, OH = 1500, 2000
    j = lambda a: rng.uniform(-a, a)
    cx, cy = OW / 2 + j(60), OH / 2 + j(60)
    sc = rng.uniform(0.78, 0.9)
    hw, hh = w * sc / 2, h * sc / 2
    rot = math.radians(j(12))
    corners = []
    for sx, sy in [(-1, -1), (1, -1), (1, 1), (-1, 1)]:
        px, py = sx * hw + j(70), sy * hh + j(70)
        corners.append([cx + px * math.cos(rot) - py * math.sin(rot), cy + px * math.sin(rot) + py * math.cos(rot)])
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = np.float32(corners)
    Hm = cv2.getPerspectiveTransform(src, dst)
    bg_col = [rng.randint(60, 140) for _ in range(3)]
    bg = np.full((OH, OW, 3), bg_col, np.uint8)
    nrng = np.random.default_rng(rng.randint(0, 1 << 30))
    bg = np.clip(bg.astype(np.float32) + nrng.normal(0, 12, bg.shape), 0, 255).astype(np.uint8)
    warped = cv2.warpPerspective(sheet_bgr, Hm, (OW, OH), borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
    mask = cv2.warpPerspective(np.full((h, w), 255, np.uint8), Hm, (OW, OH))
    out = np.where(mask[..., None] > 0, warped, bg)
    # lighting: gradient + optional shadow blob
    yy, xx = np.mgrid[0:OH, 0:OW].astype(np.float32)
    gx, gy = j(1), j(1)
    grad = 1 - 0.35 * ((xx / OW) * gx + (yy / OH) * gy + 1) / 2
    if kind == "photo_dark":
        grad *= rng.uniform(0.55, 0.7)
    if rng.random() < 0.6:
        sx, sy, sr = rng.uniform(0, OW), rng.uniform(0, OH), rng.uniform(300, 700)
        grad *= 1 - 0.35 * np.exp(-((xx - sx) ** 2 + (yy - sy) ** 2) / (2 * sr ** 2))
    warm = np.array([rng.uniform(0.85, 1.0), rng.uniform(0.92, 1.0), 1.0], np.float32)
    out = np.clip(out.astype(np.float32) * grad[..., None] * warm, 0, 255)
    out = np.clip(out + nrng.normal(0, 5 if kind == "photo" else 9, out.shape), 0, 255).astype(np.uint8)
    k = rng.choice([1, 3, 3, 5]) if kind == "photo" else rng.choice([3, 5])
    if k > 1:
        out = cv2.GaussianBlur(out, (k, k), 0)
    q = rng.randint(55, 85) if kind == "photo" else rng.randint(35, 60)
    ok, enc = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, q])
    out = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    return out, Hm.tolist()


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("fonts")
    ap.add_argument("--per-layout", type=int, default=12)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    hand_fonts = [os.path.join(a.fonts, f) for f in sorted(os.listdir(a.fonts)) if f.endswith(".ttf")]
    for sub in ["images", "clean", "labels"]:
        os.makedirs(os.path.join(a.out, sub), exist_ok=True)
    captures = ["scan_clean", "scan_skewed", "photo", "photo_dark"]
    bubble_kinds = ["normal"] * 8 + ["double", "blank", "faint", "normal"]
    rows = []
    idx = 0
    for layout, fn in [("A", layout_A), ("B", layout_B), ("C", layout_C)]:
        lay_bub = bubble_kinds[:]
        rng.shuffle(lay_bub)
        for k in range(a.per_layout):
            sid = f"sheet_{layout}_{k + 1:02d}"
            rec = make_record(idx, rng, layout)
            idx += 1
            hand = k % 3 != 0  # 2/3 of sheets handwritten
            modes = {key: ("hand" if hand else "print") for key in rec}
            if hand and rng.random() < 0.5:
                # mixed: printed subject/code/date (pre-printed by institution), handwritten personal info
                for key in ["subject_name", "subject_code", "exam_date"]:
                    modes[key] = "print"
            # absent field: leave one field empty on some sheets
            empty = None
            if k in (4, 9):
                empty = rng.choice(["father_name", "section", "exam_date"])
                rec_draw = dict(rec)
                rec_draw[empty] = ""
            else:
                rec_draw = rec
            img = Image.new("RGB", (W, H), (255, 255, 255))
            d = ImageDraw.Draw(img)
            draw_markers(d)
            bk = lay_bub[k % len(lay_bub)]
            plan = plan_bubbles(len(rec["roll_number"]), rng, bk)
            fields, marked, mcq_box = fn(img, d, rec_draw, modes, hand_fonts, rng, plan)
            sheet = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
            cap = captures[k % len(captures)]
            shot, Hm = capture(sheet, cap, rng)
            cv2.imwrite(os.path.join(a.out, "clean", f"{sid}.png"), sheet, [cv2.IMWRITE_PNG_COMPRESSION, 9])
            cv2.imwrite(os.path.join(a.out, "images", f"{sid}.jpg"), shot, [cv2.IMWRITE_JPEG_QUALITY, 90])
            gt = {k2: v for k2, v in rec.items()}
            if empty:
                gt[empty] = None
            # roll from OMR: a column with no / two marks cannot be decoded -> expect review
            omr_cols = []
            for m in marked:
                omr_cols.append(str(m[0]) if len(m) == 1 else "?")
            omr_value = "".join(omr_cols)
            expect_review = bk in ("double", "blank") or empty is not None or cap == "photo_dark"
            label = {
                "file": f"images/{sid}.jpg",
                "clean_file": f"clean/{sid}.png",
                "sheet_id": sid,
                "layout": layout,
                "capture": cap,
                "writing": "handwritten" if hand else "printed",
                "field_modes": {kk: vv for kk, vv in modes.items() if gt.get(kk) is not None},
                "ground_truth": gt,
                "omr": {"field": "roll_number", "column_marks": marked, "decoded": omr_value,
                        "condition": bk},
                "expected_review": expect_review,
                "empty_fields": [empty] if empty else [],
                "field_boxes_clean": fields,
                "ignore_regions_clean": {"mcq_answers": mcq_box},
                "clean_to_image_homography": Hm,
            }
            with open(os.path.join(a.out, "labels", f"{sid}.json"), "w") as f:
                json.dump(label, f, indent=2)
            rows.append((sid, layout, cap, "handwritten" if hand else "printed", bk, empty or "",
                         "test" if k >= a.per_layout - 4 else "dev"))
    import csv
    with open(os.path.join(a.out, "splits.csv"), "w", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["sheet_id", "layout", "capture", "writing", "omr_condition", "empty_field", "split"])
        wr.writerows(rows)
    # flat ground truth CSV
    with open(os.path.join(a.out, "ground_truth.csv"), "w", newline="") as f:
        keys = ["student_name", "father_name", "roll_number", "registration_number", "class", "semester",
                "section", "subject_name", "subject_code", "exam_date"]
        wr = csv.writer(f)
        wr.writerow(["sheet_id", "file"] + keys + ["expected_review"])
        for sid, *_ in rows:
            lab = json.load(open(os.path.join(a.out, "labels", f"{sid}.json")))
            wr.writerow([sid, lab["file"]] + ["" if lab["ground_truth"].get(k) is None else lab["ground_truth"][k] for k in keys]
                        + [lab["expected_review"]])
    print("wrote", len(rows), "sheets")


if __name__ == "__main__":
    main()
