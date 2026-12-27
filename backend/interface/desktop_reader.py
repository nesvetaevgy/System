"""Dev only: relay reader requests over docker exec stdio, never over a published port."""
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time

SOCKET = '/tmp/journal-reader.sock'
ACTIONS = ('sync', 'status', 'close')
UNAVAILABLE = 'Нет связи с браузером. Запустите журнал через ярлык и повторите загрузку.'


def request(owner, action):
    if os.environ.get('JOURNAL_MODE') != 'dev' or action not in ACTIONS:
        return {'status': 'error', 'message': UNAVAILABLE}
    # A shortcut may have just started the relay.
    for attempt in range(10):
        try:
            with socket.socket(socket.AF_UNIX) as client:
                client.settimeout(8)
                client.connect(SOCKET)
                client.sendall(json.dumps([owner, action]).encode() + b'\n')
                with client.makefile('rb') as reply:
                    return json.loads(reply.readline())
        except (FileNotFoundError, ConnectionRefusedError):
            if attempt < 9:
                time.sleep(.25)
        except (OSError, ValueError):
            break
    return {'status': 'error', 'message': UNAVAILABLE}


def relay():
    import fcntl
    import select
    if os.environ.get('JOURNAL_MODE') != 'dev':
        return
    with open(SOCKET + '.lock', 'a') as lock, socket.socket(socket.AF_UNIX) as listener:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return  # A repeated shortcut must not replace the active reader.
        Path(SOCKET).unlink(missing_ok=True)
        listener.bind(SOCKET)
        os.chmod(SOCKET, 0o600)
        listener.listen(4)
        while True:
            readable, _, _ = select.select([listener, sys.stdin.buffer], [], [])
            if sys.stdin.buffer in readable:
                return  # The Windows process disconnected.
            client, _ = listener.accept()
            with client:
                client.settimeout(5)
                try:
                    with client.makefile('rb') as incoming:
                        line = incoming.readline(256)
                    if not line.endswith(b'\n'):
                        continue
                    sys.stdout.buffer.write(line)
                    sys.stdout.buffer.flush()
                    response = sys.stdin.buffer.readline()
                    if not response:
                        return
                    client.sendall(response)
                except (TimeoutError, ConnectionError):
                    continue


def respond(line, dispatch):
    from .dnevnik import DiaryError
    try:
        owner, action = json.loads(line)
        if re.fullmatch(r'[a-f0-9-]{36}', owner) and action in ACTIONS:
            return dispatch(owner, action)
    except DiaryError as exc:
        return {'status': 'error', 'message': str(exc)}
    except (ValueError, TypeError):
        pass
    return {'status': 'error', 'message': UNAVAILABLE}


def desktop(container):
    from . import dnevnik
    if not re.fullmatch('[a-f0-9]{12,64}', container):
        raise ValueError('Invalid container')
    with subprocess.Popen(['docker', 'exec', '-i', container, 'python', '-B', '-m',
                           'interface.desktop_reader'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)) as pipe:
        try:
            for line in pipe.stdout:
                reply = respond(line, dnevnik.dispatch)
                pipe.stdin.write(json.dumps(reply, ensure_ascii=False).encode() + b'\n')
                pipe.stdin.flush()
        finally:
            reader = dnevnik._reader
            if reader is not None:
                reader.stopping.set()
                reader.join(timeout=5)


if __name__ == '__main__':
    if len(sys.argv) == 1:
        relay()
    else:
        desktop(sys.argv[1])
