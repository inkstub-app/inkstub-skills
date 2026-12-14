"""The few primitives the skill needs, in plain Python (no pip installs):
keccak256, secp256k1 signing (RFC 6979, Ethereum recovery id), EIP-55 addresses,
legacy EIP-155 transactions, a small ABI codec, AES-256-GCM, HKDF-SHA256 and X25519."""
import hashlib
import hmac
import os
import re

# ---------------- keccak256 ----------------

_RC = [0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000, 0x000000000000808B,
       0x0000000080000001, 0x8000000080008081, 0x8000000000008009, 0x000000000000008A, 0x0000000000000088,
       0x0000000080008009, 0x000000008000000A, 0x000000008000808B, 0x800000000000008B, 0x8000000000008089,
       0x8000000000008003, 0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
       0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008]
_ROT = [0, 1, 62, 28, 27, 36, 44, 6, 55, 20, 3, 10, 43, 25, 39, 41, 45, 15, 21, 8, 18, 2, 61, 56, 14]
_M = (1 << 64) - 1


def _f(a):
    for rc in _RC:
        c = [a[x] ^ a[x + 5] ^ a[x + 10] ^ a[x + 15] ^ a[x + 20] for x in range(5)]
        d = [c[(x - 1) % 5] ^ (((c[(x + 1) % 5] << 1) | (c[(x + 1) % 5] >> 63)) & _M) for x in range(5)]
        a = [a[i] ^ d[i % 5] for i in range(25)]
        b = [0] * 25
        for x in range(5):
            for y in range(5):
                i = x + 5 * y
                r = _ROT[i]
                v = ((a[i] << r) | (a[i] >> (64 - r))) & _M if r else a[i]
                b[y + 5 * ((2 * x + 3 * y) % 5)] = v
        a = [b[i] ^ ((~b[(i % 5 + 1) % 5 + 5 * (i // 5)]) & b[(i % 5 + 2) % 5 + 5 * (i // 5)]) for i in range(25)]
        a[0] ^= rc
    return a


def keccak256(data):
    rate = 136
    data = bytes(data) + b"\x01" + b"\x00" * ((-len(data) - 1) % rate)
    data = data[:-1] + bytes([data[-1] | 0x80])
    s = [0] * 25
    for off in range(0, len(data), rate):
        blk = data[off:off + rate]
        for i in range(rate // 8):
            s[i] ^= int.from_bytes(blk[8 * i:8 * i + 8], "little")
        s = _f(s)
    return b"".join(s[i].to_bytes(8, "little") for i in range(4))


# ---------------- secp256k1 ----------------

P = 2**256 - 2**32 - 977
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
G = (0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
     0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8)


def _jadd(p, q):
    if p is None:
        return q
    if q is None:
        return p
    x1, y1, z1 = p
    x2, y2, z2 = q
    z1s, z2s = z1 * z1 % P, z2 * z2 % P
    u1, u2 = x1 * z2s % P, x2 * z1s % P
    s1, s2 = y1 * z2s * z2 % P, y2 * z1s * z1 % P
    if u1 == u2:
        return _jdbl(p) if s1 == s2 else None
    h, r = (u2 - u1) % P, (s2 - s1) % P
    h2 = h * h % P
    h3 = h2 * h % P
    x3 = (r * r - h3 - 2 * u1 * h2) % P
    return x3, (r * (u1 * h2 - x3) - s1 * h3) % P, h * z1 * z2 % P


def _jdbl(p):
    if p is None:
        return None
    x, y, z = p
    if y == 0:
        return None
    ys = y * y % P
    s = 4 * x * ys % P
    m = 3 * x * x % P
    x3 = (m * m - 2 * s) % P
    return x3, (m * (s - x3) - 8 * ys * ys) % P, 2 * y * z % P


def _mul(k, pt=G):
    r, a = None, (pt[0], pt[1], 1)
    while k:
        if k & 1:
            r = _jadd(r, a)
        a = _jdbl(a)
        k >>= 1
    x, y, z = r
    zi = pow(z, P - 2, P)
    return x * zi * zi % P, y * zi * zi * zi % P


def _priv(key):
    if isinstance(key, str):
        key = bytes.fromhex(key[2:] if key.startswith("0x") else key)
    return int.from_bytes(key, "big")


def checksum(addr):
    a = addr.lower().replace("0x", "")
    h = keccak256(a.encode()).hex()
    return "0x" + "".join(c.upper() if int(h[i], 16) >= 8 else c for i, c in enumerate(a))


def address(key):
    x, y = _mul(_priv(key))
    return checksum("0x" + keccak256(x.to_bytes(32, "big") + y.to_bytes(32, "big"))[12:].hex())


def new_key():
    while True:
        k = os.urandom(32)
        if 0 < int.from_bytes(k, "big") < N:
            return "0x" + k.hex()


def sign_hash(h, key):
    """(r, s, recid) over a 32-byte hash, deterministic (RFC 6979) with low s."""
    d = _priv(key)
    x = d.to_bytes(32, "big")
    v, k = b"\x01" * 32, b"\x00" * 32
    k = hmac.new(k, v + b"\x00" + x + h, hashlib.sha256).digest()
    v = hmac.new(k, v, hashlib.sha256).digest()
    k = hmac.new(k, v + b"\x01" + x + h, hashlib.sha256).digest()
    v = hmac.new(k, v, hashlib.sha256).digest()
    while True:
        v = hmac.new(k, v, hashlib.sha256).digest()
        kk = int.from_bytes(v, "big")
        if 0 < kk < N:
            rx, ry = _mul(kk)
            r = rx % N
            s = pow(kk, N - 2, N) * (int.from_bytes(h, "big") + r * d) % N
            if r and s:
                rec = (ry & 1) | (2 if rx >= N else 0)
                if s > N // 2:
                    s, rec = N - s, rec ^ 1
                return r, s, rec
        k = hmac.new(k, v + b"\x00", hashlib.sha256).digest()
        v = hmac.new(k, v, hashlib.sha256).digest()


def personal_sign(msg, key):
    """EIP-191 signature (r||s||v, v = 27/28) as 0x hex."""
    r, s, rec = sign_hash(keccak256(b"\x19Ethereum Signed Message:\n" + str(len(msg)).encode() + msg), key)
    return "0x" + (r.to_bytes(32, "big") + s.to_bytes(32, "big") + bytes([27 + rec])).hex()


def _rlp(x):
    if isinstance(x, list):
        b = b"".join(_rlp(i) for i in x)
        return _len(len(b), 0xC0) + b
    if isinstance(x, int):
        x = x.to_bytes((x.bit_length() + 7) // 8, "big")
    if len(x) == 1 and x[0] < 0x80:
        return x
    return _len(len(x), 0x80) + x


def _len(n, off):
    if n < 56:
        return bytes([off + n])
    b = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([off + 55 + len(b)]) + b


def sign_tx(tx, key):
    """Raw legacy EIP-155 transaction (value 0) as bytes."""
    to = bytes.fromhex(tx["to"][2:])
    body = [tx["nonce"], tx["gasPrice"], tx["gas"], to, 0, tx["data"]]
    r, s, rec = sign_hash(keccak256(_rlp(body + [tx["chainId"], 0, 0])), key)
    return _rlp(body + [rec + tx["chainId"] * 2 + 35, r, s])


# ---------------- ABI (the subset the contract uses) ----------------

def _split(t):
    """'(a,(b,c)[],d)' -> ['a', '(b,c)[]', 'd']"""
    out, depth, cur = [], 0, ""
    for ch in t[1:-1]:
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
            continue
        depth += ch == "("
        depth -= ch == ")"
        cur += ch
    return out + [cur] if cur else out


def _dynamic(t):
    if t.endswith("[]") or t in ("bytes", "string"):
        return True
    return t.startswith("(") and any(_dynamic(x) for x in _split(t))


def _enc(t, v):
    if t.endswith("[]"):
        return len(v).to_bytes(32, "big") + _enc_tuple([t[:-2]] * len(v), v)
    if t.startswith("("):
        return _enc_tuple(_split(t), v)
    if t in ("bytes", "string"):
        v = v.encode() if isinstance(v, str) else bytes(v)
        return len(v).to_bytes(32, "big") + v + b"\x00" * (-len(v) % 32)
    if t == "address":
        return bytes.fromhex(v[2:].rjust(64, "0"))
    if t == "bool":
        return int(bool(v)).to_bytes(32, "big")
    if t.startswith("bytes"):
        return bytes(v).ljust(32, b"\x00")
    return (v % 2**256).to_bytes(32, "big")


def _enc_tuple(types, vals):
    head, tail, off = [], [], 32 * len(types)
    for t, v in zip(types, vals):
        e = _enc(t, v)
        if _dynamic(t):
            head.append(off.to_bytes(32, "big"))
            tail.append(e)
            off += len(e)
        else:
            head.append(e)
    return b"".join(head + tail)


def _word(b, at):
    return int.from_bytes(b[at:at + 32], "big")


def _dec(t, b, at):
    """Decode type t whose head word starts at b[at:] (for a dynamic type, at is where its data starts)."""
    if t.endswith("[]"):
        n = _word(b, at)
        return tuple(_dec_tuple([t[:-2]] * n, b, at + 32))
    if t.startswith("("):
        return _dec_tuple(_split(t), b, at)
    if t in ("bytes", "string"):
        n = _word(b, at)
        v = b[at + 32:at + 32 + n]
        return v.decode() if t == "string" else v
    w = _word(b, at)
    if t == "address":
        return "0x" + b[at + 12:at + 32].hex()
    if t == "bool":
        return bool(w)
    if t.startswith("bytes"):
        return b[at:at + int(t[5:])]
    if t.startswith("int"):
        bits = int(t[3:] or 256)
        w &= (1 << bits) - 1
        return w - (1 << bits) if w >> (bits - 1) else w
    return w


def _dec_tuple(types, b, at):
    out = []
    for i, t in enumerate(types):
        h = at + 32 * i
        out.append(_dec(t, b, at + _word(b, h)) if _dynamic(t) else _dec(t, b, h))
    return tuple(out)


def abi_encode(types, vals):
    return _enc_tuple(types, vals)


def abi_decode(types, data):
    return _dec_tuple(types, bytes(data), 0)


# ---------------- AES-256-GCM ----------------

def _xt(a):
    return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else a << 1


def _sbox():
    s, p, q = [0] * 256, 1, 1
    while True:
        p = p ^ _xt(p)
        q = (q ^ (q << 1)) & 0xFF
        q = (q ^ (q << 2)) & 0xFF
        q = (q ^ (q << 4)) & 0xFF
        if q & 0x80:
            q ^= 0x09
        s[p] = q ^ (q << 1 | q >> 7) & 0xFF ^ (q << 2 | q >> 6) & 0xFF ^ (q << 3 | q >> 5) & 0xFF ^ (q << 4 | q >> 4) & 0xFF ^ 0x63
        if p == 1:
            break
    s[0] = 0x63
    return s


_S = _sbox()
_T0 = [(_xt(x) << 24) | (x << 16) | (x << 8) | (_xt(x) ^ x) for x in _S]
_T1 = [((t >> 8) | (t << 24)) & 0xFFFFFFFF for t in _T0]
_T2 = [((t >> 16) | (t << 16)) & 0xFFFFFFFF for t in _T0]
_T3 = [((t >> 24) | (t << 8)) & 0xFFFFFFFF for t in _T0]


def _expand(key):
    w = [int.from_bytes(key[4 * i:4 * i + 4], "big") for i in range(8)]
    rcon = 1
    for i in range(8, 60):
        t = w[i - 1]
        if i % 8 == 0:
            t = ((t << 8) | (t >> 24)) & 0xFFFFFFFF
            t = (_S[t >> 24] << 24) | (_S[(t >> 16) & 255] << 16) | (_S[(t >> 8) & 255] << 8) | _S[t & 255]
            t ^= rcon << 24
            rcon = _xt(rcon)
        elif i % 8 == 4:
            t = (_S[t >> 24] << 24) | (_S[(t >> 16) & 255] << 16) | (_S[(t >> 8) & 255] << 8) | _S[t & 255]
        w.append(w[i - 8] ^ t)
    return w


def _aes(w, blk):
    """Encrypt one block given as a 128-bit int; returns a 128-bit int."""
    s0, s1, s2, s3 = (blk >> 96) ^ w[0], (blk >> 64) & 0xFFFFFFFF ^ w[1], (blk >> 32) & 0xFFFFFFFF ^ w[2], blk & 0xFFFFFFFF ^ w[3]
    T0, T1, T2, T3 = _T0, _T1, _T2, _T3
    for r in range(1, 14):
        k = 4 * r
        s0, s1, s2, s3 = (T0[s0 >> 24] ^ T1[(s1 >> 16) & 255] ^ T2[(s2 >> 8) & 255] ^ T3[s3 & 255] ^ w[k],
                          T0[s1 >> 24] ^ T1[(s2 >> 16) & 255] ^ T2[(s3 >> 8) & 255] ^ T3[s0 & 255] ^ w[k + 1],
                          T0[s2 >> 24] ^ T1[(s3 >> 16) & 255] ^ T2[(s0 >> 8) & 255] ^ T3[s1 & 255] ^ w[k + 2],
                          T0[s3 >> 24] ^ T1[(s0 >> 16) & 255] ^ T2[(s1 >> 8) & 255] ^ T3[s2 & 255] ^ w[k + 3])
    S = _S
    out = 0
    for i, (a, b, c, d) in enumerate(((s0, s1, s2, s3), (s1, s2, s3, s0), (s2, s3, s0, s1), (s3, s0, s1, s2))):
        word = (S[a >> 24] << 24) | (S[(b >> 16) & 255] << 16) | (S[(c >> 8) & 255] << 8) | S[d & 255]
        out = (out << 32) | (word ^ w[56 + i])
    return out


_R = 0xE1 << 120


def _gtable(h):
    """M[i] = h * (i as a 4-bit field element in the top nibble), for Shoup's 4-bit GHASH."""
    def mul(x, y):
        z = 0
        for i in range(127, -1, -1):
            if (y >> i) & 1:
                z ^= x
            x = (x >> 1) ^ _R if x & 1 else x >> 1
        return z
    return [mul(h, i << 124) for i in range(16)]


def _gmul(x, M):
    z = 0
    for i in range(32):
        n = (x >> (4 * i)) & 15
        rem = z & 15
        z = (z >> 4) ^ _RED2[rem]
        z ^= M[n]
    return z


def _red2():
    # z * x^4 = (z >> 4) ^ _RED2[z & 15]: what the four low bits fold back to
    t = []
    for rem in range(16):
        z = rem
        for _ in range(4):
            z = (z >> 1) ^ _R if z & 1 else z >> 1
        t.append(z)
    return t


_RED2 = _red2()


class AESGCM:
    """Drop-in for cryptography's AESGCM(key).encrypt/decrypt(nonce, data, aad) with 12-byte nonces."""

    def __init__(self, key):
        if len(key) != 32:
            raise ValueError("AES-256 key must be 32 bytes")
        self.w = _expand(bytes(key))
        self.M = _gtable(_aes(self.w, 0))

    def _ctr(self, j0, data):
        out = bytearray()
        w = self.w
        for i in range(0, len(data), 16):
            j0 = (j0 & ~0xFFFFFFFF) | ((j0 + 1) & 0xFFFFFFFF)
            ks = _aes(w, j0).to_bytes(16, "big")
            blk = data[i:i + 16]
            out += bytes(a ^ b for a, b in zip(blk, ks))
        return bytes(out)

    def _tag(self, j0, aad, ct):
        M, y = self.M, 0
        for d in (aad, ct):
            for i in range(0, len(d), 16):
                y = _gmul(y ^ int.from_bytes(d[i:i + 16].ljust(16, b"\x00"), "big"), M)
        y = _gmul(y ^ ((len(aad) * 8) << 64 | len(ct) * 8), M)
        return (y ^ _aes(self.w, j0)).to_bytes(16, "big")

    def encrypt(self, nonce, data, aad):
        aad = aad or b""
        j0 = int.from_bytes(bytes(nonce) + b"\x00\x00\x00\x01", "big")
        ct = self._ctr(j0, bytes(data))
        return ct + self._tag(j0, aad, ct)

    def decrypt(self, nonce, data, aad):
        aad = aad or b""
        data = bytes(data)
        j0 = int.from_bytes(bytes(nonce) + b"\x00\x00\x00\x01", "big")
        ct, tag = data[:-16], data[-16:]
        if not hmac.compare_digest(self._tag(j0, aad, ct), tag):
            raise ValueError("InvalidTag")
        return self._ctr(j0, ct)


# ---------------- HKDF-SHA256 ----------------

def hkdf(ikm, length=32, salt=b"", info=b""):
    prk = hmac.new(salt or b"\x00" * 32, ikm, hashlib.sha256).digest()
    out, t, i = b"", b"", 1
    while len(out) < length:
        t = hmac.new(prk, t + info + bytes([i]), hashlib.sha256).digest()
        out += t
        i += 1
    return out[:length]


# ---------------- X25519 ----------------

_P25 = 2**255 - 19


def x25519(k, u):
    k = bytearray(k)
    k[0] &= 248
    k[31] &= 127
    k[31] |= 64
    k = int.from_bytes(k, "little")
    x1 = int.from_bytes(u, "little") & ((1 << 255) - 1)
    x2, z2, x3, z3, swap = 1, 0, x1, 1, 0
    for t in range(254, -1, -1):
        kt = (k >> t) & 1
        swap ^= kt
        if swap:
            x2, x3, z2, z3 = x3, x2, z3, z2
        swap = kt
        a, b = (x2 + z2) % _P25, (x2 - z2) % _P25
        aa, bb = a * a % _P25, b * b % _P25
        e = (aa - bb) % _P25
        c, d = (x3 + z3) % _P25, (x3 - z3) % _P25
        da, cb = d * a % _P25, c * b % _P25
        x3, z3 = (da + cb) ** 2 % _P25, x1 * (da - cb) ** 2 % _P25
        x2, z2 = aa * bb % _P25, e * (aa + 121665 * e) % _P25
    if swap:
        x2, z2 = x3, z3
    return (x2 * pow(z2, _P25 - 2, _P25) % _P25).to_bytes(32, "little")


def x25519_public(k):
    return x25519(k, (9).to_bytes(32, "little"))
