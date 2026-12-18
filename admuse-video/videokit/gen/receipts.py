"""Local submission receipts; the forwarding gateway never owns task state."""
from __future__ import annotations

import base64
import dataclasses
import fcntl
import functools
import hashlib
import inspect
import json
import os
import tempfile
import time
from pathlib import Path


def _encode(value):
    if dataclasses.is_dataclass(value):
        return {'job': dataclasses.asdict(value)}
    if isinstance(value, bytes):
        return {'bytes': base64.b64encode(value).decode()}
    return value


def _append_call(directory, state, identity, model=''):
    """追一行调用记录：统计按张计费量只需读一个文件，不必扫上千条回执（一条回执一次开放，Ceph 上几十毫秒）。"""
    try:
        with (directory / 'calls.jsonl').open('a', encoding='utf-8') as stream:
            stream.write(json.dumps({'at': time.time(), 'state': state, 'identity': identity,
                                     'model': model},
                                    ensure_ascii=False) + '\n')
    except OSError:
        pass


def perform(identity, parameters, submit, *, root=None, recover=None, recover_only=False):
    from .backends import BackendBusy, BackendError, Job, SubmissionUnknown
    directory = Path(os.environ.get('VK_CACHE_ROOT') or Path(root or Path.cwd()) / '.vk/cache') / 'requests'
    fingerprint = hashlib.sha256((identity + json.dumps(parameters, sort_keys=True, default=str)).encode()).hexdigest()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (fingerprint + '.json')
    fd = os.open(directory / (fingerprint + '.lock'), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    model = str((parameters.get('arguments') or {}).get('model') or '') if isinstance(parameters, dict) else ''
    def save(value):
        stream_fd, temporary = tempfile.mkstemp(prefix='.receipt-', dir=directory)
        try:
            with os.fdopen(stream_fd, 'w') as stream:
                json.dump(value, stream, ensure_ascii=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise BackendBusy('同一个任务正在提交，请等待原提交完成') from None
        if path.exists():
            if path.is_symlink():
                raise BackendError('Invalid local receipt')
            previous = json.loads(path.read_text())
            if previous.get('state') == 'done':
                value = previous['value']
                if isinstance(value, dict) and set(value) == {'job'}:
                    return Job(**value['job'])
                if isinstance(value, dict) and set(value) == {'bytes'}:
                    return base64.b64decode(value['bytes'])
                return value
            # 上游明确拒绝（4xx）＝没有生成也没有计费，同一身份重提是安全的，继续往下走
            if previous.get('state') != 'rejected':
                if recover is not None:
                    recovered = recover()
                    if recovered is not None:
                        save({'state': 'done', 'identity': identity, 'value': _encode(recovered),
                              'finished': time.time()})
                        return recovered
                # 提交全程持锁；取得锁后的遗留记录不能证明远端没有接受请求。
                raise SubmissionUnknown(
                    '上一次提交已中断，但远端是否生成成功尚不确定；已停止自动重下，'
                    '请先核实供应商结果，确认需要重新生成后再显式提交（可能重复计费）')
        if recover_only:
            raise BackendError('原生成授权已过期，且没有可恢复的成功结果；已停止提交，'
                               '请报告问题并结束本轮，不再申请扣费确认。', status=403)
        save({'state': 'submitting', 'identity': identity,
              'pid': os.getpid(), 'started': time.time()})
        _append_call(directory, 'submitting', identity, model)
        try:
            result = submit()
        except BackendBusy:
            path.unlink(missing_ok=True)
            _append_call(directory, 'busy', identity, model)
            raise
        except BackendError as error:
            status = getattr(error, 'status', None)
            # 只把确定没生成的 4xx 记成 rejected；其余保留 submitting（远端可能已生成，只是我们不知道）
            if isinstance(status, int) and 400 <= status < 500:
                save({'state': 'rejected', 'identity': identity, 'status': status,
                      'error': str(error)[:300], 'finished': time.time()})
                _append_call(directory, 'rejected', identity, model)
            raise
        save({'state': 'done', 'identity': identity, 'value': _encode(result),
              'finished': time.time()})
        _append_call(directory, 'done', identity, model)
        return result
    finally:
        os.close(fd)


def persistent_submission(method):
    signature = inspect.signature(method)
    @functools.wraps(method)
    def wrapped(self, *args, **kwargs):
        bound = signature.bind(self, *args, **kwargs)
        bound.apply_defaults()
        values = dict(bound.arguments)
        values.pop('self')
        identity = values.pop('request_id', None)
        if not identity:
            return method(self, *args, **kwargs)
        media = list(values.get('images') or [])
        media += [item.get('uri', '') for item in values.get('conditions', []) if isinstance(item, dict)]
        hashes = {}
        for name in media:
            if not name or str(name).startswith(('data:', 'http:', 'https:', 'asset:')):
                continue
            path = Path(name)
            if path.is_file():
                digest = hashlib.sha256()
                with path.open('rb') as stream:
                    while chunk := stream.read(1024 * 1024):
                        digest.update(chunk)
                hashes[str(name)] = digest.hexdigest()
        config = {name: getattr(self, name) for name in ('steps', 'short_edge', 'resolution') if hasattr(self, name)}
        if hasattr(self, 'receipt_context'):
            config['provider'] = self.receipt_context()
        return perform(self.name + ':' + identity, {'arguments': values, 'config': config, 'media_hashes': hashes},
                       lambda: method(self, *args, **kwargs), root=getattr(self, 'repo_root', None))
    return wrapped
