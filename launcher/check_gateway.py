"""Check the dedicated HTTPS gateway before handing it to ngrok."""
import http.client

from .launch_journal import HEALTH, HOST, HTTP_TIMEOUT, READY, start_services


def verify_gateway():
    # Verify both closed anonymous access and HTTPS enforcement before the tunnel starts.
    for scheme, path, status in (
        ('http', HEALTH, 403),
        ('https', HEALTH, 200),
        ('https', '/interface/get_journal', 401),
    ):
        connection = http.client.HTTPConnection(HOST, 8088, timeout=HTTP_TIMEOUT)
        try:
            headers = {'Host': 'probe.ngrok-free.dev', 'X-Forwarded-Proto': scheme}
            connection.request('GET', path, headers=headers)
            response = connection.getresponse()
            if response.getheader('X-Journal-Proxy') != 'public-v1':
                raise RuntimeError('На порту 8088 нет ожидаемого прокси журнала.')
            if response.status != status:
                raise RuntimeError(f'Порт 8088, {path}: ожидался HTTP {status}, получен {response.status}.')
            if status == 200 and response.read(len(READY) + 1) != READY:
                raise RuntimeError('На порту 8088 не обнаружен шлюз журнала.')
        finally:
            connection.close()


if __name__ == '__main__':
    start_services()
    verify_gateway()
