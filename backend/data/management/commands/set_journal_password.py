"""Set the shared journal password without accepting it on the command line."""
from getpass import getpass
from pathlib import Path
from tempfile import NamedTemporaryFile

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Задать или сменить пароль журнала. Все предыдущие сеансы завершатся.'

    def handle(self, *args, **options):
        password = getpass('Новый пароль журнала: ')
        if not 10 <= len(password) <= 256:
            raise CommandError('Длина пароля от 10 до 256 символов.')
        if getpass('Повторите пароль: ') != password:
            raise CommandError('Пароли не совпадают.')
        target = Path(settings.JOURNAL_PASSWORD_FILE)
        stream = NamedTemporaryFile(dir=target.parent, delete=False, mode='w',
                                    encoding='ascii', prefix='.journal-password.')
        temporary = Path(stream.name)
        try:
            with stream:
                stream.write(make_password(password))
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        self.stdout.write('Пароль журнала обновлён.')
