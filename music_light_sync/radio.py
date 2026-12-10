"""Minimal rtl_tcp client, which streams interleaved unsigned 8-bit IQ samples."""

import socket
import struct

import numpy as np

SAMPLE_RATE = 1_024_000
BLOCK_SAMPLES = 65_536


def validate_frequency(value):
    """Only FM broadcast frequencies are accepted by the prototype."""
    frequency = float(value)
    if not 87.5 <= frequency <= 108.0:
        raise ValueError("FM frequency must be between 87.5 and 108 MHz")
    return frequency


def receive_exact(sock, count):
    """Read the requested number of bytes even if TCP splits the response."""
    result = bytearray()
    while len(result) < count:
        chunk = sock.recv(count - len(result))
        if not chunk:
            raise ConnectionError("RTL-TCP connection closed")
        result.extend(chunk)
    return bytes(result)


class RtlTcp:
    """Single-client RTL-TCP connection. Close on any network error."""

    def __init__(self, host, port):
        self.host = str(host)
        self.port = int(port)
        self.socket = None

    def __enter__(self):
        try:
            self.socket = socket.create_connection((self.host, self.port), timeout=8)
            self.socket.settimeout(8)
            header = receive_exact(self.socket, 12)
            if header[:4] != b"RTL0":
                raise ConnectionError("RTL-TCP handshake missing RTL0")
            # Commands are an unsigned byte opcode plus unsigned 32-bit BE value.
            self.command(0x02, SAMPLE_RATE)
            self.command(0x03, 0)  # Tuner automatic gain control.
            return self
        except Exception:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *_):
        if self.socket is not None:
            self.socket.close()
            self.socket = None

    def command(self, opcode, value):
        self.socket.sendall(struct.pack(">BI", opcode, int(value)))

    def tune(self, frequency_mhz):
        frequency = validate_frequency(frequency_mhz)
        self.command(0x01, round(frequency * 1_000_000))

    def samples(self):
        """Convert RTL-TCP unsigned IQ bytes to centered complex samples."""
        raw = np.frombuffer(
            receive_exact(self.socket, BLOCK_SAMPLES * 2), dtype=np.uint8
        ).astype(np.float32)
        raw -= 127.5
        return raw[::2] + 1j * raw[1::2]
