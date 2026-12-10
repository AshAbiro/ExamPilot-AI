# deduplication

`checksums.py` computes streaming SHA-256 checksums and keeps an index to
detect exact duplicates before storage. The database also enforces unique
content checksums for resource records.
