"""Local adapters for photographed answer sheets. No network or student lookup."""
import io

import cv2 as cv
import numpy as np
from PIL import Image, ImageOps

cv.setNumThreads(1)


def decode(data):
    with Image.open(io.BytesIO(data)) as source:
        if source.format not in ('JPEG', 'PNG', 'WEBP') or not 240 <= min(source.size) or source.width * source.height > 24000000:
            raise ValueError('Нужен снимок JPG, PNG или WebP до 24 Мп.')
        source.draft('RGB', (1700, 1700))
        photo = ImageOps.exif_transpose(source).convert('RGB')
        photo.thumbnail((2400, 2400))
        return cv.cvtColor(np.asarray(photo), cv.COLOR_RGB2BGR)


def jpeg(image):
    return cv.imencode('.jpg', image, [cv.IMWRITE_JPEG_QUALITY, 94])[1].tobytes()


def corners(image):
    h, w = image.shape[:2]
    gray = cv.cvtColor(image, cv.COLOR_BGR2GRAY)
    _, mask = cv.threshold(cv.GaussianBlur(gray, (7, 7), 0), 0, 255, cv.THRESH_OTSU)
    contours, _ = cv.findContours(mask, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)
    for contour in sorted(contours, key=cv.contourArea, reverse=True)[:4]:
        if cv.contourArea(contour) < .24 * w * h:
            break
        poly = cv.approxPolyDP(contour, .018 * cv.arcLength(contour, True), True)
        if len(poly) != 4 or not cv.isContourConvex(poly):
            continue
        pts = poly[:, 0].astype(float) / [w, h]
        pts = np.roll(pts, -np.argmin(pts.sum(axis=1)), axis=0)
        if pts[1, 0] < pts[3, 0]:
            pts = pts[[0, 3, 2, 1]]
        return pts.round(4).tolist()
    return [[0, 0], [1, 0], [1, 1], [0, 1]]


def rectify(image, points):
    pts = np.asarray(points, dtype=np.float32)
    if pts.shape != (4, 2) or not np.all((pts >= 0) & (pts <= 1)) or not cv.isContourConvex(pts) or cv.contourArea(pts, oriented=True) < .12:
        raise ValueError('Уточните четыре угла листа по часовой стрелке.')
    pts *= image.shape[1::-1]
    a, b, c, d = np.linalg.norm(pts - np.roll(pts, 1, axis=0), axis=1)
    w, h = int(max(b, d)), int(max(a, c))
    target = np.float32([[0, 0], [w-1, 0], [w-1, h-1], [0, h-1]])
    return cv.warpPerspective(image, cv.getPerspectiveTransform(pts, target), (w, h), borderMode=cv.BORDER_REPLICATE)


def quality(scan):
    gray = cv.cvtColor(scan, cv.COLOR_BGR2GRAY)
    warnings = []
    if min(gray.shape) < 420 or cv.Laplacian(gray, cv.CV_64F).var() < 38:
        warnings.append('Недостаточная резкость')
    light = cv.resize(gray, (20, 20), interpolation=cv.INTER_AREA).astype(float)
    if np.percentile(light, 10) < 115 or np.ptp(np.percentile(light, [5, 95])) > 90:
        warnings.append('Тень или слабое освещение')
    if np.mean(light > 253) > .025 and np.median(light) < 236:
        warnings.append('Возможен блик')
    return warnings


def orient(scan):
    """Estimate writing direction from aligned line starts, without reading glyphs."""
    scale = min(1, 960 / max(scan.shape[:2]))
    gray = cv.resize(cv.cvtColor(scan, cv.COLOR_BGR2GRAY), None, fx=scale, fy=scale, interpolation=cv.INTER_AREA)
    mask = cv.adaptiveThreshold(gray, 255, cv.ADAPTIVE_THRESH_GAUSSIAN_C, cv.THRESH_BINARY_INV, 31, 14)
    margin = max(2, min(mask.shape) // 40)
    mask = mask[margin:-margin, margin:-margin]

    def alignment(ink):
        h, w = ink.shape
        rows = np.count_nonzero(ink, axis=1) > w * .018
        rows = cv.morphologyEx(rows.astype(np.uint8), cv.MORPH_CLOSE, np.ones((5, 1), np.uint8)).ravel().astype(bool)
        edges = np.flatnonzero(np.diff(np.r_[False, rows, False]))
        starts = []
        for a, b in edges.reshape(-1, 2):
            if 4 <= b-a <= h * .12:
                xs = np.flatnonzero(ink[a:b].any(axis=0))
                if xs[-1]-xs[0] > max(2*(b-a), w*.09) and np.diff(xs).max(initial=0) < 1.6*(b-a):
                    starts.append(xs[0] / w)
        # Prefer several left-aligned lines with a small leading margin.
        return max((sum(abs(x-y) < .035 for y in starts) * (1-x) for x in starts), default=0)

    ranks = sorted(((alignment(np.rot90(mask, -t)), t) for t in range(4)), reverse=True)
    if ranks[0][0] < 2 or ranks[0][0] <= 1.2 * ranks[1][0]:
        return 0, True
    return ranks[0][1], False


def process(data, bounds=None, rotation=None):
    image = decode(data)
    try:
        points = bounds or corners(image)
        if not bounds:
            pts = np.asarray(points)
            # Leave a safety margin. An edge running off-frame is not a safe crop.
            if pts.min() < .005 or pts.max() > .995 or cv.contourArea(pts.astype(np.float32)) < .36:
                raise ValueError()
            points = np.clip(pts + .02 * (pts - pts.mean(axis=0)), 0, 1).tolist()
        scan = rectify(image, points)
    except (cv.error, ValueError):
        points = [[0, 0], [1, 0], [1, 1], [0, 1]]
        scan = image
    problems = quality(scan)
    if not bounds and any(v < .003 or v > .997 for xy in points for v in xy):
        problems.append('Границы листа определены неточно')
    uncertain = False
    if rotation is None:
        try:
            rotation, uncertain = orient(scan)
        except (OSError, cv.error, ValueError):
            rotation, uncertain = 0, True
    scan = np.rot90(scan, -rotation).copy()
    return jpeg(scan), dict(points=points, rotation=rotation, problems=problems,
                            orientation=uncertain, size=list(scan.shape[1::-1]), automatic=True)
