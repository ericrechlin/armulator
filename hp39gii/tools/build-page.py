#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""build-page.py CORE.WASM KEYS.TSV TEMPLATE FACEDIR FACE.JS OUT [FIRMWARE.SB] : make the single offline HTML page.

With FIRMWARE.SB the page carries that firmware and starts without being given one. The repository holds no firmware:
it is an input of the build, and such a page is only for whoever may pass the firmware on."""
import base64, gzip, html as H, json, re, sys
wasm, tsv, tpl, facedir, facejs, out = sys.argv[1:7]
firmware = sys.argv[7] if len(sys.argv) > 7 else None
included = ''
if firmware:
    data = open(firmware, 'rb').read()
    if data[20:24] != b'STMP': sys.exit(firmware + ' is not a firmware.sb (no STMP header)')
    included = base64.b64encode(gzip.compress(data, 9, mtime=0)).decode()
LABEL = {'divide': '&divide;', 'multiply': '&times;', 'minus': '&minus;', 'plus': '+', 'Backspace': '&larr;',
         'x^2': 'x<sup>2</sup>', 'x^y': 'x<sup>y</sup>', 'e^x': 'e<sup>x</sup>', '10^x': '10<sup>x</sup>', 'x^-1': 'x<sup>&minus;1</sup>',
         'sqrt': '&radic;', 'nth root': '<sup>n</sup>&radic;', 'angle sign': '&ang;', 'angle': '&ang;&harr;',
         'X,T,theta,n': 'X,T,&theta;,n', 'Sigma': '&Sigma;', 'pi': '&pi;', 'a b/c': 'a&harr;b/c', 'ASIN': 'SIN<sup>&minus;1</sup>',
         'ACOS': 'COS<sup>&minus;1</sup>', 'ATAN': 'TAN<sup>&minus;1</sup>', 'space': '&#9251;'}
keys = {}
for line in open(tsv, encoding='utf-8'):
    if line.startswith('#') or not line.strip(): continue
    p = line.rstrip('\n').split('\t')
    code = int(p[0]); cell = lambda i: LABEL.get(p[i], H.escape(p[i])) if len(p) > i else ''
    keys[code] = [cell(1), cell(2), cell(3)]
def b64(path): return base64.b64encode(open(path, 'rb').read()).decode()
# the faceplate: its design size, the photographed screen and the glass around it, as fractions of the face
lines = open(facedir + '/39gii.face', encoding='utf-8').read().split('\n')
size = next([float(v) for v in l.split()[1:]] for l in lines if l.startswith('size '))
def fractions(mark):
    x, y, w, h = next([float(v) for v in l.split()[2:]] for l in lines if l.startswith(mark))
    return [round(x / size[0], 6), round(y / size[1], 6), round(w / size[0], 6), round(h / size[1], 6)]
files = {name: b64(facedir + '/' + name) for name in
         ('39gii.face', 'PrimeJost-Regular.ttf', 'PrimeJost-Medium.ttf', 'PrimeJost-Bold.ttf')}
face = {'files': files, 'aspect': round(size[0] / size[1], 6), 'screen': fractions('# screen '), 'glass': fractions('# glass ')}
# Emscripten's in-memory home folder reads like a path on someone's machine.
engine = open(facejs, encoding='utf-8').read().replace('/home/web_user', '/web_user').replace('</script', '<\\/script')
html = open(tpl, encoding='utf-8').read()
parts = {'@@WASM@@': b64(wasm), '@@KEYS@@': json.dumps(keys), '@@FACE@@': json.dumps(face), '@@ASPECT@@': str(face['aspect']),
         '@@FONT_REGULAR@@': files['PrimeJost-Regular.ttf'], '@@FONT_BOLD@@': files['PrimeJost-Bold.ttf'], '@@FACEJS@@': engine,
         '@@FWGZ@@': included, '@@OFL@@': H.escape(open(facedir + '/OFL.txt', encoding='utf-8').read())}
html = re.sub(r'@@[A-Z_]+@@', lambda m: parts[m[0]], html)
open(out, 'w', encoding='utf-8').write(html)
print(out, len(html), 'bytes')
