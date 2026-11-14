"""
The length of an audio file in seconds, from its own headers (no NVDA imports).

Used for the time gone and left at the playhead: Melodyne shows only bars
and beats. Windows' Shell property for the length could not be read from
inside NVDA (2026-10-22), so the common formats are read directly: WAV,
AIFF, FLAC and MP3 (a Xing / Info / VBRI header if there is one, else the
constant bit rate of the first frame).
"""

import os
import struct


def duration(path):
    """Seconds, or None if the file cannot be read or its format is not known."""
    try:
        with open(path, "rb") as f:
            head = f.read(12)
            f.seek(0)
            if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
                return _wav(f)
            if head[:4] == b"FORM" and head[8:12] in (b"AIFF", b"AIFC"):
                return _aiff(f)
            if head[:4] == b"fLaC":
                return _flac(f)
            return _mp3(f, os.path.getsize(path))
    except (OSError, struct.error, ValueError, ZeroDivisionError):
        return None


def _wav(f):
    f.seek(12)
    rate = block = None
    while True:
        chunk = f.read(8)
        if len(chunk) < 8:
            return None
        kind, size = chunk[:4], struct.unpack("<I", chunk[4:])[0]
        if kind == b"fmt ":
            fmt = f.read(size)
            rate = struct.unpack("<I", fmt[4:8])[0]
            block = struct.unpack("<H", fmt[12:14])[0]
            if size % 2:
                f.read(1)
        elif kind == b"data":
            return size / float(block * rate) if rate and block else None
        else:
            f.seek(size + (size % 2), 1)


def _aiff(f):
    f.seek(12)
    while True:
        chunk = f.read(8)
        if len(chunk) < 8:
            return None
        kind, size = chunk[:4], struct.unpack(">I", chunk[4:])[0]
        if kind == b"COMM":
            data = f.read(size)
            frames = struct.unpack(">I", data[2:6])[0]
            return frames / _extended(data[8:18])
        f.seek(size + (size % 2), 1)


def _extended(b):
    """An 80-bit IEEE float (AIFF's sample rate)."""
    exponent = struct.unpack(">H", b[:2])[0] & 0x7FFF
    mantissa = struct.unpack(">Q", b[2:10])[0]
    return mantissa * 2.0 ** (exponent - 16383 - 63)


def _flac(f):
    f.seek(4)
    block = f.read(4)
    if block[0] & 0x7F != 0:
        return None      # STREAMINFO always comes first
    info = f.read(18)
    rate = (info[10] << 12) | (info[11] << 4) | (info[12] >> 4)
    total = ((info[13] & 0x0F) << 32) | struct.unpack(">I", info[14:18])[0]
    return total / float(rate) if rate and total else None


_BITRATES = {
    (1, 1): (0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448),
    (1, 2): (0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384),
    (1, 3): (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
    (2, 1): (0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256),
    (2, 2): (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
}
_BITRATES[(2, 3)] = _BITRATES[(2, 2)]
_RATES = {1: (44100, 48000, 32000), 2: (22050, 24000, 16000), 25: (11025, 12000, 8000)}


def _frame_header(b):
    """(version 1/2/25, layer, bit rate kbit/s, sample rate, samples per frame,
    mono) of an MPEG audio frame header, or None."""
    if len(b) < 4 or b[0] != 0xFF or (b[1] & 0xE0) != 0xE0:
        return None
    version = {3: 1, 2: 2, 0: 25}.get((b[1] >> 3) & 3)
    layer = {3: 1, 2: 2, 1: 3}.get((b[1] >> 1) & 3)
    bit_index, rate_index = b[2] >> 4, (b[2] >> 2) & 3
    if version is None or layer is None or bit_index in (0, 15) or rate_index == 3:
        return None
    bitrate = _BITRATES[(1 if version == 1 else 2, layer)][bit_index]
    rate = _RATES[version][rate_index]
    samples = 384 if layer == 1 else (1152 if layer == 2 or version == 1 else 576)
    return version, layer, bitrate, rate, samples, (b[3] >> 6) == 3


def _mp3(f, size):
    start = 0
    head = f.read(10)
    if head[:3] == b"ID3":
        # The ID3v2 tag's size: four 7-bit bytes, plus a footer if flagged.
        start = 10 + ((head[6] << 21) | (head[7] << 14) | (head[8] << 7) | head[9])
        if head[5] & 0x10:
            start += 10
    f.seek(start)
    data = f.read(64 * 1024)
    for i in range(len(data) - 4):
        header = _frame_header(data[i:i + 4])
        if header is None:
            continue
        version, layer, bitrate, rate, samples, mono = header
        frame = data[i:i + 200]
        # Xing / Info: after the side information (MPEG-1: 32 bytes, 17 mono).
        side = (17 if mono else 32) if version == 1 else (9 if mono else 17)
        tag = frame[4 + side:8 + side]
        if tag in (b"Xing", b"Info"):
            flags = struct.unpack(">I", frame[8 + side:12 + side])[0]
            if flags & 1:
                frames = struct.unpack(">I", frame[12 + side:16 + side])[0]
                return frames * samples / float(rate)
        if frame[36:40] == b"VBRI":
            frames = struct.unpack(">I", frame[50:54])[0]
            return frames * samples / float(rate)
        # Constant bit rate: the audio's bytes at that rate (an ID3v1 tag at
        # the end is not audio).
        f.seek(size - 128)
        end = size - 128 if f.read(3) == b"TAG" else size
        return (end - (start + i)) * 8 / (bitrate * 1000.0)
    return None
