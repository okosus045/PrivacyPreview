#!/usr/bin/env python3
"""PrivacyPreview: local screenshot redaction with opaque, flattened export."""
from __future__ import annotations

import argparse
import csv
import io
import ipaddress
import math
import re
import shutil
import subprocess
import sys
import warnings
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

VERSION = '0.1.0'
MAX_PIXELS = 40_000_000
MAX_FILE_BYTES = 400 * 1024 * 1024
FILL = (0, 0, 0)


@dataclass(frozen=True)
class Rect:
    """Half-open image-pixel bounds: x1 <= x < x2, y1 <= y < y2."""
    x1: int
    y1: int
    x2: int
    y2: int
    label: str = 'Manual mask'

    def clipped(self, width: int, height: int) -> Rect | None:
        left, right = sorted((self.x1, self.x2))
        top, bottom = sorted((self.y1, self.y2))
        left, right = max(0, left), min(width, right)
        top, bottom = max(0, top), min(height, bottom)
        if left >= right or top >= bottom:
            return None
        return Rect(left, top, right, bottom, self.label)

    @classmethod
    def from_drag(cls, x1, y1, x2, y2, width, height):
        return cls(math.floor(min(x1, x2)), math.floor(min(y1, y2)),
                   math.ceil(max(x1, x2)), math.ceil(max(y1, y2))).clipped(width, height)


def clean_rgb(source: Image.Image) -> Image.Image:
    """Rebuild visible pixels in a fresh RGB image: no source metadata/alpha."""
    if source.width * source.height > MAX_PIXELS:
        raise ValueError('Image exceeds safety limit (40 megapixels)')
    rgb = Image.new('RGB', source.size, 'white')
    if source.mode in ('RGBA', 'LA', 'PA') or 'transparency' in source.info:
        layer = source.convert('RGBA')
        rgb.paste(layer.convert('RGB'), mask=layer.getchannel('A'))
    else:
        rgb.paste(source.convert('RGB'))
    return rgb


def load_screenshot(path: Path) -> Image.Image:
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError('Image exceeds 400 MiB safety limit')
    with warnings.catch_warnings():
        warnings.simplefilter('error', Image.DecompressionBombWarning)
        with Image.open(path) as src:
            if src.width * src.height > MAX_PIXELS:
                raise ValueError('Image exceeds safety limit (40 megapixels)')
            if getattr(src, 'n_frames', 1) != 1:
                raise ValueError('Animated or multipage files are unsupported')
            oriented = ImageOps.exif_transpose(src)
            return clean_rgb(oriented)


def redact(source: Image.Image, regions: list[Rect]) -> Image.Image:
    output = clean_rgb(source)
    draw = ImageDraw.Draw(output)
    for r in regions:
        clipped = r.clipped(*output.size)
        if clipped is not None:
            draw.rectangle((clipped.x1, clipped.y1, clipped.x2 - 1, clipped.y2 - 1), fill=FILL)
    return output


def export_png(source: Image.Image, regions: list[Rect], output: Path, *, allow_unmasked=False):
    if output.suffix.lower() != '.png':
        raise ValueError('Only flattened PNG export is supported; choose a .png filename')
    regions = [r for r in regions if r.clipped(*source.size)]
    if not regions and not allow_unmasked:
        raise ValueError('No valid masks; explicitly allow metadata-only export if intended')
    result = redact(source, regions)
    # Complete encoding in memory before acquiring the destination, to avoid
    # leaving a half-encoded image if Pillow fails. Exclusive create guarantees
    # no pre-existing file, including the original, can be overwritten.
    buffer = io.BytesIO()
    result.save(buffer, 'PNG', pnginfo=None)
    data = buffer.getbuffer()
    with output.open('xb') as f:
        written = f.write(data)
        if written != len(data):
            raise OSError('Incomplete output; check available disk space')


# Heuristics only. Matched values never leave process memory; callers get
# rectangles and categories, not the OCR strings. Names/addresses are context
# dependent and must be masked manually. Phone pattern may hit account numbers.
PATTERNS = (
    ('Email address', re.compile(r"(?i)\b[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}\b")),
    ('Possible phone', re.compile(r'(?<!\w)(?:\+?\d[\d ()\-.]{5,}\d)(?!\w)')),
    ('IPv4 address', re.compile(r'(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])')),
    ('Credential label', re.compile(r'(?i)\b(?:password|passwd|passcode|secret|api[ _-]?key|token|(?:proxy[ _-]?)?authorization|пароль|секрет|токен)\s*[:=]\s*\S.*')),
    ('Account or code', re.compile(r'(?i)\b(?:account(?:\s+(?:id|no\.?))?|user[ _-]?id|verification\s+code|otp|код|сч[её]т)\s*[:=]\s*[\w-]{4,}')),
    ('Link with secret', re.compile(r'(?i)https?://[^\s]+(?:token|secret|password|key|auth|session)=[^\s]+')),
)


@dataclass(frozen=True)
class Word:
    text: str
    rect: Rect


def _pattern_spans(line):
    for name, regex in PATTERNS:
        for m in regex.finditer(line):
            if name == 'Possible phone':
                d = sum(ch.isdigit() for ch in m.group())
                if not 8 <= d <= 16 or re.fullmatch(r'\d{4}-\d{2}-\d{2}', m.group()):
                    continue
                if re.fullmatch(r'(?:\d{1,3}\.){3}\d{1,3}', m.group()):
                    continue
            if name == 'IPv4 address':
                try:
                    ipaddress.IPv4Address(m.group())
                except ValueError:
                    continue
            yield name, m.start(), m.end()


def _line_suggestions(words, width, height):
    line = ''
    spans = []
    for word in words:
        if line:
            line += ' '
        start = len(line)
        line += word.text
        spans.append((start, len(line), word.rect))
    regions = []
    for label, start, end in _pattern_spans(line):
        boxes = [r for a, b, r in spans if start < b and end > a]
        if not boxes:
            continue
        padding = max(3, round(mean_height(boxes) * 0.18))
        r = Rect(min(r.x1 for r in boxes) - padding,
                 min(r.y1 for r in boxes) - padding,
                 max(r.x2 for r in boxes) + padding,
                 max(r.y2 for r in boxes) + padding,
                 label).clipped(width, height)
        if r is not None:
            regions.append(r)
    return regions


def mean_height(boxes):
    return sum(r.y2-r.y1 for r in boxes) / len(boxes)


def parse_tsv(tsv: str, width: int, height: int) -> list[Rect]:
    lines = defaultdict(list)
    for row in csv.DictReader(io.StringIO(tsv), delimiter='\t', quoting=csv.QUOTE_NONE):
        try:
            value = (row.get('text') or '').strip()
            if row.get('level') != '5' or not value:
                continue
            left, top = int(row['left']), int(row['top'])
            w, h = int(row['width']), int(row['height'])
            r = Rect(left, top, left+w, top+h).clipped(width,height) if w>0 and h>0 else None
            if r is None:
                continue
            group = tuple(int(row[k]) for k in ('page_num','block_num','par_num','line_num'))
            lines[group].append(Word(value, r))
        except (ValueError, KeyError, TypeError):
            continue
    regions = []
    for words in lines.values():
        regions += _line_suggestions(words,width,height)
    # Deduplicate identical rectangles (e.g. phone and account overlap).
    unique = {}
    for r in regions:
        key = (r.x1,r.y1,r.x2,r.y2)
        if key in unique:
            prior = unique[key]
            if r.label not in prior.label:
                unique[key] = Rect(*key, prior.label+' / '+r.label)
        else:
            unique[key] = r
    return sorted(unique.values(), key=lambda r:(r.y1,r.x1,r.y2,r.x2))


def find_ocr(source: Image.Image, lang='eng', timeout=45) -> list[Rect]:
    exe = shutil.which('tesseract')
    if not exe:
        raise RuntimeError('Tesseract OCR is not installed or not on PATH; manual masking remains available')
    if not re.fullmatch(r'[A-Za-z0-9_]+(?:\+[A-Za-z0-9_]+)*', lang):
        raise ValueError('Invalid OCR language selection')
    # Pipe PNG and TSV solely through local subprocess stdin/stdout: no image
    # files, OCR text, or remote services used. No shell is invoked.
    buffer = io.BytesIO()
    clean_rgb(source).save(buffer, 'PNG')
    try:
        result = subprocess.run([exe,'stdin','stdout','-l',lang,'--psm','11','tsv'],
                                input=buffer.getvalue(), stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE,timeout=timeout,check=False,
                                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    except subprocess.TimeoutExpired as e:
        raise RuntimeError('OCR timed out; use manual masking') from None
    if result.returncode:
        raise RuntimeError(f'OCR failed (exit {result.returncode}); check installed language data')
    return parse_tsv(result.stdout.decode('utf-8','replace'),*source.size)


def _parse_region(value):
    try:
        parts = value.split(',')
        if len(parts) != 4:
            raise ValueError('wrong coordinate count')
        return Rect(*map(int, parts))
    except ValueError:
        raise argparse.ArgumentTypeError('Expected x1,y1,x2,y2 in image pixels')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('image',type=Path,nargs='?',help='source screenshot (read-only)')
    p.add_argument('--gui',action='store_true',help='open native editor')
    p.add_argument('--mask',type=_parse_region,action='append',default=[],metavar='X1,Y1,X2,Y2')
    p.add_argument('--suggest',action='store_true',help='run local OCR; print bounding boxes only')
    p.add_argument('--ocr-lang',default='eng',help='installed Tesseract language(s), e.g. eng+rus')
    p.add_argument('--accept-suggestions',action='store_true',help='explicitly apply all OCR suggestions; manual review is still required')
    p.add_argument('--output',type=Path,help='NEW .png path; no overwrite')
    p.add_argument('--allow-unmasked',action='store_true',help='explicit metadata-only export')
    p.add_argument('--version',action='version',version=VERSION)
    args=p.parse_args(argv)
    if args.gui or args.image is None:
        try:
            from privacypreview_gui import launch
            return launch(args.image)
        except (ImportError,RuntimeError) as err:
            p.error(f'GUI unavailable: {err}')
    try:
        source=load_screenshot(args.image)
        regions=list(args.mask)
        if args.suggest or args.accept_suggestions:
            guesses=find_ocr(source,args.ocr_lang)
            for r in guesses:
                print(f'{r.label}: {r.x1},{r.y1},{r.x2},{r.y2}')
            print('OCR suggestions are incomplete. Review image manually; values are not printed.')
            if args.accept_suggestions:
                regions+=guesses
        if args.output:
            export_png(source,regions,args.output,allow_unmasked=args.allow_unmasked)
            print('New flattened PNG written. Review the exported copy before sharing.')
        elif not args.suggest:
            p.error('Specify --output or --suggest, or use --gui')
    except (OSError,ValueError,RuntimeError,Image.DecompressionBombError,Image.DecompressionBombWarning) as err:
        p.error(str(err))
    return 0

if __name__=='__main__':
    sys.exit(main())
