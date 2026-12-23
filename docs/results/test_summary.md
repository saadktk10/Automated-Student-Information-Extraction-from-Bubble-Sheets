# Evaluation: test split, pipeline `full`

Run `20261223-154253-test`, commit `v0.1.0-final-eval`, config `2712afb8ed8a`, 12 sheets.

Roll number on blank or double-marked sheets: `null` plus review is the right answer. It counts under correct refusal, and as not correct in (a) and in complete-record accuracy. In CER, a refused roll number costs all its characters, so refusing cannot improve CER.

| Metric | Result |
|---|---|
| Pages flat and upright (corner error within limit) | 11/12 (91.7%) |
| Roll number exact, all sheets (a) | 9/12 (75.0%) |
| Roll number exact, one mark per column (b) | 9/11 (81.8%) |
| Correct refusal, blank or double marks | 1/1 (100.0%) |
| Student name exact | 7/12 (58.3%) |
| Father name exact | 5/9 (55.6%) |
| Field detection (IoU at or above threshold) | 96/108 (88.9%) |
| Value area fully covered | 51/108 (47.2%) |
| Complete record correct | 3/12 (25.0%) |
| Silent errors, of sheets marked review not required | 0/1 (0.0%) |
| Silent errors, of all sheets | 0/12 (0.0%) |
| Review rate | 11/12 (91.7%) |
| Agrees with expected_review | 8/12 (66.7%) |
| Agrees with expected_review, without dark photos | 5/9 (55.6%) |
| CER printed text | 22.8% (66/289 chars) |
| CER handwritten text | 46.8% (234/500 chars) |
| CER all fields | 36.6% (324/885 chars) |
| Time per sheet (mean / median / p95) | 7810 / 7414 / 11724 ms |

## Per field

| Field | Correct | CER (final) | CER (raw) | Outcomes |
|---|---|---|---|---|
| student_name | 7/12 (58.3%) | 40.0% (56/140 chars) | 17.1% (24/140 chars) | correct 7, refused 5 |
| father_name | 7/12 (58.3%) | 41.3% (43/104 chars) | 20.2% (21/104 chars) | correct 7, refused 4, wrong_status 1 |
| roll_number | 9/12 (75.0%) | 25.0% (24/96 chars) | 9.4% (9/96 chars) | correct 9, refused 3 |
| registration_number | 5/12 (41.7%) | 59.0% (98/166 chars) | 13.9% (23/166 chars) | correct 5, refused 7 |
| class | 8/12 (66.7%) | 100.0% (15/15 chars) | 73.3% (11/15 chars) | correct 8, refused 4 |
| semester | 8/12 (66.7%) | 37.5% (9/24 chars) | 25.0% (6/24 chars) | correct 8, refused 3, wrong_status 1 |
| section | 10/12 (83.3%) | 16.7% (2/12 chars) | 108.3% (13/12 chars) | correct 10, refused 2 |
| subject_name | 8/12 (66.7%) | 17.6% (22/125 chars) | 8.0% (10/125 chars) | correct 8, wrong_value 1, refused 3 |
| subject_code | 6/12 (50.0%) | 42.2% (35/83 chars) | 21.7% (18/83 chars) | correct 6, wrong_value 1, refused 5 |
| exam_date | 10/12 (83.3%) | 16.7% (20/120 chars) | 17.5% (21/120 chars) | correct 10, refused 2 |

## By layout

| Group | Pages flat and upright (corner error within limit) | Roll number exact, one mark per column (b) | Correct refusal, blank or double marks | Field detection (IoU at or above threshold) | Complete record correct | Silent errors, of all sheets | Review rate | CER printed text | CER handwritten text |
|---|---|---|---|---|---|---|---|---|---|
| A | 4/4 (100.0%) | 4/4 (100.0%) | not applicable (0 sheets) | 36/36 (100.0%) | 2/4 (50.0%) | 0/4 (0.0%) | 3/4 (75.0%) | 0.0% (0/117 chars) | 42.6% (63/148 chars) |
| B | 4/4 (100.0%) | 3/4 (75.0%) | not applicable (0 sheets) | 36/36 (100.0%) | 1/4 (25.0%) | 0/4 (0.0%) | 4/4 (100.0%) | 10.9% (13/119 chars) | 38.4% (58/151 chars) |
| C | 3/4 (75.0%) | 2/3 (66.7%) | 1/1 (100.0%) | 24/36 (66.7%) | 0/4 (0.0%) | 0/4 (0.0%) | 4/4 (100.0%) | 100.0% (53/53 chars) | 56.2% (113/201 chars) |

## By capture

| Group | Pages flat and upright (corner error within limit) | Roll number exact, one mark per column (b) | Correct refusal, blank or double marks | Field detection (IoU at or above threshold) | Complete record correct | Silent errors, of all sheets | Review rate | CER printed text | CER handwritten text |
|---|---|---|---|---|---|---|---|---|---|
| photo | 3/3 (100.0%) | 2/2 (100.0%) | 1/1 (100.0%) | 26/27 (96.3%) | 0/3 (0.0%) | 0/3 (0.0%) | 3/3 (100.0%) | 18.8% (6/32 chars) | 57.1% (100/175 chars) |
| photo_dark | 3/3 (100.0%) | 2/3 (66.7%) | not applicable (0 sheets) | 25/27 (92.6%) | 0/3 (0.0%) | 0/3 (0.0%) | 3/3 (100.0%) | 0.0% (0/28 chars) | 52.9% (90/170 chars) |
| scan_clean | 3/3 (100.0%) | 3/3 (100.0%) | not applicable (0 sheets) | 27/27 (100.0%) | 1/3 (33.3%) | 0/3 (0.0%) | 2/3 (66.7%) | 11.7% (7/60 chars) | 28.4% (44/155 chars) |
| scan_skewed | 2/3 (66.7%) | 2/3 (66.7%) | not applicable (0 sheets) | 18/27 (66.7%) | 2/3 (66.7%) | 0/3 (0.0%) | 3/3 (100.0%) | 31.4% (53/169 chars) | not applicable |

## By writing

| Group | Pages flat and upright (corner error within limit) | Roll number exact, one mark per column (b) | Correct refusal, blank or double marks | Field detection (IoU at or above threshold) | Complete record correct | Silent errors, of all sheets | Review rate | CER printed text | CER handwritten text |
|---|---|---|---|---|---|---|---|---|---|
| handwritten | 9/9 (100.0%) | 7/8 (87.5%) | 1/1 (100.0%) | 78/81 (96.3%) | 1/9 (11.1%) | 0/9 (0.0%) | 8/9 (88.9%) | 10.8% (13/120 chars) | 46.8% (234/500 chars) |
| printed | 2/3 (66.7%) | 2/3 (66.7%) | not applicable (0 sheets) | 18/27 (66.7%) | 2/3 (66.7%) | 0/3 (0.0%) | 3/3 (100.0%) | 31.4% (53/169 chars) | not applicable |

Hardware: AMD64 Family 25 Model 80 Stepping 0, AuthenticAMD, 12 threads, 8.0 GB RAM, Windows-11-10.0.26300-SP0. Times exclude model loading.
