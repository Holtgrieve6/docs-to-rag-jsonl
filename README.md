[README.md](https://github.com/user-attachments/files/36754246/README.md)
### TL;DR

- Build JSONL chunks from accepted Markdown observations, retaining each source URL, capture time, heading path and source line range.
- Keep fenced examples intact and send oversized blocks to a review file rather than silently shortening them.
- Merge exactly identical chunk text while preserving every source occurrence in the merged record.
- Run the fictional offline dataset first; collecting live pages requires a separate credential and service request.

A retrieved passage needs enough context to identify where it came from. A chunk containing an installation command is easier to check when its record also names the source page, section and captured lines.

This repository prepares that intermediate dataset. The pipeline is explicit URLs → Markdown observations → accepted page bodies → heading-aware chunks → JSONL and a quality report. It stops before embeddings, a vector database or generated answers.

The optional collector uses the [Nstdata Crawl Python SDK](https://docs.nstdata.io/docs/sdks/python/overview) to obtain Markdown. Chunk boundaries, duplicate handling and quality decisions are implemented by the local Python code. The committed examples contain original fictional documentation.

## Inspect the dataset without a service account

The offline demo builds a complete dataset using the files in [fixtures](fixtures/pages.json).

Use Python 3.10 or later and run this command from the repository root:

```bash
python3 dataset.py demo --out runs/demo
```

The observed output is:

```text
{"unique_chunks": 5, "source_occurrences": 8, "rejected_blocks": 1, "page_statuses": {"accepted": 2, "partial": 1, "excluded": 2}}
Report: runs/demo/quality.md
```

Two accepted pages contain the same sample guide at different fictional URLs. Their identical text shares chunk records, while their source entries remain separate. A third page contains an oversized fenced payload. Its smaller sections remain available, and the oversized block is recorded for review. An empty page and an unsuccessful observation are excluded.

Open the committed [chunks.jsonl](examples/demo/chunks.jsonl), [quality report](examples/demo/quality.md) and [rejected blocks](examples/demo/rejected.jsonl) to inspect those outcomes without running Python. Every JSONL line is one complete JSON object; the file is not a JSON array.

Choose a new output directory for each run. The builder refuses to overwrite an existing directory.

## Define which page observations can enter the dataset

The input manifest decides which saved observations the builder evaluates.

Each entry in `pages.json` includes `source_url`, a timezone-aware `captured_at`, task status, success, target HTTP status, truncation state and a relative Markdown path. The top-level `mode` identifies a demo, capture or manually assembled input.

The builder accepts a page only when status is `completed`, success is explicitly true, target status is a known 2xx integer and truncation is explicitly false. A missing truncation flag remains unknown and is excluded by this project's policy. These are acceptance rules for the example, rather than a claim that every successful API response includes every field.

The [SDK result guide](https://github.com/nstdata-ai/crawl-py/blob/main/docs/guide.md) explains the distinction between task results, metadata, content getters and referenced content. The collector reads referenced Markdown while its client is still open.

The manifest is limited to 20 observations, and each document is limited to 2 MiB. Paths must resolve inside the manifest directory. Keep the source files beside the manifest when moving a capture.

## Split supported Markdown without cutting examples

The chunker uses ATX headings, paragraphs and top-level fenced code blocks as its supported structural boundaries.

An ATX heading updates `heading_path`. The next heading starts a new section; paragraphs within the same section can share a chunk when their combined text fits the configured character limit. The text is retained as an exact span of the captured file, with one-based, inclusive line ranges.

Fence handling recognizes backticks and tildes, including longer opening delimiters. A heading marker inside a fence remains code. The delimiter rules are informed by the [CommonMark fenced-code specification](https://spec.commonmark.org/0.31.2/#fenced-code-blocks), but this small scanner is not a complete CommonMark parser. Setext headings, nested list structure, HTML blocks and indented code do not receive equivalent structural interpretation.

The default limit is 1,200 Python characters, including line endings. It is not a model-token limit. An indivisible paragraph or fence beyond that limit goes to `rejected.jsonl`; the original Markdown remains available. An unclosed fence excludes the page rather than producing uncertain code boundaries.

To select a different character budget, rebuild the same inputs:

```bash
python3 dataset.py build --manifest fixtures/pages.json --max-chars 1600 --out runs/larger-chunks
```

Inspect the resulting report before choosing an embedding model. The appropriate downstream token budget depends on the tokenizer and how your application adds context.

## Preserve provenance when removing exact duplicates

Exact duplicate text shares a chunk record with a list of source occurrences.

Each record contains `chunk_id`, `content_sha256`, `text`, `characters` and `sources`. Each source occurrence retains its observation number, URL, capture time, heading path and line range. The observation number connects the occurrence to its input manifest entry.

The content hash identifies identical UTF-8 chunk text. It is not an authenticity signature. A changed whitespace character produces different text, and similar paragraphs are not merged. Identical text under different headings can still share a record because their heading paths remain attached to the separate occurrences.

The writer uses Python's [JSON encoder](https://docs.python.org/3.12/library/json.html) to escape newlines inside each record. Read each physical JSONL line with `json.loads`; the decoded `text` field contains the original line breaks.

## Collect your own documentation observations

Online collection needs Python 3.10+, the pinned SDK, your own Crawl API access and available credits.

The offline build and tests were executed, including the real installed SDK talking to an original local HTTP fixture. Authenticated collection from the service has not been executed for this article.

Install the collector dependency in an isolated environment. The setup commands below are for macOS and Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Edit [urls.txt](urls.txt) to name the public documentation you are permitted to collect. Export `NSTDATA_API_TOKEN` in the same terminal, keeping its value out of source control. A `.env` file alone is not loaded by this collector.

The following capture calls the live service and uses account credits. It remains unverified with valid credentials; start with one approved URL and inspect its manifest before building:

```bash
python collect.py --urls urls.txt --out captures/first
python dataset.py build --manifest captures/first/pages.json --out runs/first
```

Collection is sequential and uses explicit URLs. A failed page remains visible in the manifest. The collector does not discover additional pages, retry failed submissions automatically or establish that the saved text matches every visitor's view.

## Decide what to load into your index

The quality report identifies which observations and blocks need review before ingestion.

`accepted` means the local checks admitted that page. `partial` means at least one oversized block was withheld. `excluded` identifies an observation that supplied no accepted chunks. A build exits with `2` when exclusions or rejected blocks remain, while preserving its reports; the intentional demo returns `0` when its workflow completes.

Run the local checks after changing the scanner or acceptance rules:

```bash
python -m unittest discover -s tests -v
```

The suite covers exact line ranges, duplicate provenance, fences, output preservation and the installed SDK's HTTP contract. The SDK contract test uses a loopback server and a fictional token; it needs the dependency installed and permission to bind a local port. No production key is needed.

Keep the source observations with the resulting dataset. Review source text as untrusted data before passing it to an agent, and evaluate retrieval and answer quality separately when you connect a downstream system.

## FAQ

**Q: Does this repository build a working question-answering application?**

It prepares JSONL and quality reports. You choose and evaluate the embedding, retrieval and answer-generation components separately.

**Q: Can the offline demo run without the SDK?**

Yes. The builder and core tests use the Python standard library. Install `requirements.txt` for online collection and the SDK HTTP contract test.

**Q: Are the chunk limits measured in tokens?**

No. The limit counts Python characters. Apply your chosen model's tokenizer before ingestion if you need an exact token budget.

**Q: Will duplicate removal discard a source citation?**

Exact duplicates keep all source occurrences in the shared record. Similar but unequal text remains separate.

**Q: What happens when a page contains a very large code example?**

The oversized fenced block is withheld and recorded for review. Increase the limit or apply a separately reviewed code-aware transformation; the builder does not shorten the example.

**Q: Which websites should supply the input?**

Use documentation you maintain or public pages you are authorized to collect and reuse. Keep the URL list small and review its scope before making live requests.
