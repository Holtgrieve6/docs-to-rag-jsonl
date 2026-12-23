#!/usr/bin/env python3
"""Collect at most 20 explicit documentation URLs as Markdown observations."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path

from dataset import valid_url


def collect(urls, out, client):
    from nstdata_ai_crawl import ScrapeRequestDto, NstDataApiError
    if not 1 <= len(urls) <= 20 or len(set(urls)) != len(urls):
        raise ValueError('provide 1 to 20 distinct URLs')
    for url in urls:
        valid_url(url)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    (out / 'pages').mkdir()
    observations = []
    try:
        for number, url in enumerate(urls, 1):
            record = {'source_url': url, 'captured_at': datetime.now(timezone.utc).isoformat(), 'status': 'error',
                      'success': False, 'http_status': None, 'truncated': None}
            try:
                result = client.submit_scrape_task_sync(ScrapeRequestDto(
                    url=url, formats=['markdown'], onlyMainContent=True, timeout=60000))
                data = result.data
                record.update(status=result.status, success=result.success, task_id=result.id)
                if data is not None:
                    record.update(http_status=data.metadata.statusCode if data.metadata else None, truncated=data.truncated)
                    if result.status == 'completed' and result.success is True:
                        value = data.get_markdown()
                        if value is not None:
                            relative = f'pages/{number:03d}.md'
                            (out / relative).write_text(value, encoding='utf-8')
                            record['path'] = relative
            except NstDataApiError as error:
                record['error_kind'] = error.kind
            observations.append(record)
    finally:
        (out / 'pages.json').write_text(json.dumps({'mode': 'capture', 'pages': observations}, indent=2) + '\n', encoding='utf-8')
    return observations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--urls', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    token = os.environ.get('NSTDATA_API_TOKEN')
    if not token:
        parser.exit(1, 'Set NSTDATA_API_TOKEN in your environment.\n')
    from nstdata_ai_crawl import NstDataClient
    urls = [line.strip() for line in args.urls.read_text().splitlines() if line.strip() and not line.lstrip().startswith('#')]
    try:
        with NstDataClient(token, max_response_bytes=4 * 1024 * 1024) as client:
            rows = collect(urls, args.out, client)
    except (OSError, ValueError) as error:
        parser.exit(1, str(error) + '\n')
    print(f'Wrote {len(rows)} observations to {args.out}/pages.json; inspect acceptance fields before building.')
    return 0 if all(r['status'] == 'completed' and r['success'] is True and r.get('path') for r in rows) else 2


if __name__ == '__main__':
    raise SystemExit(main())
