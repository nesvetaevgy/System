import json
from io import BytesIO
from PIL import Image
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase

from data.models import Class, Graph, Lesson, Subject
from . import papers


class ScanSessionTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(self.settings(STATE_DIR=self.root, MEDIA_ROOT=self.root / 'media'))
        self.enterContext(patch.dict('os.environ', JOURNAL_PAPER_DIR=str(self.root / 'paper')))
        self.enterContext(patch('interface.papers.present', return_value={'1': 'A', '2': 'B'}))
        self.vision = Mock()
        self.enterContext(patch.dict('sys.modules', {'interface.paper_vision': self.vision}))
        self.enterContext(patch('interface.paper_vision', self.vision, create=True))
        self.enterContext(patch('interface.papers.pairing', return_value=''))
        self.jobs = self.enterContext(patch('interface.papers.jobs', set()))
        self.worker = self.enterContext(patch('interface.papers.worker'))
        self.lesson = Lesson.objects.create(class_pk=Class.objects.create(title='Test'),
            subject_pk=Subject.objects.create(title='Test'), quarter=1, date='2026-10-15')
        self.graph = Graph.objects.create(label='Test')
        self.lesson.graphs_pk.add(self.graph)
        self.version = 0

    def send(self, action, **fields):
        data = dict(lesson=self.lesson.pk, graph=self.graph.pk, action=action, version=self.version)
        data.update(fields)
        response = papers.dispatch(RequestFactory().post('/', data))
        state = json.loads(response.content)
        self.version = state['version']
        return state

    def upload(self, version, capture, content):
        stream = BytesIO()
        Image.new('RGB', (480, 640), (content[0], content[-1], 0)).save(stream, 'PNG')
        return self.send('upload', student='1', version=version, capture=capture * 32,
                         photo=SimpleUploadedFile('scan.png', stream.getvalue()))

    def test_lost_ack_processing_failure_and_retry(self):
        self.send('bind', student='1')
        first = self.upload(1, 'a', b'one')
        self.assertEqual(first, self.upload(1, 'a', b'one'))
        self.upload(2, 'b', b'two')
        self.send('next', student='1')
        state = self.send('skip_rest')
        self.assertEqual(state['skipped'], ['2'])
        self.assertEqual(len(state['works']['1']['pages']), 2)
        self.worker.submit.assert_not_called()
        self.vision.decode.assert_not_called()
        self.assertTrue(all(p['deferred'] and not p['busy'] for p in state['works']['1']['pages']))
        self.assertTrue(self.send('archive')['packing'])
        self.send('status')
        self.assertEqual(self.worker.submit.call_count, 2)
        self.vision.process.side_effect = ValueError()
        self.vision.decode.side_effect = OSError()
        for call in self.worker.submit.call_args_list:
            papers.process(*call.args[1:])
        pages = self.send('status')['works']['1']['pages']
        self.assertTrue(all(page['failed'] and not page['busy'] for page in pages))
        self.vision.process.side_effect = None
        self.vision.process.return_value = (b'photo', dict(problems=[]))
        for page in reversed(pages):
            self.send('retry', page=page['id'])
            papers.process(*self.worker.submit.call_args.args[1:])
        pages = self.send('status')['works']['1']['pages']
        self.assertEqual([p['capture'] for p in pages], ['a'*32, 'b'*32])
        self.assertFalse(any(p['failed'] or p['busy'] for p in pages))
        self.assertFalse(self.graph.files_pk.exists())
        self.assertEqual(self.lesson.puncts, [])
