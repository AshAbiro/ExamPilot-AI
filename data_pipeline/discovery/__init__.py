"""Phase 1.2 resource discovery: bounded, allowlisted, metadata-only.

Discovery finds *links and metadata* (title, description, dates, HTTP
headers, declared licences). It never stores document or dataset content;
acquisition is Phase 1.3. Everything fetched is untrusted data: nothing in a
discovered page is ever interpreted as an instruction.

Layout:
    models.py      result types shared by adapters, engine and backend
    config.py      per-source discovery configuration + run limits
    http.py        the only network path: SSRF-safe, bounded, polite fetcher
    robots.py      robots.txt evaluation
    parsers/       HTML, sitemap, feed and API metadata parsers
    adapters/      one module per discovery method (see SOURCE_ADAPTER_GUIDE)
    engine.py      runs a source's adapters with error isolation and limits
"""
