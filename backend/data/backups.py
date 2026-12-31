"""Local, signed journal snapshots. Only journal tables travel between copies."""
from contextlib import closing
from datetime import datetime
import hashlib
import hmac
import json
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile, ZIP_STORED

from django.utils import timezone
from django.utils.crypto import salted_hmac

LIMIT = 512 * 1024**2
DB = 'journal.sqlite3'
META = 'manifest.json'
VERSION = 1


def require(condition):
    if not condition:
        raise ValueError('Invalid journal backup')


def digest(stream):
    return hashlib.file_digest(stream, 'sha256').hexdigest()


def signature(meta):
    payload = json.dumps(meta, sort_keys=True, separators=(',', ':'))
    return salted_hmac('journal.backup.v1', payload, algorithm='sha256').hexdigest()


def tables(db):
    return [name for name, in db.execute(
        "SELECT name FROM sqlite_schema WHERE type='table' AND name GLOB 'data_*' ORDER BY name")]


def schema(db, legacy=False):
    rows = db.execute("SELECT sql FROM sqlite_schema WHERE tbl_name GLOB 'data_*' "
                      "AND tbl_name != ? ORDER BY name", ('data_lessonevent' if legacy else '',)).fetchall()
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


def check(db):
    require(db.execute('PRAGMA integrity_check').fetchall() == [('ok',)])
    require(not db.execute('PRAGMA foreign_key_check').fetchone())


def attachments(db):
    names = {name for name, in db.execute("SELECT file FROM data_file WHERE file != ''")}
    for name in names:
        require(not any(c in name for c in ('\\', ':', '\x00')))
        require(all(part and part not in ('.', '..') and not part.endswith((' ', '.'))
                    for part in name.split('/')))
    return sorted(names)


def snapshot(live, target):
    # Rebuild into a fresh file so freed pages cannot leak credentials or sessions.
    with closing(sqlite3.connect(':memory:')) as copy:
        live.backup(copy)
        check(copy)
        keep = tables(copy)
        require('data_lesson' in keep)
        migrations = [row[0] for row in copy.execute(
            "SELECT name FROM django_migrations WHERE app='data' ORDER BY name")]
        copy.execute('PRAGMA foreign_keys=OFF')
        for name, in copy.execute("SELECT name FROM sqlite_schema WHERE type='table'").fetchall():
            if name not in keep and not name.startswith('sqlite_'):
                copy.execute('DROP TABLE "' + name.replace('"', '""') + '"')
        copy.commit()
        copy.execute('VACUUM INTO ?', (str(target),))
        return migrations, attachments(copy)


def create(live, media, output):
    now = timezone.localtime()
    hashes = {}
    with TemporaryDirectory() as tmp, ZipFile(output, 'w') as archive:
        database = Path(tmp) / DB
        migrations, names = snapshot(live, database)
        paths = {DB: database}
        for name in names:
            path = media / name
            require(path.resolve(strict=True) == path.absolute() and path.is_file())
            paths['media/' + name] = path
        for key, path in paths.items():
            require(output.tell() + path.stat().st_size <= LIMIT)
            with path.open('rb') as src, archive.open(key, 'w') as dst:
                checksum = hashlib.sha256()
                while chunk := src.read(1024**2):
                    checksum.update(chunk)
                    dst.write(chunk)
                hashes[key] = checksum.hexdigest()
        meta = dict(date=now.isoformat(), version=VERSION, migrations=migrations,
                    schema=schema(live), sha256=hashes)
        meta['signature'] = signature(meta)
        archive.writestr(META, json.dumps(meta))
    require(output.tell() <= LIMIT)
    output.seek(0)
    return now.strftime('journal-%Y-%m-%d_%H-%M-%S.zip')


def unpack(live, source, root):
    source.seek(0, 2)
    require(source.tell() <= LIMIT)
    source.seek(0)
    with ZipFile(source) as archive:
        names = archive.namelist()
        require(len(names) == len(set(names)) and archive.getinfo(META).file_size <= 8 * 1024**2)
        require(all(info.compress_type == ZIP_STORED and not info.flag_bits & 1
                    for info in archive.infolist()))
        require(sum(info.file_size for info in archive.infolist()) <= LIMIT)
        meta = json.loads(archive.read(META))
        signed = meta.pop('signature')
        require(hmac.compare_digest(signed, signature(meta)))
        migrations = [row[0] for row in live.execute(
            "SELECT name FROM django_migrations WHERE app='data' ORDER BY name")]
        legacy = '0023_lessonevent' in migrations and meta['migrations'] == [
            name for name in migrations if name != '0023_lessonevent']
        require(meta['version'] == VERSION and meta['schema'] == schema(live, legacy))
        require(legacy or meta['migrations'] == migrations)
        require(set(names) == set(meta['sha256']) | {META})

        def extract(key, target):
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(key) as src, target.open('xb') as dst:
                shutil.copyfileobj(src, dst)
            with target.open('rb') as saved:
                require(hmac.compare_digest(digest(saved), meta['sha256'][key]))

        extract(DB, root / DB)
        with closing(sqlite3.connect(root / DB)) as db:
            check(db)
            require(schema(db) == meta['schema'])
            files = attachments(db)
        require(set(names) == {DB, META} | {'media/' + name for name in files})
        (root / 'media').mkdir()
        for name in files:
            extract('media/' + name, root / 'media' / name)
        return datetime.fromisoformat(meta['date']), signed


def prepare(live, root):
    # Keep local accounts and permissions. Replace every journal table including M2M and sequences.
    with closing(sqlite3.connect(root / 'next.sqlite3')) as db:
        live.backup(db)
        db.execute('ATTACH DATABASE ? AS saved', (str(root / DB),))
        db.execute('PRAGMA foreign_keys=OFF')
        with db:
            saved = {row[0] for row in db.execute("SELECT name FROM saved.sqlite_schema WHERE type='table'")}
            for name in tables(live):
                db.execute(f'DELETE FROM main."{name}"')
                if name == 'data_lessonevent' and name not in saved:
                    continue
                db.execute(f'INSERT INTO main."{name}" SELECT * FROM saved."{name}"')
            db.execute("DELETE FROM main.sqlite_sequence WHERE name GLOB 'data_*'")
            db.execute("INSERT INTO main.sqlite_sequence SELECT * FROM saved.sqlite_sequence WHERE name GLOB 'data_*'")
            db.execute('DELETE FROM main.django_session')
        check(db)


def recover(state):
    """The last atomic database rename commits the swap. Undo interrupted media moves."""
    pending = state / '.journal-backups' / 'pending'
    if not pending.exists():
        return
    media = state / 'mediafiles'
    old = pending / 'old'
    if (pending / 'next.sqlite3').exists() and old.exists():
        if media.exists():
            media.rename(pending / 'media')
        old.rename(media)
    finished = pending.with_name('finished-' + uuid4().hex)
    pending.rename(finished)
    shutil.rmtree(finished, ignore_errors=True)


def restore(live, state, root, close):
    require(live.execute('PRAGMA journal_mode').fetchone()[0] == 'delete')
    media = state / 'mediafiles'
    base = state / '.journal-backups'
    with TemporaryDirectory(dir=base) as tmp:
        with (Path(tmp) / 'before.zip').open('w+b') as out:
            name = create(live, media, out)
            unpack(live, out, Path(tmp) / 'verified')
        (Path(tmp) / 'before.zip').rename(base / ('before-' + uuid4().hex + '-' + name))
    prepare(live, root)
    close()
    media.mkdir(exist_ok=True)
    pending = base / 'pending'
    root.rename(pending)
    try:
        media.rename(pending / 'old')
        (pending / 'media').rename(media)
        (pending / 'next.sqlite3').replace(state / 'db.sqlite3')
    finally:
        recover(state)
