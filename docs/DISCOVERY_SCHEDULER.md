# Discovery jobs and scheduler

- Queue: `discovery_jobs` table; partial unique index = one queued/running job per source;
  claimed with `FOR UPDATE SKIP LOCKED`; heartbeat every 10 s doubles as the cancel check;
  stale jobs (default 30 min) requeued; retries back off 2^n minutes (max 60), max attempts per job.
- Nothing runs unattended by default. `EXAMPILOT_SCHEDULER_ENABLED=false`; the `Scheduler`
  refuses to start otherwise, and only sources an operator enabled are enqueued.
- Manual: `python -m app.cli jobs enqueue SLUG --actor you` then `python -m app.cli jobs work`
  (runs queued jobs in the foreground and exits). `scheduler run-once` / `scheduler run`
  (foreground, Ctrl+C) need the setting. No service is installed.
- No Redis/Celery: PostgreSQL is sufficient for the expected volume.
