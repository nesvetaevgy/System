"""Run one Waitress process behind the journal gateway in Docker."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import time


def main():
    mode = os.environ['JOURNAL_MODE']
    if mode not in ('dev', 'main'):
        raise ValueError('Unknown journal mode')
    # Only the selected gateway is reachable outside the container.
    config = Path('/app/nginx.conf').read_text()
    port = 80 if mode == 'dev' else 8088
    config = config.replace(f'listen 127.0.0.1:{port};', f'listen 0.0.0.0:{port};')
    if mode == 'dev':
        config = config.replace("proxy_set_header Host 127.0.0.1;", "proxy_set_header Host $http_host;", 1)
        # The local Django admin needs its own origin. Never forward gateway headers.
        admin = """
    server {
        listen 8001;
        server_name localhost 127.0.0.1;
        if ($host !~ "^(localhost|127[.]0[.]0[.]1)$") { return 403; }
        location ~ ^/(admin/|static/(admin|django_jsonform)/) {
            proxy_set_header Host $http_host;
            proxy_set_header X-Journal-Gateway "";
            proxy_set_header X-Journal-Scheme "";
            proxy_set_header X-Journal-Host "";
            proxy_pass http://127.0.0.1:8000;
        }
        location / { return 404; }
    }
"""
        config = config.rstrip().removesuffix('}') + admin + '}'
    Path('/tmp/logs').mkdir(exist_ok=True)
    Path('/tmp/journal.conf').write_text(config)
    nginx = ['nginx', '-p', '/tmp/', '-c', '/tmp/journal.conf', '-g', 'daemon off; pid /tmp/nginx.pid;']
    subprocess.run([*nginx, '-t'], check=True)
    children = []

    def shutdown(*_):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, shutdown)
    try:
        children.append(subprocess.Popen([sys.executable, '-m', 'waitress', '--listen=127.0.0.1:8000',
                                          '--max-request-body-size=537919488', 'web.wsgi:application']))
        children.append(subprocess.Popen(nginx))
        while all(child.poll() is None for child in children):
            time.sleep(.5)
        raise SystemExit(1)
    finally:
        for child in reversed(children):
            child.terminate()
            child.wait(timeout=4)


if __name__ == '__main__':
    main()
