"""Immutable content-addressed files; SQL pointers, never a mutable run manifest, publish them."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import tempfile
from botocore.exceptions import ClientError
from .contracts import identifier

SKIP = {'workspaces', '.git', '.cloud.lock', 'stop-request.json', '__pycache__'}
MAX_FILE = 1024 * 1024 * 1024
MAX_TOTAL = 4 * MAX_FILE
CHUNK_SIZE = 4 * 1024 * 1024
CHECKPOINT_CHUNK = 32 * 1024
HEX_BYTES = b'0123456789abcdef'


def safe_path(name):
    path = PurePosixPath(name)
    if (not name or '\\' in name or path.is_absolute() or ':' in name
            or any(part in {'.', '..', ''} for part in name.split('/'))):
        raise ValueError('集群证据文件路径无效')
    return path


class Artifacts:
    def __init__(self, scope, storage=None, *, max_file=MAX_FILE):
        from webui.case_storage import CaseArchiveStorage
        storage = storage or CaseArchiveStorage()
        self.client, self.bucket = storage.client, storage.bucket
        self.max_file = max_file
        self.prefix = storage.run_prefix.rstrip('/') + '/cluster/' + identifier(scope, 64) + '/'

    def _key(self, digest):
        if not isinstance(digest, str) or not re.fullmatch('[a-f0-9]{64}', digest):
            raise ValueError('集群对象摘要无效')
        return self.prefix + digest[:2] + '/' + digest

    def put(self, path, *, reuse=False):
        # Upload a stable private snapshot, never a file being changed by a child process.
        digest = hashlib.sha256()
        size = 0
        with tempfile.TemporaryFile() as snapshot:
            with Path(path).open('rb') as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b''):
                    size += len(chunk)
                    if size > self.max_file:
                        raise ValueError('单个集群文件超过存储上限')
                    digest.update(chunk)
                    snapshot.write(chunk)
            sha = digest.hexdigest()
            snapshot.seek(0)
            # Cleanup can remove an unreferenced object cached by a long-lived process.
            # Recheck the remote object under the writer's maintenance ticket.
            key = self._key(sha)
            if not reuse or not self._present(key, sha, size):
                self.client.put_object(Bucket=self.bucket, Key=key, Body=snapshot,
                                       ContentLength=size, Metadata={'sha256': sha})
        return {'sha256': sha, 'size': size}

    def _present(self, key, digest, size):
        try:
            head = self.client.head_object(Bucket=self.bucket, Key=key)
        except ClientError as error:
            if error.response['Error']['Code'] not in {'404', 'NoSuchKey', 'NotFound', '403', 'AccessDenied'}:
                raise
            return False
        return head.get('ContentLength') == size and head.get('Metadata', {}).get('sha256') == digest

    def _store_chunk(self, content):
        digest = hashlib.sha256(content).hexdigest()
        key, size = self._key(digest), len(content)
        if not self._present(key, digest, size):
            self.client.put_object(Bucket=self.bucket, Key=key, Body=content, ContentLength=size,
                                   Metadata={'sha256': digest})
        return {'sha256': digest, 'size': size}

    def _put_chunked(self, path, chunk_size=CHUNK_SIZE):
        parts, size = [], 0
        with path.open('rb') as source:
            while block := source.read(chunk_size):
                if len(block) == chunk_size:
                    # Keep any digest found by the cleanup scanner within a single object.
                    end = len(block.rstrip(HEX_BYTES))
                    if end < chunk_size // 2:
                        return self.put(path)
                    source.seek(end - len(block), os.SEEK_CUR)
                    block = block[:end]
                size += len(block)
                if size > self.max_file:
                    raise ValueError('单个集群文件超过存储上限')
                parts.append(self._store_chunk(block))
        if not parts:
            return self._store_chunk(b'')
        if len(parts) == 1:
            return parts[0]
        record = {'size': size, 'chunks': parts}
        if chunk_size == CHECKPOINT_CHUNK:
            record['chunk_bytes'] = chunk_size
        return record

    def _size(self, record):
        if not isinstance(record, dict) or type(record.get('size')) is not int or not 0 <= record['size'] <= self.max_file:
            raise ValueError('集群对象大小无效')
        return record['size']

    def _parts(self, record):
        size = self._size(record)
        if 'chunks' not in record:
            return [record]
        parts = record['chunks']
        chunk_size = record.get('chunk_bytes', CHUNK_SIZE)
        if type(chunk_size) is not int or chunk_size not in {CHUNK_SIZE, CHECKPOINT_CHUNK}:
            raise ValueError('集群分块规格无效')
        if not isinstance(parts, list) or not 2 <= len(parts) <= size // (chunk_size // 2) + 1:
            raise ValueError('集群文件分块清单无效')
        sizes = [self._size(part) for part in parts]
        if sum(sizes) != size or any(not 0 < length <= chunk_size for length in sizes):
            raise ValueError('集群文件分块大小不匹配')
        return parts

    def _copy_object(self, record, output):
        key = self._key(record.get('sha256'))
        response = self.client.get_object(Bucket=self.bucket, Key=key)
        body = response['Body']
        digest, size = hashlib.sha256(), 0
        try:
            while chunk := body.read(1024 * 1024):
                size += len(chunk)
                if size > record['size']:
                    raise ValueError('集群对象大小不匹配')
                digest.update(chunk)
                output.write(chunk)
        finally:
            body.close()
        if size != record['size'] or digest.hexdigest() != record['sha256']:
            raise ValueError('集群对象摘要不匹配')

    def get(self, record, destination):
        parts = self._parts(record)
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as output:
                temporary = Path(output.name)
                for part in parts:
                    self._copy_object(part, output)
            temporary.replace(target)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)

    def capture(self, root, *, chunk_large=False):
        return self.put_manifest(self.capture_files(root, chunk_large=chunk_large))

    def capture_files(self, root, *, chunk_large=False, select=None, progress_files=(), reuse=False):
        root = Path(root)
        files, total = {}, 0
        for path in _files(root):
            relative = path.relative_to(root)
            if path.is_symlink():
                raise ValueError('集群证据不能包含符号链接')
            if path.is_file():
                path = select(relative, path) if select else path
                if path is None:
                    continue
                size = path.stat().st_size
                if total + size > MAX_TOTAL or len(files) >= 20000:
                    raise ValueError('集群证据超过大小或文件数上限')
                safe_path(relative.as_posix())
                chunk_size = CHECKPOINT_CHUNK if relative.as_posix() in progress_files else CHUNK_SIZE
                item = self._put_chunked(path, chunk_size) if chunk_large and size > chunk_size else self.put(path, reuse=reuse)
                total += item['size']
                if total > MAX_TOTAL:
                    raise ValueError('集群证据超过大小或文件数上限')
                files[relative.as_posix()] = item
        return files

    def put_manifest(self, files, *, reuse=False):
        with tempfile.TemporaryDirectory() as temporary:
            manifest = Path(temporary) / 'manifest.json'
            manifest.write_text(json.dumps(files, ensure_ascii=False), encoding='utf-8')
            return self.put(manifest, reuse=reuse)

    def manifest(self, record):
        with tempfile.TemporaryDirectory() as temporary:
            manifest = Path(temporary) / 'manifest.json'
            self.get(record, manifest)
            files = json.loads(manifest.read_text(encoding='utf-8'))
        if not isinstance(files, dict) or len(files) > 20000:
            raise ValueError('集群清单无效')
        return files

    def restore(self, record, root, *, only=None):
        root = Path(root).resolve()
        files = self.manifest(record)
        total = 0
        for name, item in files.items():
            relative = safe_path(name)
            total += self._size(item)
            target = root.joinpath(*relative.parts)
            if total > MAX_TOTAL or not target.resolve().is_relative_to(root):
                raise ValueError('集群证据超限或路径越界')
            if only is None or name in only:
                self.get(item, target)


def _skill_content(relative):
    parts = relative.parts
    if parts[:2] == ('skill-assets', 'versions'):
        parts = parts[2:]
    elif parts[:1] == ('skills',):
        parts = parts[1:]
    else:
        return False
    return len(parts) >= 2 and parts[1] == 'content' and re.fullmatch('[a-f0-9]{64}', parts[0]) is not None


def _files(root):
    for directory, folders, files in os.walk(root, followlinks=False):
        folder = Path(directory)
        # Inside a Skill version, these names can be part of its frozen file list.
        if not _skill_content(folder.relative_to(root)):
            folders[:] = [name for name in folders if name not in SKIP]
            files = [name for name in files if name not in SKIP and not name.endswith(('.tmp', '.lock'))]
        if any((folder / name).is_symlink() for name in folders):
            raise ValueError('集群输入不能包含目录符号链接')
        for name in sorted(files):
            yield folder / name
