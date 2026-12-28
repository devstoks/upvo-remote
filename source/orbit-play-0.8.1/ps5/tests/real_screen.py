"""The helper with the real Remote Play receiver (../../chiaki) instead of the mock, watched for memory
errors, against a console that refuses it: it has to say so and stay alive. Run: make test-screen."""
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time

PORT = 34181


def ask(method, path, token='', extra='', keep=False):
    s = socket.create_connection(('127.0.0.1', PORT), 60)
    auth = f'Authorization: Bearer {token}\r\n' if token else ''
    s.sendall(f'{method} {path} HTTP/1.1\r\nHost: x\r\nX-Orbit-Play-Client: 1\r\n{extra}{auth}\r\n'.encode())
    data = b''
    while got := s.recv(4096):
        data += got
    return data.split(b'\r\n\r\n', 1)[1] if keep else json.loads(data.split(b'\r\n\r\n', 1)[1])


with tempfile.TemporaryDirectory() as root:
    helper = subprocess.Popen([sys.argv[1]], stdout=subprocess.PIPE, text=True, env={**os.environ, 'SF_TEST_ROOT': root, 'SF_TEST_ACCOUNT_SETUP': '1'})
    code = re.search(r'\b(\d{6})\b', ''.join(helper.stdout.readline() for _ in range(4)))[1]
    owner = ask('POST', '/v1/unlock', extra=f'X-Orbit-Play-Code: {code}\r\n')['token']
    ticket = ask('POST', '/v1/room/ask', extra='X-Upvo-Name: Batata\r\n')['ticket']
    number = ask('GET', '/v1/room', owner)['people'][0]['id']
    ask('POST', f'/v1/room/{number}/allow', owner)
    for _ in range(2):
        said = ask('POST', '/v1/room/watch', ticket, keep=True)
        assert said.endswith(b'S\0\0\0\2\3\4'), said          # it could not pair
        time.sleep(.5)
    assert ask('GET', '/v1/room', owner)['people'][0]['state'] == 'in'
    assert not (Path(root) / 'screen-starting').exists()
    helper.terminate()
    assert helper.wait(30) == 0
print('OK')
