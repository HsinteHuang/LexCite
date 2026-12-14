FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends git unar ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY scripts/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY scripts/opendata_sync.py scripts/process_gdrive_queue.py scripts/fetch_and_parse.py scripts/highlight_pdf.py scripts/cloudrun_queue.py scripts/build_jid_index.py scripts/resolve_citation_urls.py scripts/daily_sync.py scripts/nightly.py ./
# daily_sync.py imports process_deletions from the same directory; the copy under scripts/
# stays for lexcite-jdoc-check, whose args use scripts/process_deletions.py.
COPY scripts/process_deletions.py ./process_deletions.py
COPY scripts/process_deletions.py ./scripts/process_deletions.py
COPY src/data/cases ./src/data/cases

CMD ["python3", "opendata_sync.py"]
