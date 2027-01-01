"""Run inside journal-paper-pilot. Synthetic documents only."""
import shutil
assert not shutil.which("tesseract")
import cv2 as cv
import numpy as np
from interface.paper_vision import jpeg, process, quality

sheet = np.full((1150, 840, 3), 235, np.uint8)
for i, line in enumerate(['Mathematics Test', '1. 123', '2. 45', '3. 808', '4. 3/7', '5. 126', '6. 45', '7. 54']):
    cv.putText(sheet, line, (65, 100 + i*125), cv.FONT_HERSHEY_SIMPLEX, 2, (15, 15, 15), 4, cv.LINE_AA)
photo = cv.warpPerspective(sheet, cv.getPerspectiveTransform(
    np.float32([[0,0],[839,0],[839,1149],[0,1149]]),
    np.float32([[95,75],[950,115],[890,1280],[120,1190]])), (1040, 1360))
for turn in range(4):
    result, data = process(jpeg(np.rot90(photo, turn)))
    print(turn, data['rotation'], data['problems'], flush=True)
    assert data['rotation'] == turn and 'lines' not in data
    normalized = cv.imdecode(np.frombuffer(result, np.uint8), cv.IMREAD_GRAYSCALE)
    assert normalized.shape[0] > normalized.shape[1]
    if not turn:
        baseline = normalized
    else:
        assert cv.absdiff(normalized, baseline).mean() < 4
assert quality(cv.GaussianBlur(sheet, (35,35), 10))
shadow = sheet.copy()
shadow[:, :280] //= 3
assert any('Тень' in w for w in quality(shadow))
glare = sheet.copy()
glare[200:600, 100:400] = 255
assert any('блик' in w for w in quality(glare))
_, edge = process(jpeg(np.rot90(sheet, 1)))
assert edge['problems'] and edge['rotation'] == 1
assert edge['size'] == [840, 1150]
_, blank = process(jpeg(np.full_like(sheet, 250)))
assert blank['orientation'] and blank['size'] == [840, 1150]
print('OK')
