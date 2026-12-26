"""Pack the ten PNG representations in a modern ICNS container."""
from pathlib import Path
import struct
import sys

def chunk(name, data):
    return struct.pack('>4sI', name.encode(), len(data) + 8) + data

folder = Path(sys.argv[1])
body = b''
for tag, size in zip('icp4 ic11 icp5 ic12 ic07 ic13 ic08 ic14 ic09 ic10'.split(),
                      [16, 16, 32, 32, 128, 128, 256, 256, 512, 512]):
    suffix = '@2x' if tag.startswith('ic1') else ''
    body += chunk(tag, (folder / f'icon_{size}x{size}{suffix}.png').read_bytes())
Path(sys.argv[2]).write_bytes(chunk('icns', body))
