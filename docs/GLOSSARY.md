# Glossary

| Term | Meaning |
|---|---|
| OCR | Optical Character Recognition. Turning a picture of text into text |
| OMR | Optical Mark Recognition. Detecting which bubbles are filled |
| Pretrained model | A model someone else already trained, used as it is |
| Ground truth | The correct answers, checked by a person |
| Dev and test split | Dev sheets are for building and tuning. Test sheets are kept unseen to give a fair final score |
| Data leak | Test answers influencing the system, which makes the score look better than it is |
| Perspective distortion | The page looks like a tilted shape because the camera was not directly above it |
| Homography | A 3 x 3 matrix that maps a tilted page to a flat one |
| Rectify | Make the page flat, straight and upright |
| Deskew | Correct a small rotation |
| Thresholding | Turning a gray image into black and white |
| CLAHE | A way to improve contrast separately in each part of an image |
| Contour | The outline of a shape found in an image |
| Morphology | Image operations that grow, shrink or pick out shapes, for example long lines |
| Fill score | How dark the inside of a bubble is compared with the paper around it |
| Label anchor | A printed label such as "Father's Name", used to find the value beside it |
| Fuzzy matching | Matching text that is almost the same, to allow for OCR mistakes |
| IoU | Overlap of two boxes divided by their combined area. 1 is perfect, 0 is no overlap |
| CER | Character Error Rate. Character mistakes divided by the number of true characters |
| Silent error | A wrong value that was not flagged for review |
| Confidence | How sure an engine says it is. It is not a true probability |
| Audit trail | A record of who changed what, and when |
| Hook | A script Claude Code runs automatically, here to protect the test sheets |
