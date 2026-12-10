# validators

`file_types.py` identifies files by their content (magic bytes), not by
their name or the server's Content-Type, and only accepts the types an
acquisition policy allows. Executables and scripts are always rejected.
