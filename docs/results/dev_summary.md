# Evaluation: dev split, pipeline `full`

Run `20261223-155500-dev`, commit `v0.1.0-final-eval-dirty`, config `2712afb8ed8a`, 24 sheets.

Roll number on blank or double-marked sheets: `null` plus review is the right answer. It counts under correct refusal, and as not correct in (a) and in complete-record accuracy. In CER, a refused roll number costs all its characters, so refusing cannot improve CER.

| Metric | Result |
|---|---|
| Pages flat and upright (corner error within limit) | 24/24 (100.0%) |
| Roll number exact, all sheets (a) | 19/24 (79.2%) |
| Roll number exact, one mark per column (b) | 19/19 (100.0%) |
| Correct refusal, blank or double marks | 5/5 (100.0%) |
| Student name exact | 16/24 (66.7%) |
| Father name exact | 11/23 (47.8%) |
| Field detection (IoU at or above threshold) | 213/216 (98.6%) |
| Value area fully covered | 122/216 (56.5%) |
| Complete record correct | 2/24 (8.3%) |
| Silent errors, of sheets marked review not required | 0/1 (0.0%) |
| Silent errors, of all sheets | 0/24 (0.0%) |
| Review rate | 23/24 (95.8%) |
| Agrees with expected_review | 12/24 (50.0%) |
| Agrees with expected_review, without dark photos | 6/18 (33.3%) |
| CER printed text | 30.3% (249/822 chars) |
| CER handwritten text | 52.8% (431/816 chars) |
| CER all fields | 39.3% (720/1830 chars) |
| Time per sheet (mean / median / p95) | 7576 / 7237 / 10643 ms |

## Per field

| Field | Correct | CER (final) | CER (raw) | Outcomes |
|---|---|---|---|---|
| student_name | 16/24 (66.7%) | 31.8% (89/280 chars) | 10.7% (30/280 chars) | correct 16, refused 8 |
| father_name | 12/24 (50.0%) | 51.8% (133/257 chars) | 16.3% (42/257 chars) | correct 12, refused 12 |
| roll_number | 19/24 (79.2%) | 20.8% (40/192 chars) | 2.6% (5/192 chars) | correct 19, refused 5 |
| registration_number | 6/24 (25.0%) | 75.3% (253/336 chars) | 12.2% (41/336 chars) | correct 6, refused 18 |
| class | 20/24 (83.3%) | 48.3% (14/29 chars) | 31.0% (9/29 chars) | correct 20, refused 4 |
| semester | 18/24 (75.0%) | 31.2% (15/48 chars) | 14.6% (7/48 chars) | correct 18, refused 5, wrong_status 1 |
| section | 18/24 (75.0%) | 27.3% (6/22 chars) | 90.9% (20/22 chars) | correct 18, refused 6 |
| subject_name | 17/24 (70.8%) | 30.2% (79/262 chars) | 13.7% (36/262 chars) | correct 17, refused 7 |
| subject_code | 13/24 (54.2%) | 42.7% (70/164 chars) | 20.7% (34/164 chars) | correct 13, wrong_value 1, refused 10 |
| exam_date | 21/24 (87.5%) | 8.8% (21/240 chars) | 5.0% (12/240 chars) | correct 21, wrong_value 1, refused 2 |

## By layout

| Group | Pages flat and upright (corner error within limit) | Roll number exact, one mark per column (b) | Correct refusal, blank or double marks | Field detection (IoU at or above threshold) | Complete record correct | Silent errors, of all sheets | Review rate | CER printed text | CER handwritten text |
|---|---|---|---|---|---|---|---|---|---|
| A | 8/8 (100.0%) | 6/6 (100.0%) | 2/2 (100.0%) | 72/72 (100.0%) | 0/8 (0.0%) | 0/8 (0.0%) | 8/8 (100.0%) | 17.2% (41/239 chars) | 43.6% (133/305 chars) |
| B | 8/8 (100.0%) | 6/6 (100.0%) | 2/2 (100.0%) | 72/72 (100.0%) | 2/8 (25.0%) | 0/8 (0.0%) | 7/8 (87.5%) | 28.6% (77/269 chars) | 47.4% (137/289 chars) |
| C | 8/8 (100.0%) | 7/7 (100.0%) | 1/1 (100.0%) | 69/72 (95.8%) | 0/8 (0.0%) | 0/8 (0.0%) | 8/8 (100.0%) | 41.7% (131/314 chars) | 72.5% (161/222 chars) |

## By capture

| Group | Pages flat and upright (corner error within limit) | Roll number exact, one mark per column (b) | Correct refusal, blank or double marks | Field detection (IoU at or above threshold) | Complete record correct | Silent errors, of all sheets | Review rate | CER printed text | CER handwritten text |
|---|---|---|---|---|---|---|---|---|---|
| photo | 6/6 (100.0%) | 4/4 (100.0%) | 2/2 (100.0%) | 54/54 (100.0%) | 0/6 (0.0%) | 0/6 (0.0%) | 6/6 (100.0%) | 34.5% (78/226 chars) | 48.0% (82/171 chars) |
| photo_dark | 6/6 (100.0%) | 5/5 (100.0%) | 1/1 (100.0%) | 52/54 (96.3%) | 0/6 (0.0%) | 0/6 (0.0%) | 6/6 (100.0%) | 46.6% (129/277 chars) | 87.0% (127/146 chars) |
| scan_clean | 6/6 (100.0%) | 4/4 (100.0%) | 2/2 (100.0%) | 54/54 (100.0%) | 2/6 (33.3%) | 0/6 (0.0%) | 5/6 (83.3%) | 13.0% (35/269 chars) | 43.3% (61/141 chars) |
| scan_skewed | 6/6 (100.0%) | 6/6 (100.0%) | not applicable (0 sheets) | 53/54 (98.1%) | 0/6 (0.0%) | 0/6 (0.0%) | 6/6 (100.0%) | 14.0% (7/50 chars) | 45.0% (161/358 chars) |

## By writing

| Group | Pages flat and upright (corner error within limit) | Roll number exact, one mark per column (b) | Correct refusal, blank or double marks | Field detection (IoU at or above threshold) | Complete record correct | Silent errors, of all sheets | Review rate | CER printed text | CER handwritten text |
|---|---|---|---|---|---|---|---|---|---|
| handwritten | 15/15 (100.0%) | 12/12 (100.0%) | 3/3 (100.0%) | 132/135 (97.8%) | 1/15 (6.7%) | 0/15 (0.0%) | 15/15 (100.0%) | 14.6% (30/206 chars) | 52.8% (431/816 chars) |
| printed | 9/9 (100.0%) | 7/7 (100.0%) | 2/2 (100.0%) | 81/81 (100.0%) | 1/9 (11.1%) | 0/9 (0.0%) | 8/9 (88.9%) | 35.6% (219/616 chars) | not applicable |

Hardware: AMD64 Family 25 Model 80 Stepping 0, AuthenticAMD, 12 threads, 8.0 GB RAM, Windows-11-10.0.26300-SP0. Times exclude model loading.
