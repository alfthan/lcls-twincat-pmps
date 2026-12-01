import sys

SRC = 'lcls-twincat-pmps/_patch708.py'
TARGET = 'lcls-twincat-pmps/PMPS/MajorComponents/FB_LinearDeviceStateTable.TcPOU'

captured = []


class Stop(Exception):
    pass


def fake_patch(rel_path, pairs):
    captured.extend(pairs)
    raise Stop()


code = open(SRC, encoding='utf-8').read()
code = code.replace('def patch(', 'def patch_original(')
ns = {'__name__': 'diag', 'sys': sys, 'patch': fake_patch}
try:
    exec(compile(code, SRC, 'exec'), ns)
except Stop:
    pass

text = open(TARGET, 'rb').read().decode('utf-8-sig').replace('\r\n', '\n')
print('pairs captured:', len(captured))
for idx, (old, new) in enumerate(captured):
    c = text.count(old)
    print('pair %d: matches=%d len=%d first=%r' % (idx, c, len(old), old[:40]))
    if c == 0:
        probe = old[:40]
        pos = text.find(probe)
        print('  probe found at', pos)
        if pos >= 0:
            seg = text[pos:pos + len(old) + 20]
            for k in range(min(len(seg), len(old))):
                if seg[k] != old[k]:
                    print('  first diff at offset', k)
                    print('  file: %r' % seg[max(0, k - 50):k + 50])
                    print('  mine: %r' % old[max(0, k - 50):k + 50])
                    break
            else:
                print('  no diff within len; file tail: %r' % seg[len(old) - 20:])
