"""Local adapters for photographed answer sheets. No network or student lookup."""
import csv
import io
import os
import re
import subprocess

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


def text_lines(image):
    """Tesseract word boxes in the same coordinates as the displayed image."""
    proc = subprocess.run(['tesseract', 'stdin', 'stdout', '-l', 'rus+eng', '--psm', '6', 'tsv'],
                          input=jpeg(image), capture_output=True, timeout=18, check=True,
                          env=dict(os.environ, OMP_THREAD_LIMIT='1'))
    groups = {}
    for row in csv.DictReader(io.StringIO(proc.stdout.decode()), delimiter='\t', quoting=csv.QUOTE_NONE):
        if not row['text'] or row['level'] != '5':
            continue
        key = tuple(row[k] for k in ('block_num', 'par_num', 'line_num'))
        groups.setdefault(key, []).append(row)
    for words in groups.values():
        left = min(int(w['left']) for w in words)
        top = min(int(w['top']) for w in words)
        right = max(int(w['left']) + int(w['width']) for w in words)
        bottom = max(int(w['top']) + int(w['height']) for w in words)
        text = ' '.join(w['text'] for w in words)
        match = re.match(r'^(?:№|[Зз]адание)?\s*(\d{1,3})\s*[.):\-]\s*(.*)', text)
        confidence = round(min(float(w['conf']) for w in words))
        yield dict(text=text, number=match[1] if match else '', answer=match[2] if match else '',
                   confidence=confidence, uncertain=confidence < 85 or not match,
                   box=[left, top, right, bottom])


def orient(scan):
    factor = min(1, 1050 / max(scan.shape[:2]))
    preview = cv.resize(scan, None, fx=factor, fy=factor, interpolation=cv.INTER_AREA)
    def score(turn):
        return sum(len(r['text']) * max(0, r['confidence'] - 40)
                   for r in text_lines(np.rot90(preview, -turn)))
    ranks = sorted(((score(t), t) for t in range(4)), reverse=True)
    if ranks[0][0] < 120 or ranks[0][0] <= 1.15 * ranks[1][0]:
        return 0, True
    return ranks[0][1], False


def process(data, bounds=None, rotation=None):
    image = decode(data)
    try:
        points = bounds or corners(image)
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
        except (OSError, subprocess.SubprocessError, cv.error, ValueError):
            rotation, uncertain = 0, True
    scan = np.rot90(scan, -rotation).copy()
    try:
        lines = list(text_lines(scan))[:200]
    except (OSError, subprocess.SubprocessError, cv.error, ValueError):
        problems.append('Ошибка локального распознавания')
        lines = []
    if uncertain or problems:
        for line in lines:
            line['uncertain'] = True
    return jpeg(scan), dict(points=points, rotation=rotation, problems=problems,
                            orientation=uncertain, lines=lines, size=list(scan.shape[1::-1]), automatic=True)
