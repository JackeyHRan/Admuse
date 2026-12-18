"""LM HTTP 子进程：仅 requests 与父进程私有 IPC，不加载 Studio 配置或执行工具。"""
from __future__ import annotations

import pickle
import socket
import struct
import sys

import requests


def main() -> None:
    def recv_exact(size):
        parts = bytearray()
        while len(parts) < size:
            block = channel.recv(size - len(parts))
            if not block:
                raise EOFError
            parts.extend(block)
        return parts

    def receive():
        size = struct.unpack('!Q', recv_exact(8))[0]
        return pickle.loads(recv_exact(size))

    def send(value):
        data = pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL)
        channel.sendall(struct.pack('!Q', len(data)) + data)

    # 只接收父进程传入的私有 socket；不从 HTTP 响应中反序列化 pickle。
    with socket.socket(fileno=int(sys.argv[1])) as channel:
        response = None
        try:
            url, args, kwargs = receive()
            response = requests.post(url, *args, **kwargs)
            send(('headers', (response.status_code, response.reason, dict(response.headers),
                              response.encoding, response.url)))
            while True:
                command, options = receive()
                if command == 'content':
                    send(('content', response.content))
                elif command == 'lines':
                    for line in response.iter_lines(**options):
                        send(('line', line))
                    send(('end', None))
                else:
                    raise ValueError('无效的模型读取命令')
        except (EOFError, BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:  # noqa: BLE001 —— 不跨 IPC pickle 上游异常对象
            try:
                send(('error', (type(exc).__name__, str(exc))))
            except (BrokenPipeError, ConnectionResetError):
                pass
        finally:
            if response is not None:
                response.close()


if __name__ == '__main__':
    main()
