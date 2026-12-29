"""Offline print formats for the versioned journal previews."""
from io import BytesIO
import os
from pathlib import Path
import re
from xml.etree import ElementTree
from xml.sax.saxutils import escape

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.shared import Mm, Pt
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate

DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
WIDTHS = [28, 24, 20, 10, 10, 10, 13, 11, 12, 10, 10, 18, 20, 20, 20, 21]


def performance_headers():
    source = Path(__file__).with_name('ods') / 'content.xml'
    rows = ElementTree.parse(source).findall('.//{*}table-row')
    # Flatten the ODS group heading into its nine individual grade columns.
    top, bottom = [[''.join(c.itertext()).strip() for c in row] for row in rows[2:4]]
    return top[:3] + bottom[3:12] + top[5:9]


def display(value):
    if isinstance(value, float):
        return str(value).replace('.', ',')
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]', '', str(value))


def docx(data):
    document = Document()
    section = document.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = Mm(297), Mm(210)
    section.left_margin = section.right_margin = Mm(12)
    section.top_margin = section.bottom_margin = Mm(14)
    normal = document.styles['Normal']
    normal.font.name = 'Arial'
    normal.font.size = Pt(9)
    normal.paragraph_format.space_after = Pt(3)
    normal.paragraph_format.space_before = Pt(3)
    normal.paragraph_format.line_spacing = 1.1
    document.add_paragraph().add_run('Успеваемость').bold = True
    document.add_paragraph(display(data['title']))
    table = document.add_table(rows=0, cols=len(WIDTHS))
    table.style = 'Table Grid'
    table.autofit = False
    for column, width in zip(table.columns, WIDTHS):
        column.width = Mm(width)
    for i, values in enumerate([performance_headers(), *data['rows']]):
        row = table.add_row()
        if not i:
            row._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
        for cell, value in zip(row.cells, values):
            paragraph = cell.paragraphs[0]
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            paragraph.add_run(display(value)).bold = not i
    out = BytesIO()
    document.save(out)
    return out.getvalue()


def pdf(data):
    from .programs import HEADERS
    if 'Journal' not in pdfmetrics.getRegisteredFontNames():
        font = (Path(os.environ['WINDIR']) / 'Fonts' / 'arial.ttf' if os.name == 'nt'
                else Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'))
        pdfmetrics.registerFont(TTFont('Journal', str(font)))
    programs = 'lines' in data
    widths = [10, 40, 30, 22, 30, 125] if programs else WIDTHS
    headings = HEADERS if programs else performance_headers()
    out = BytesIO()
    doc = SimpleDocTemplate(out, pagesize=landscape(A4), leftMargin=30, rightMargin=30,
                            topMargin=32, bottomMargin=32)
    title = ParagraphStyle('title', fontName='Journal', fontSize=13, leading=17, spaceAfter=6)
    text = ParagraphStyle('text', fontName='Journal', fontSize=10, leading=14, spaceAfter=10)
    body = ParagraphStyle('cell', fontName='Journal', fontSize=10 if programs else 9,
                          leading=13, alignment=1)
    lines = data.get('lines', ['Успеваемость', data['title']])
    story = [Paragraph(escape(display(lines[0])), title),
             Paragraph(escape(display(' · '.join(lines[1:]))), text)]
    rows = [[Paragraph(escape(display(v)), body) for v in row] for row in [headings, *data['rows']]]
    table = LongTable(rows, colWidths=[(doc.width - 14) * w / sum(widths) for w in widths],
                      repeatRows=1, splitInRow=1, style=[
                          ('GRID', (0, 0), (-1, -1), 0.5, '#596575'),
                          ('BACKGROUND', (0, 0), (-1, 0), '#e2eaf2'),
                          ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                          ('LEFTPADDING', (0, 0), (-1, -1), 2),
                          ('RIGHTPADDING', (0, 0), (-1, -1), 2),
                          ('TOPPADDING', (0, 0), (-1, -1), 5),
                          ('BOTTOMPADDING', (0, 0), (-1, -1), 5)])
    doc.build([*story, table])
    return out.getvalue()
