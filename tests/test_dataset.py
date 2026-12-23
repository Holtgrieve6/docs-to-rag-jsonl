import json
from pathlib import Path
import tempfile
import unittest

from dataset import build, chunks_for, segments, timestamp, valid_url


class DatasetTests(unittest.TestCase):
    def test_heading_path(self):
        _, blocks = segments('# Guide\n\nIntro\n\n## Install\n\nRun now.\n\n### Linux\n\nUse a shell.\n')
        self.assertEqual(blocks[-1][2], ['Guide', 'Install', 'Linux'])

    def test_attached_hash_is_part_of_heading(self):
        _, blocks = segments('# C#\n\nText.\n\n## F# ###\n\nMore.\n')
        self.assertEqual(blocks[0][2], ['C#'])
        self.assertEqual(blocks[-1][2], ['C#', 'F#'])

    def test_code_hash_is_not_a_heading(self):
        chunks, rejected = chunks_for('# Guide\n\n```python\n# a comment\nprint(1)\n```\n', 200)
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0]['heading_path'], ['Guide'])
        self.assertFalse(rejected)

    def test_tilde_fence_and_shorter_inner_marker(self):
        text = '~~~~\n~~~\n# text\n~~~~\n'
        chunks, _ = chunks_for(text, 200)
        self.assertEqual(chunks[0]['text'], text)

    def test_unclosed_fence(self):
        with self.assertRaisesRegex(ValueError, 'unclosed'):
            chunks_for('```python\nprint(1)\n', 200)

    def test_oversize_atomic_block_keeps_later_content(self):
        chunks, rejected = chunks_for('```\n' + 'x' * 100 + '\n```\n\n## Next\n\nReady.\n', 80)
        self.assertEqual(rejected[0]['reason'], 'atomic_block_too_large')
        self.assertIn('Ready.', chunks[0]['text'])

    def test_exact_line_ranges_and_crlf(self):
        text = '# Guide\r\n\r\nOne.\r\n\r\nTwo.\r\n'
        chunks, _ = chunks_for(text, 80)
        for chunk in chunks:
            self.assertEqual(chunk['text'], ''.join(text.splitlines(keepends=True)[chunk['start_line']-1:chunk['end_line']]))

    def test_section_limit(self):
        chunks, _ = chunks_for('# One\n\nA.\n\n## Two\n\nB.\n', 200)
        self.assertEqual(len(chunks), 2)

    def test_repeated_heading_starts_a_new_section(self):
        chunks, _ = chunks_for('# Guide\n\n## Example\n\nFirst.\n\n## Example\n\nSecond.\n', 200)
        examples = [c for c in chunks if c['heading_path'] == ['Guide', 'Example']]
        self.assertEqual(len(examples), 2)
        self.assertNotIn('Second.', examples[0]['text'])

    def test_embedded_credentials_rejected(self):
        with self.assertRaises(ValueError):
            valid_url('https://user:password@example.com/')

    def test_naive_timestamp_rejected(self):
        with self.assertRaises(ValueError):
            timestamp('2026-12-23T00:00:00')

    def test_exact_dedup_retains_both_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / 'page.md').write_text('# Test\n\nKeep source records.\n')
            base = dict(captured_at='2026-12-23T00:00:00Z', status='completed', success=True, http_status=200, truncated=False, path='page.md')
            pages = [dict(base, source_url=f'https://example.test/{x}') for x in ('one', 'two')]
            (folder / 'pages.json').write_text(json.dumps({'mode':'manual', 'pages':pages}))
            result = build(folder / 'pages.json', folder / 'out')
            self.assertEqual(result['unique_chunks'], 1)
            chunks = json.loads((folder / 'out/chunks.jsonl').read_text())
            self.assertEqual(len(chunks['sources']), 2)
            self.assertEqual(result['source_occurrences'], 2)

    def test_unknown_truncation_excluded(self):
        self.assertEqual(self.run_page(truncated=None)['pages'][0]['status'], 'excluded')

    def test_http_404_excluded(self):
        self.assertEqual(self.run_page(http_status=404)['pages'][0]['status'], 'excluded')

    def test_missing_content_excluded(self):
        self.assertEqual(self.run_page(path=None)['pages'][0]['reason'], 'missing_content')

    def test_path_escape_rejected(self):
        with self.assertRaises(ValueError):
            self.run_page(path='../outside.md')

    def test_existing_output_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'out'
            build(Path(__file__).parent.parent/'fixtures/pages.json', out)
            original = (out/'chunks.jsonl').read_bytes()
            with self.assertRaises(FileExistsError):
                build(Path(__file__).parent.parent/'fixtures/pages.json', out)
            self.assertEqual((out/'chunks.jsonl').read_bytes(), original)

    def run_page(self, **changes):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder/'page.md').write_text('# Test\n\nValue.\n')
            page = dict(source_url='https://example.test/', captured_at='2026-12-23T00:00:00Z', status='completed', success=True,
                        http_status=200, truncated=False, path='page.md')
            page.update(changes)
            (folder/'pages.json').write_text(json.dumps({'mode':'manual','pages':[page]}))
            return build(folder/'pages.json', folder/'out')


if __name__ == '__main__':
    unittest.main()
