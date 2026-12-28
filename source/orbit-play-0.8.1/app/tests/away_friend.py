"""The computer app reaching a friend's PS5 with a code, through a real Orbit Link server and node.
Run by tests/away_friend.sh, on a network of its own."""
import sys
import tempfile
import time
from unittest import mock

from orbit_play import friends, link
from orbit_play.helper import Helper
from orbit_play.service import Service
from orbit_play.storage import Store

ps5, code, link.PUBLIC_SERVER = sys.argv[1:4]
owner = Helper(ps5)
owner.unlock(code)
owner.link('POST', 'setup', server=link.PUBLIC_SERVER, network='Home')
service = Service(Store(tempfile.mkdtemp()))
service.probe = mock.Mock(read=lambda: {'connected': True, 'buttons': ['south'], 'triggers': [0, 0], 'sticks': [[0, 0], [0, 0]]})
visit = service.visit


def until(what, check, seconds=60):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, (what, visit.snapshot())
        time.sleep(.1)
    print('ok ', what, flush=True)


def allow():
    until('request arrives', lambda: any(p['state'] == 'waiting' for p in owner.request('GET', '/v1/room')['people']))
    person = next(p for p in owner.request('GET', '/v1/room')['people'] if p['state'] == 'waiting')
    owner.request('POST', f"/v1/room/{person['id']}/allow")
    return person['id']


invite = owner.link('POST', 'invite')['code']
service.start('friend_join', {'name': 'Batata', 'target': 'ZZZZ-ZZZZ'})
until('a wrong code is said', lambda: visit.state['stage'] == 'out' and 'didn’t work' in visit.state['message'])
service.start('friend_join', {'name': 'Batata', 'target': invite.lower()})
allow()
until('own controller from far away', lambda: visit.snapshot()['pad'] == 'live')
service.start('friend_leave', {})
until('left', lambda: visit.state['stage'] == 'out')
assert visit.snapshot()['again'] and not visit.snapshot()['message'], visit.snapshot()
service.start('friend_join', {'name': 'Batata', 'target': '', 'again': True})
number = allow()
until('back without another code', lambda: visit.snapshot()['pad'] == 'live')
owner.request('POST', f'/v1/room/{number}/remove')
until('removed', lambda: visit.state['stage'] == 'out' and 'taken out' in visit.state['message'])
service.close()
print('ALL OK')
