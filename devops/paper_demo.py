"""Isolated scanner pilot, never attach the project backend or start a tunnel."""
from pathlib import Path
import getpass
import http.client
import os
import secrets
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import run

PORT = 18092
ORIGIN = f'http://127.0.0.1:{PORT}'
NAME = 'journal-paper-pilot'
SEED = """
import sys
from pathlib import Path
from django.contrib.auth.hashers import make_password
from django.core.management import call_command
from data.models import Class, Student, Subject, Graph, Lesson, Score
call_command('migrate', interactive=False, verbosity=0)
group = Class.objects.create(title='6Т')
subject = Subject.objects.create(title='Математика')
subject.classes_pk.add(group)
lesson = Lesson.objects.create(class_pk=group,subject_pk=subject,quarter=1,date='2026-09-15',
    theme='Пилот',theme_fact='Проверка',puncts=[dict(title=t,checked=True) for t in [
    'Опускаем все стулья','Становимся по рассадке','Достаем нужное','Садимся','Отмечаем присутствие',
    'Проверяем д/з','Получаем к/р','Момент информации','Проводим занятие','Сдаем к/р','Подводим итоги',
    'Задаём домашнее задание','Проверка парт','Поднимаем все стулья','Прощаемся','Пишем докладные при необходимости']])
graph=Graph.objects.create(label='К/Р')
lesson.graphs_pk.add(graph,Graph.objects.create(label='ОТВ'))
for surname in ['Пример','Участник','Пропуск','Отсутствует']:
    s=Student.objects.create(lastname=surname,firstname='Тест',class_pk=group,contacts=[])
    s.subjects_pk.add(subject)
    if surname=='Отсутствует':
        graph.scores_pk.add(Score.objects.create(student_pk=s,score='Н'))
Path('/state/.journal-password').write_text(make_password(sys.stdin.read()))
"""


def docker(*args, **kwargs):
    return subprocess.run(['docker', *args], check=True, **kwargs)


def launch(base, password, rebuild=True):
    run.require_branch('dev')
    if rebuild:
        run.build('dev')
    if not run.command('docker', 'images', '-q', 'journal-paper-vision'):
        docker('build', '-t', 'journal-paper-vision', '-', input=Path(__file__).with_name('Papers.Dockerfile').read_bytes())
    docker('build', '-t', NAME, '-', input=b"""FROM journal-paper-vision
WORKDIR /app/backend
COPY --from=school-journal:dev /app/ /app/
""")
    base.mkdir(exist_ok=False)
    (base / '.django-secret-key').write_text(secrets.token_urlsafe(64))
    mount = f'type=bind,source={base},target=/state'
    docker('run', '--rm', '--network', 'none', '-i', '--mount', mount, NAME, 'python', 'manage.py',
           'shell', '-c', SEED, input=password.encode())
    ident = subprocess.check_output(['docker', 'run', '-d', '--init', '--name', NAME, '--security-opt=no-new-privileges',
        '-p', f'127.0.0.1:{PORT}:80', '--mount', mount, '-e', 'JOURNAL_MODE=dev', '-e', 'JOURNAL_SCANNER=1', NAME],
        text=True).strip()
    for _ in range(60):
        try:
            c = http.client.HTTPConnection('127.0.0.1', PORT, timeout=3)
            c.request('GET', '/health/')
            response = c.getresponse()
            if response.status == 200 and response.getheader('X-Journal-Proxy') == 'local-v1' and response.read() == b'journal-ready':
                return ident
        except (OSError, http.client.HTTPException):
            pass
        finally:
            c.close()
        # nginx may return 502 briefly while Django starts.
        time.sleep(1)
    docker('stop', ident)
    docker('rm', ident)
    raise RuntimeError('Сканер не запустился.')


if __name__ == '__main__':
    password = getpass.getpass('Отдельный тестовый пароль: ')
    if len(password) < 12:
        raise SystemExit('Минимум 12 символов.')
    launch(Path(os.environ['LOCALAPPDATA']) / ('paper-pilot-' + secrets.token_hex(6)), password)
    print(ORIGIN)
