# Licensing and rights workflow

Deny by default. Nine permissions per resource (metadata discovery, download, internal processing,
storage, commercial use, redistribution, derivative works, AI training, public display); four per
source. All start `unknown`.

1. `evidence add` (recorder) → `evidence verify` (a different person).
2. `rights set` to allowed/conditional requires verified, unexpired evidence for the same subject,
   and the granter must differ from the verifier. Every change is a `permission_changes` row.
3. `rights expire` turns grants past their expiry into `expired`.
4. A resource is public only if `verification_status = approved` (DB constraint: verified licence
   + evidence) **and** `public_display` is allowed/conditional. Phase 1.1 also listed discovered
   records; this was tightened in Phase 1.2.
5. `resources quarantine` = restricted + public display not allowed.
6. Refusing a source's metadata permission switches its discovery off.
A dataset's declared licence is recorded as `declared_license` only; it grants nothing.
