"""Read stationery defaults and render a reviewed draft without storing the document."""
import json
from io import BytesIO
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from django.conf import settings
from django.contrib.auth import get_user_model
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST


@never_cache
@require_GET
def memo_profile(request):
    profile = settings.JOURNAL_PASSWORD_FILE.with_name('.memo.json')
    if profile.is_file():
        values = json.loads(profile.read_text(encoding='utf-8-sig'))
        return JsonResponse({'ok': True, 'result': {
            key: values[key] for key in ('school', 'teacher', 'signature', 'director')
        }})
    surname = getattr(settings, 'TEACHER_SURNAME', '')
    if not surname:
        # Do not infer a surname from a login or choose between namesakes.
        staff = get_user_model().objects.filter(is_active=True, is_staff=True).exclude(last_name='')
        if request.user.is_authenticated:
            staff = staff.filter(pk=request.user.pk)
        names = [last.strip() for first, last in staff.values_list('first_name', 'last_name')
                 if first.strip().casefold() in ('георгий', 'георгий юрьевич')]
        if len(names) == 1:
            surname = names[0]
    return JsonResponse({'ok': True, 'result': {
        'surname': surname, 'school': getattr(settings, 'SCHOOL_NAME', ''),
    }})


def paragraph(text, align, before=0, indent=False, bold=False, signature=None):
    def run(value):
        return ('<w:r><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman"/>'
                + ('<w:b/>' if bold else '') +
                f'<w:sz w:val="28"/></w:rPr><w:t xml:space="preserve">{escape(value)}</w:t></w:r>')

    tabs = '<w:tabs><w:tab w:val="right" w:pos="9072"/></w:tabs>' if signature is not None else ''
    first = '<w:ind w:firstLine="709"/>' if indent else ''
    tail = '<w:r><w:tab/></w:r>' + run(signature) if signature is not None else ''
    return (f'<w:p><w:pPr>{tabs}<w:spacing w:before="{before}" w:after="0" w:line="300" '
            f'w:lineRule="auto"/>{first}<w:jc w:val="{align}"/></w:pPr>{run(text)}{tail}</w:p>')


@never_cache
@require_POST
def memo_docx(request):
    fields = ('recipient', 'school', 'director', 'title', 'body', 'date', 'signature')
    values = [request.POST.get(key, '').strip() for key in fields]
    text = ''.join(values)
    if not all(values) or len(text) > 100000 or any(
        (ord(c) < 32 and c not in '\t\r\n') or c in '\ufffe\uffff' for c in text
    ):
        return HttpResponseBadRequest()
    output = BytesIO()
    with ZipFile(output, 'w', ZIP_DEFLATED) as archive:
        archive.writestr('[Content_Types].xml', """
            <Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
              <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
              <Override PartName="/word/document.xml"
                ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
            </Types>""")
        archive.writestr('_rels/.rels', """
            <Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
              <Relationship Id="rId1" Target="word/document.xml"
                Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"/>
            </Relationships>""")
        recipient, school, director, title, body, date, signature = values
        paragraphs = [paragraph(line, 'right') for line in (recipient, school, director)]
        paragraphs.append(paragraph(title, 'center', 480, bold=True))
        paragraphs.extend(paragraph(line, 'both', 300 if index == 0 else 0, indent=True)
                          for index, line in enumerate(body.splitlines()))
        paragraphs.append(paragraph(date, 'left', 720, signature='____________  ' + signature))
        archive.writestr('word/document.xml',
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:body>' + ''.join(paragraphs) +
            '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
            '<w:pgMar w:top="1134" w:bottom="1134" w:left="1700" w:right="1134" '
            'w:header="708" w:footer="708" w:gutter="0"/></w:sectPr></w:body></w:document>')
    return HttpResponse(output.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        headers={'Content-Disposition': 'attachment; filename="draft.docx"'})
