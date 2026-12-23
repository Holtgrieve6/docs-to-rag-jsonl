#!/usr/bin/env python3
"""Build a small, inspectable JSONL dataset from accepted Markdown observations."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

MAX_BYTES = 2 * 1024 * 1024
HEADING = re.compile(r'^ {0,3}(#{1,6})[ \t]+(.*?)[ \t]*$')
FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})(.*)$')


def valid_url(value):
    parsed = urlsplit(value)
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username is not None or parsed.password is not None:
        raise ValueError('source_url must be an HTTP(S) URL without embedded credentials')
    return value


def timestamp(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('captured_at needs a timezone')
    return value


def segments(text):
    """Return paragraph/fence spans and heading metadata; preserve original lines."""
    lines = text.splitlines(keepends=True)
    blocks, path, start, index = [], [], None, 0

    def flush(end):
        nonlocal start
        if start is not None:
            blocks.append((start, end, [item[1] for item in path]))
            start = None

    while index < len(lines):
        line = lines[index].rstrip('\r\n')
        fence = FENCE.match(line)
        if fence:
            flush(index)
            marker = fence.group(1)
            closing = re.compile(r'^ {0,3}' + re.escape(marker[0]) + '{' + str(len(marker)) + r',}[ \t]*$')
            end = index + 1
            while end < len(lines) and not closing.match(lines[end].rstrip('\r\n')):
                end += 1
            if end == len(lines):
                raise ValueError('unclosed_fence')
            blocks.append((index, end + 1, [item[1] for item in path]))
            index = end + 1
            continue
        heading = HEADING.match(line)
        if heading:
            flush(index)
            depth = len(heading.group(1))
            title = re.sub(r'[ \t]+#+[ \t]*$', '', heading.group(2)).strip(' \t')
            path = [item for item in path if item[0] < depth] + [(depth, title)]
            start = index
        elif not line.strip():
            flush(index)
        elif start is None:
            start = index
        index += 1
    flush(len(lines))
    return lines, blocks


def chunks_for(text, limit):
    lines, blocks = segments(text)
    accepted, rejected, current = [], [], None
    for first, last, headings in blocks:
        value = ''.join(lines[first:last])
        if len(value) > limit:
            if current is not None:
                accepted.append(current)
                current = None
            rejected.append({'reason': 'atomic_block_too_large', 'start_line': first + 1,
                             'end_line': last, 'characters': len(value), 'heading_path': headings})
            continue
        if current is not None:
            combined = ''.join(lines[current['start_line'] - 1:last])
            starts_section = HEADING.match(lines[first].rstrip('\r\n')) is not None
            if not starts_section and headings == current['heading_path'] and len(combined) <= limit:
                current.update(end_line=last, text=combined)
                continue
            accepted.append(current)
        current = {'start_line': first + 1, 'end_line': last, 'heading_path': headings, 'text': value}
    if current is not None:
        accepted.append(current)
    return accepted, rejected


def build(manifest_path, out, limit=1200):
    if not 80 <= limit <= 20000:
        raise ValueError('max_chars must be between 80 and 20000')
    manifest_path = Path(manifest_path).resolve()
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    if manifest.get('mode') not in {'demo', 'capture', 'manual'}:
        raise ValueError('manifest mode must be demo, capture or manual')
    pages = manifest.get('pages')
    if not isinstance(pages, list) or not 1 <= len(pages) <= 20:
        raise ValueError('manifest needs between 1 and 20 page observations')
    records, failures, ledger = {}, [], []
    for number, page in enumerate(pages, 1):
        source = valid_url(page['source_url'])
        captured = timestamp(page['captured_at'])
        row = {'observation': number, 'source_url': source, 'captured_at': captured}
        status = page.get('http_status')
        accepted = (page.get('status') == 'completed' and page.get('success') is True
                    and type(status) is int and 200 <= status < 300 and page.get('truncated') is False)
        if not accepted:
            ledger.append(dict(row, status='excluded', reason='unaccepted_observation'))
            continue
        if not isinstance(page.get('path'), str) or not page['path']:
            ledger.append(dict(row, status='excluded', reason='missing_content'))
            continue
        path = (manifest_path.parent / page['path']).resolve()
        path.relative_to(manifest_path.parent)
        if path.stat().st_size > MAX_BYTES:
            ledger.append(dict(row, status='excluded', reason='document_too_large'))
            continue
        with path.open(encoding='utf-8', newline='') as handle:
            text = handle.read()
        if not text.strip():
            ledger.append(dict(row, status='excluded', reason='empty_content'))
            continue
        try:
            pieces, rejected = chunks_for(text, limit)
        except ValueError as error:
            ledger.append(dict(row, status='excluded', reason=str(error)))
            continue
        for issue in rejected:
            failures.append(dict(row, **issue))
        for piece in pieces:
            body = piece.pop('text')
            digest = hashlib.sha256(body.encode('utf-8')).hexdigest()
            record = records.setdefault(body, {'chunk_id': digest, 'content_sha256': digest,
                                                'text': body, 'characters': len(body), 'sources': []})
            record['sources'].append(dict(row, **piece))
        ledger.append(dict(row, status='partial' if rejected else 'accepted', chunks=len(pieces), rejected_blocks=len(rejected)))
    summary = {'mode': manifest['mode'], 'max_chars': limit, 'page_statuses': dict(Counter(p['status'] for p in ledger)),
               'unique_chunks': len(records), 'source_occurrences': sum(len(r['sources']) for r in records.values()),
               'rejected_blocks': len(failures), 'pages': ledger,
               'scope': 'ATX headings, paragraphs and top-level fenced blocks; characters are not model tokens.'}
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    for filename, values in [('chunks.jsonl', records.values()), ('rejected.jsonl', failures)]:
        (out / filename).write_text(''.join(json.dumps(v, ensure_ascii=False) + '\n' for v in values), encoding='utf-8')
    (out / 'quality.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (out / 'quality.md').write_text('# Dataset quality report\n\n'
        + f"Mode: `{manifest['mode']}`. Unique chunks: {len(records)}. Source occurrences: {summary['source_occurrences']}. Rejected blocks: {len(failures)}.\n\n"
        + '| Observation | Page status | Reason |\n|---|---|---|\n'
        + ''.join(f"| {r['observation']} | {r['status']} | {r.get('reason', '')} |\n" for r in ledger)
        + '\nSource URLs and timestamps are in quality.json and chunks.jsonl. Source text is untrusted data; review it before use by an agent.\n', encoding='utf-8')
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('demo', 'build'):
        command = sub.add_parser(name)
        command.add_argument('--out', required=True, type=Path)
        command.add_argument('--max-chars', type=int, default=1200)
        if name == 'build':
            command.add_argument('--manifest', required=True, type=Path)
    args = parser.parse_args()
    manifest = Path(__file__).parent / 'fixtures/pages.json' if args.command == 'demo' else args.manifest
    try:
        result = build(manifest, args.out, args.max_chars)
    except (ValueError, TypeError, KeyError, OSError) as error:
        parser.exit(1, f'Dataset not written: {error}\n')
    print(json.dumps({key: result[key] for key in ('unique_chunks', 'source_occurrences', 'rejected_blocks', 'page_statuses')}))
    print('Report: ' + str(args.out / 'quality.md'))
    return 0 if args.command == 'demo' else (2 if result['rejected_blocks'] or any(p['status'] != 'accepted' for p in result['pages']) else 0)


if __name__ == '__main__':
    raise SystemExit(main())
