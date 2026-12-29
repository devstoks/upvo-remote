"""The picture and sound of a shared screen, in datagrams (ps5/payload/relay.c).

Over one connection (TCP), a lost piece holds back every picture after it. Here each picture comes
in pieces with some to spare: what is missing is worked out from those, or asked for again, and if
it doesn't come in time the PS5 sends a whole picture and the rest goes on from there.
"""
import socket
import struct
import time

HEAD = struct.Struct('>cBBBIBBIIH2x')       # kind, block, piece, k, number, blocks, whole, size, count, sent
LATE = .2           # how long one picture may hold back the next ones
AGAIN = .045        # between two requests for the same pieces
SILENT = 2.0
ALL = 255


def _tables():
    times = []
    for a in range(256):
        row = bytearray(256)
        for b in range(256):
            x, y, r = a, b, 0
            while y:
                if y & 1:
                    r ^= x
                x <<= 1
                if x & 256:
                    x ^= 0x11d
                y >>= 1
            row[b] = r
        times.append(bytes(row))
    return times


TIMES = None
INVERSE = None


def _ready():
    global TIMES, INVERSE
    if TIMES is None:
        times = _tables()
        INVERSE = [0] + [row.index(1) for row in times[1:]]
        TIMES = times


def restore(pieces, k):
    """The k pieces of a block, from any k of its pieces and spare ones: {position: content}."""
    _ready()
    missing = [j for j in range(k) if j not in pieces]
    if missing:
        size = len(next(iter(pieces.values())))
        spare = [i for i in sorted(pieces) if i >= k][:len(missing)]
        rows, sums = [], []
        for i in spare:
            left = int.from_bytes(pieces[i], 'big')
            for j in range(k):
                if j in pieces:
                    left ^= int.from_bytes(pieces[j].translate(TIMES[INVERSE[(255 - (i - k)) ^ j]]), 'big')
            rows.append([INVERSE[(255 - (i - k)) ^ j] for j in missing])
            sums.append(left.to_bytes(size, 'big'))
        # A small system of equations over GF(256): every such matrix has a solution.
        for at in range(len(missing)):
            pivot = next(r for r in range(at, len(missing)) if rows[r][at])
            rows[at], rows[pivot], sums[at], sums[pivot] = rows[pivot], rows[at], sums[pivot], sums[at]
            by = TIMES[INVERSE[rows[at][at]]]
            rows[at], sums[at] = [by[x] for x in rows[at]], sums[at].translate(by)
            for r in range(len(missing)):
                if r != at and rows[r][at]:
                    by = TIMES[rows[r][at]]
                    rows[r] = [x ^ by[y] for x, y in zip(rows[r], rows[at])]
                    sums[r] = (int.from_bytes(sums[r], 'big') ^ int.from_bytes(sums[at].translate(by), 'big')).to_bytes(size, 'big')
        for j, content in zip(missing, sums):
            pieces[j] = content
    return b''.join(pieces[j] for j in range(k))


class _Picture:
    def __init__(self, k, blocks, whole, size, now):
        self.seen = now
        self.k, self.blocks, self.whole, self.size = k, blocks, whole, size
        self.pieces = [{} for _ in range(blocks)]
        self.done = None


class Assembler:
    """Datagrams in, pictures and sound out, in order. Holds no socket and no clock of its own."""

    def __init__(self):
        self.pictures = {}
        self.next = None            # the picture that comes now; None while only a whole one will do
        self.newest = 0
        self.known, self.asked = {}, {}         # when each missing picture was first missed, and last asked for
        self.sound = 0
        self.first = self.last = None
        self.counted = self.came = 0
        self.top = None
        self.base = None
        self.behind = []

    def add(self, data, now):
        """What a datagram completes: [(kind, content)], as over the connection."""
        if len(data) <= HEAD.size:
            return []
        kind, block, piece, k, number, blocks, whole, size, count, sent = HEAD.unpack_from(data)
        if kind not in (b'V', b'A'):
            return []
        self.last = now
        self.first = self.first or now
        self._measure(count, sent, now)
        content = data[HEAD.size:]
        if kind == b'A':
            return self._sound(number, content)
        if not k or not blocks or block >= blocks or size > blocks * k * len(content) or (self.next is not None and number < self.next):
            return []
        self.newest = max(self.newest, number)
        picture = self.pictures.get(number)
        if picture is None:
            if self.next is None and not whole:
                return []
            picture = self.pictures[number] = _Picture(k, blocks, whole, size, now)
        if picture.done is not None or (picture.k, picture.blocks, picture.size) != (k, blocks, size):
            return []
        have = picture.pieces[block]
        if len(have) < k:
            have[piece] = content
        if all(len(part) >= k for part in picture.pieces):
            picture.done = b''.join(restore(part, k) for part in picture.pieces)[:size]
            picture.pieces = None
            return self._out()
        return []

    def _out(self):
        out = []
        while True:
            now = self.pictures.get(self.next)
            if now is None or now.done is None:
                # A later whole picture that is ready needs nothing from the ones before it.
                ready = [n for n, p in self.pictures.items() if p.whole and p.done is not None and (self.next is None or n > self.next)]
                if not ready:
                    return out
                self.next = max(ready)
                now = self.pictures[self.next]
            out.append((b'V', bytes([now.whole]) + now.done))
            self.next += 1
            for table in (self.pictures, self.known, self.asked):
                for old in [n for n in table if n < self.next]:
                    del table[old]

    def _sound(self, number, content):
        out, at, found = [], 0, []
        while at + 2 <= len(content) and len(found) < 2:
            size = content[at] << 8 | content[at + 1]
            found.append(content[at + 2:at + 2 + size])
            at += 2 + size
        for back in (1, 0):
            if back < len(found) and found[back] and number - back > self.sound:
                if self.sound or not back:
                    out.append((b'A', found[back]))
                self.sound = number - back
        return out

    def _measure(self, count, sent, now):
        if self.top is None:
            self.top = count - 1
        if count > self.top:
            self.counted += min(count - self.top, 1000)
            self.top = count
        self.came += 1
        # How much later than the quickest one it came. The two clocks only have to run alike.
        took = (int(now * 1000) - sent) & 0xffff
        if self.base is None:
            self.base = took
            self.window = [now, took]
        # The quickest of the last half minute or so, in case the route or the clocks change.
        if now - self.window[0] > 30:
            self.base, self.window = self.window[1], [now, took]
        if self._apart(took, self.window[1]) < 0:
            self.window[1] = took
        off = self._apart(took, self.base)
        if off < 0:
            self.base, off = took, 0
        self.behind.append(off)

    @staticmethod
    def _apart(one, other):
        return (one - other + 0x8000 & 0xffff) - 0x8000

    def missing(self, now):
        """[(number, block, piece)] to ask for again; gives up on what is too late."""
        begins = self._begins(now)
        if self.next is None and begins is None:
            return []
        wanted = []
        for number in range(self.next, min(self.newest, self.next + 12)) if begins is None else (begins,) if begins < self.newest else ():
            picture = self.pictures.get(number)
            if picture is not None and picture.done is not None:
                continue
            since = self.known.setdefault(number, now)
            if now - since > LATE:
                self.next = None        # from the next whole picture on
                self.pictures = {n: p for n, p in self.pictures.items() if p.whole and n > number}
                self.known, self.asked = {}, {}
                return []
            if now - self.asked.get(number, 0) < AGAIN:
                continue
            self.asked[number] = now
            if picture is None:
                wanted.append((number, 0, ALL))
                continue
            for block, have in enumerate(picture.pieces):
                lack = picture.k - len(have)
                wanted += [(number, block, j) for j in range(picture.k) if j not in have][:max(0, lack)]
        return wanted[:40]

    def _begins(self, now):
        """The whole picture that is coming in to begin with, or None."""
        if self.next is not None:
            return None
        return max((n for n, p in self.pictures.items() if p.whole and p.done is None and now - p.seen < 1 and now - self.known.get(n, now) <= LATE), default=None)

    def waits(self, now):
        """Pieces are missing that can be asked for now."""
        number = self.next if self.next is not None else self._begins(now)
        return number is not None and self.newest > number and now - self.asked.get(number, 0) >= AGAIN

    def report(self, secret, now, started, hurried=False):
        """What the PS5's helper is told: how it arrives, and what is missing."""
        wanted = self.missing(now)
        if hurried:
            return b'U' + secret + struct.pack('>BHHB', 0, 65535, 0, len(wanted)) + b''.join(struct.pack('>IBB', *w) for w in wanted)
        lost = max(0, self.counted - self.came) * 1000 // self.counted if self.counted else 0
        late = min(self.behind) if self.behind else 0
        self.counted = self.came = 0
        self.behind = []
        flags = (1 if self.next is None and self.first and self._begins(now) is None else 0) | (4 if now - (self.last or started) > SILENT else 0)
        return b'U' + secret + struct.pack('>BHHB', flags, min(lost, 1000), min(late, 60000), len(wanted)) + b''.join(struct.pack('>IBB', *w) for w in wanted)


def receive(address, port, secret, give, stopping):
    """Asks for datagrams and gives what they complete to give(kind, content), until stopping()."""
    link = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        link.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
        link.connect((address, port))
        link.settimeout(.015)
        parts, started, said = Assembler(), time.monotonic(), 0
        while not stopping():
            try:
                data = link.recv(2048)
            except TimeoutError:
                data = b''
            except OSError:         # nobody listens there: the connection carries the picture
                data = b''
                time.sleep(.1)
            now = time.monotonic()
            for piece in parts.add(data, now) if data else ():
                give(*piece)
            regular = now - said >= .1
            if regular or parts.waits(now):
                if regular:
                    said = now
                try:
                    link.send(parts.report(secret, now, started, not regular))
                except OSError:
                    pass
    finally:
        link.close()
