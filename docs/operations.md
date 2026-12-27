# Hermes operation

The browser and bounded worker are separate processes. Keep all application
data, configuration, logs, backups, and release artifacts inside the
selected project directory.

## Prepare the runtime

From the project root, create private directories and empty logs without
truncating existing logs:

```sh
umask 077
install -d -m 700 .runtime .runtime/data .runtime/logs .runtime/backups \
  .runtime/tmp .runtime/cache .runtime/releases .runtime/units
for name in web worker; do
  file=".runtime/logs/$name.log"
  test ! -L "$file" || exit 1
  test -e "$file" || : > "$file"
  chmod 600 "$file"
done
```

Create `.runtime/config.env` with mode 0600 and systemd-compatible
`KEY=value` entries for `CHESS_DB`, `CHESS_SUBJECT`,
`CHESS_REVIEW_ACTOR`, `CHESS_CORPUS`, `CHESS_TAILSCALE_LOGIN`,
`CHESS_WEB_ORIGIN`, `LICHESS_USERNAME`, and optionally
`LICHESS_API_TOKEN`. `CHESS_DB` is an absolute path to an existing database
under `.runtime/data`; both services use it. The subject and Lichess username
identify the same learner. Use the exact HTTPS origin including port 8448,
without a trailing slash, and the exact allowed Tailscale login. Keep actual
identities and credentials out of the repository, command history, output,
and logs. The reviewed units set the project root and socket path.

Back up an existing database before running code that can migrate it. Check
the installed Stockfish binary and its UCI options; the worker defaults to
`/usr/games/stockfish`. Initialize and import data only with the reviewed
release prepared below, never with a newer development checkout.

## Prepare a reviewed release

Choose an exact reviewed full commit SHA. This command archives that commit,
installs its frozen lock non-editably in `.runtime/releases/<sha>/venv`,
checks installed imports and browser assets with isolated Python, and renders
units in `.runtime/units/<sha>`. It seals the release against accidental
writes but does not activate anything. An incomplete release is retained for
inspection. Installation or verification failures write bounded, sanitized
diagnostics to its private `prepare-error.log`; existing paths are preserved.

```sh
export UV_PROJECT_ENVIRONMENT="$PWD/.venv/env"
export UV_CACHE_DIR="$PWD/.venv/cache/uv"
export XDG_CACHE_HOME="$PWD/.venv/cache"
export TMPDIR="$PWD/.venv/tmp"
uv run --no-sync python -m chess_coach.ops_release --project-root "$PWD" --commit <reviewed-full-sha>
```

The installer disables interpreter downloads and uses project-local caches
and temporary files. The units run the exact release's installed Python with
`-I`, with no mutable release pointer. Verify independently from outside
the source tree:

```sh
cd .runtime
./releases/<reviewed-full-sha>/venv/bin/python -I -B -c 'import chess_coach; print(chess_coach.__file__)'
cd ..
```

For a standalone release, the import path must be inside that release's
`venv`; its `COMMIT` file must match the selected SHA.

When the reviewed revision has the exact same `uv.lock`, `pyproject.toml`,
and `.python-version` as a sealed standalone release, an operator may instead reuse that release's
locked dependencies:

```sh
uv run --no-sync python -B -m chess_coach.ops_release --project-root "$PWD" \
  --commit <reviewed-full-sha> --dependency-release <standalone-full-sha>
```

This opt-in path creates a small linked-interpreter venv without installing or
building dependencies. A plain path file puts the candidate's archived
`source/src` first and the standalone release's sealed site-packages second.
The candidate's `DEPENDENCY_RELEASE` marker records the exact base SHA,
configuration hashes, and Python version. Preparation verifies the sealed
base, installed lock versions and RECORD files, offline dependency compatibility,
interpreter identity, candidate imports, service modules and browser resources. It refuses changed configuration or a
compact release as a base.
The version 2 marker also supports the one reviewed development-only addition of
`pytest-xdist==3.8.0` and `execnet==2.1.2`: preparation and release recognition
check the complete pinned package records, the unchanged runtime configuration,
and separate base and candidate hashes. Other dependency changes are refused.
Existing version 1 markers retain their original exact-match behavior.

For this compact path, the isolated import above must resolve under the
candidate release's `source/src`, not under the base release. Preserve the
named standalone base for the entire lifetime of every dependent release,
including rollback. Verify its marker and sealed state before activation or
rollback; if it is unavailable, prepare a standalone release instead. Budget
space for the archived source and venv before staging; this command does not
activate services or remove existing releases.

For a new, absent database only, initialize and import the project-local
puzzle corpus with that same reviewed release:

```sh
release="$PWD/.runtime/releases/<reviewed-full-sha>/venv/bin/python"
"$release" -I -B -m chess_coach.cli --db "$PWD/.runtime/data/coach.sqlite" init-db
"$release" -I -B -m chess_coach.cli --db "$PWD/.runtime/data/coach.sqlite" import-puzzles <project-local-csv> --version <version>
```

Use the imported version for `CHESS_CORPUS`.

## Registration and private access

The next steps write outside the project: unit links under
`~/.config/systemd/user`, user-manager state, and Tailscale Serve state under
`/var/lib/tailscale`. Obtain explicit authorization for those writes before
running them. Linger is already enabled; do not change it.

Inspect existing user unit names and `tailscale serve status --json`. If any
unit name or HTTPS port 8448 route conflicts, stop and resolve the conflict
without replacing it. After authorization, link the five reviewed units
without overwriting existing files, reload the manager, and enable the browser
and both timers:

```sh
unitdir="$PWD/.runtime/units/<reviewed-full-sha>"
mkdir -p "$HOME/.config/systemd/user"
for unit in chess-coach-web.service chess-coach-worker.service chess-coach-worker.timer chess-coach-retry.service chess-coach-retry.timer; do
  ln -s "$unitdir/$unit" "$HOME/.config/systemd/user/$unit"
done
systemctl --user daemon-reload
systemctl --user enable --now chess-coach-web.service chess-coach-worker.timer chess-coach-retry.timer
```

After checking port 8448 is unused and receiving authorization, configure
only the private Serve endpoint from the project root:

```sh
tailscale serve --bg --https=8448 "unix:$PWD/.runtime/web.sock"
```

Do not use Funnel or expose a TCP backend. Confirm the resulting route and
tailnet ACLs, access for the allowed operator, denial for a different identity,
and absence of a direct backend TCP listener. Serve supplies `Host: localhost`
to the Unix backend and the browser requires that exact backend Host and the
exact configured Tailscale login. This is not validation of the original public
Host. For state-changing requests, the browser separately requires the exact
configured public HTTPS Origin and a valid session CSRF token. Missing, `null`,
or incorrect Origins are rejected.

The server returns `Referrer-Policy: same-origin`. The [Fetch Standard](https://fetch.spec.whatwg.org/#origin-header)
allows ordinary same-origin HTTPS form submissions to retain their actual
Origin under this policy; `no-referrer` can cause an `Origin: null` form POST.
The [Referrer Policy specification](https://w3c.github.io/webappsec-referrer-policy/#referrer-policy-same-origin)
withholds referrer information from other origins. Same-origin requests may
include the full page URL as referrer, so keep service logs private.

`X-Forwarded-Host` can be supplied by a caller in this setup; the browser does
not use it to establish identity or origin. Keep the socket directory mode 0700
and its socket mode 0600. Processes with access to that socket are trusted to
supply the identity header, so the service account and directory must remain
private.

If the browser returns 403, first check privately that the request uses the
intended private Serve route and that the allowed login matches the signed-in
Tailscale identity. Check the configured HTTPS origin, including its port,
against the browser address. For a failed state change, reload the page and
retry so the browser obtains a current session and CSRF token; sessions expire
when the server restarts. Browser privacy settings or extensions may also
suppress the Origin; check them privately or try another approved browser. Do
not allow `null` Origins or disable the Origin or CSRF checks. A 403 on a read
can indicate an identity or backend Host mismatch; a 403 on a state change can also indicate an Origin or CSRF
mismatch. Do not print, copy, or share identity headers, credentials, or private
configuration while troubleshooting. Never use a forwarded Host header to
bypass these checks.

## Isolated synthetic fork practice

This separate invocation requires independent release and operator qualification.
It grants no route, installation or operating permission. Leave the ordinary
service running. Use a clean environment without its configuration, credentials,
`CHESS_*` or `LICHESS_*`. Keep all real values, seals and records private.

For the existing HTTPS invocation only, the operator supplies
`chess_coach.practice_server` one positional JSON array
on private standard input. The six strings in order are the canonical absolute
project, installed commit, allowed proxy login, single exact private HTTPS origin,
phase and independent cold seal. The only phases are `verification` and
`exercise`. Use the same approved private proxy origin for both. The normal
port is forbidden. Only the operator may establish the actual host, port and
private-only reachability. The server has no TCP listener or browser selector.
An invented example origin for tests is `https://coach.invalid:9443`.

For sealed local practice only, the private wrapper uses the context manager
`chess_coach.practice_loopback.application(project, commit, origin, phase, expected, proof)`.
It yields the real app and bound Unix listener for one single-threaded server.
Use a distinct high port per phase, fixed before qualification. An invented
origin is `http://127.0.0.1:49171`. The local seal prepends `loopback-v1`
to the HTTPS field list and replaces the login with `fixture_operator`.
Generate a separate proof per phase from 32 fresh random bytes encoded as
64 lowercase hex characters. Keep it in memory outside the seal.

Only the paired bridge supplies `X-Practice-Channel`, exact numeric Host
including port and the phase Origin for POST. Reject conflicting read origins.
Construct requests from allowed fields. Discard browser cookies and keep
the signed app cookie in a private per-phase jar. Reject client channel,
identity and forwarding fields. Never log requests or send the proof or app
cookie to the browser. A link alone grants no access. Independently qualify
pairing, isolation, release, engine and bounded shutdown before use.

Both invocations require a private, single-link mode 0600 `.runtime/practice.sock.lock`.
Leave `.runtime/practice.sock` absent. Contention, drift or any leftover
endpoint stops admission. Keep the private runtime and its contents under
exclusive operator control. Only the socket bound by this invocation can be
removed on orderly shutdown. Stop for separate inspection after an interruption.

Qualify two independent clean native schema 42 rollback stores under
`.runtime/synthetic-verification` and `.runtime/synthetic-exercise`. Each
root contains only `.runtime` with empty `planning` and `data/fork.sqlite`
(mode 0600, no companions). Use owned private directories and the qualified
invented learner, corpus and fork evidence. Preserve the sealed release.
There is no migration, creation of missing inputs or copying of review history.
Qualify each file's full bytes and path identities before either phase starts.

Use a fresh browser profile with no cookies for each phase. Cookies can travel
between ports. Discard the context after use. Stop admission, drain connections,
destroy the jar and channel and reap the old process before changing phases.
Check socket cleanup and receipts. Keep the literal backend Host, exact POST Origin
and CSRF checks. Reject mixed, stale or invalid sessions. In **Synthetic practice**,
check the same scheduled fork through Daily and Library, finish any queued
verification and inspect both receipts and their source evidence. Stop and
drain verification before the separate cold exercise invocation. Confirm the
untouched exercise seal, a fresh first offer and preserved reviewer receipts.
Routing, expiry and cleanup authorization remain separate.

## Health, backup, upgrade, and rollback

Use `systemctl --user status chess-coach-web.service
chess-coach-worker.timer chess-coach-retry.timer` and the browser status page to inspect recent
processing, failures, and any server-requested retry deadline. Worker runs are
bounded; the retry timer checks persisted deadlines every 10 seconds and synchronizes only when one is due. It also processes a small local batch of pending owned mate-in-one verifications without contacting Lichess. Synchronization is serialized across both services, and the timer does not immediately restart a failed
run. Logs remain private and project-local. Analysis temporarily spools engine output fields to a private file beside the database and closes it on completion or failure; allow disk space for this bounded-memory staging. Stop the timer, any already-running worker, and the browser; then verify
each is inactive before backup, upgrade, or rollback:

```sh
systemctl --user stop chess-coach-worker.timer chess-coach-worker.service chess-coach-retry.timer chess-coach-retry.service chess-coach-web.service
for unit in chess-coach-worker.timer chess-coach-worker.service chess-coach-retry.timer chess-coach-retry.service chess-coach-web.service; do
  if systemctl --user is-active --quiet "$unit"; then
    printf 'Still active: %s\n' "$unit"
    exit 1
  fi
done
```

Stopping the timer alone does not stop a running oneshot worker. Do not
remove data.

Scheduled worker, retry, recovery, and automatic course-export project
allocation checks use an 11 GiB ceiling. Worker and retry reserve 256 MiB
of working space and 64 MiB of operating space; course export retains its
8 MiB reserve. Host free-space checks also apply. These checks do not reserve
disk space or enforce a filesystem quota.
A higher temporary ceiling for a named maintenance operation requires
separate explicit authorization.

Before an upgrade, stop and verify all five units as above, run `backup-db` to a new path under
`.runtime/backups`, and `restore-db` that backup to a separate new path
under `.runtime/data`; both require `--project-root "$PWD"`. The commands
verify integrity and foreign keys and refuse existing destinations and SQLite
companions. Keep exclusive control of the destination directory. Compare
representative game, provenance, review, training, and schedule records in the
restored database. Copying only a WAL database's main file is insufficient.

A separate composite gzip route is available for a standalone DELETE-journal
database when its preflight allows it. After stopping and verifying the same
five units, choose new project-local destinations for the compressed backup and
the separate restored SQLite file:

```sh
release="$PWD/.runtime/releases/<reviewed-sha>/venv/bin/python"
"$release" -I -B -m chess_coach.cli backup-gzip-verify SOURCE ARCHIVE.sqlite.gz RESTORED.sqlite --project-root "$PWD" --check-only
"$release" -I -B -m chess_coach.cli backup-gzip-verify SOURCE ARCHIVE.sqlite.gz RESTORED.sqlite --project-root "$PWD"
```

The estimate is `conditional`, not a promise that compression will fit. It
reserves the full separate restore, a 64 MiB streaming working allowance and a
separate 64 MiB operating reserve; the command refuses to exceed its
compressed-output allowance. SQLite verification requires effective in-memory
temporary storage; its memory usage is not capped by that disk allowance. Stop
other project writers while this runs because the project limit is not an
enforced filesystem quota. The command rejects WAL mode and SQLite companions; use the
ordinary native backup for WAL databases. It holds the original read snapshot
through compression, separate restoration, integrity and foreign-key checks,
and the existing typed schema and row comparison. It publishes the archive,
restored file and `ARCHIVE.sqlite.gz.manifest.json` without overwriting; an
archive without its matching manifest is incomplete, not a verified backup.
The archive and restored file must share a filesystem. Keep both verified
artifacts and compare representative records as above. This route does not
itself free storage or establish that a production-sized run fits. Measure real
peak and runtime only after maintenance is authorized and sufficient capacity is
established.

To restore a retained gzip archive later, keep its adjacent `.manifest.json`
file and choose another new project-local database path:

```sh
"$release" -I -B -m chess_coach.cli restore-gzip ARCHIVE.sqlite.gz NEW_RESTORED.sqlite --project-root "$PWD" --check-only
"$release" -I -B -m chess_coach.cli restore-gzip ARCHIVE.sqlite.gz NEW_RESTORED.sqlite --project-root "$PWD"
```

This does not need the original database. It checks manifest version and sizes,
archive and restored hashes, SQLite metadata, integrity and foreign keys before
publishing the new file. The typed comparison to the original was performed
when the archive was created; the later restore does not repeat that comparison.
Hashes detect corruption, not a malicious replacement of both archive and
manifest. Stop project writers and keep exclusive control of the destination
while restoring, since capacity checks are not a filesystem quota.

The explicit Zstandard route has the same pinned-snapshot, separate-restore,
integrity, foreign-key and typed-row fidelity requirements:

```sh
"$release" -I -B -m chess_coach.cli backup-zstd-verify SOURCE ARCHIVE.sqlite.zst RESTORED.sqlite --project-root "$PWD" --check-only
"$release" -I -B -m chess_coach.cli backup-zstd-verify SOURCE ARCHIVE.sqlite.zst RESTORED.sqlite --project-root "$PWD"
"$release" -I -B -m chess_coach.cli restore-zstd ARCHIVE.sqlite.zst NEW_RESTORED.sqlite --project-root "$PWD" --check-only
"$release" -I -B -m chess_coach.cli restore-zstd ARCHIVE.sqlite.zst NEW_RESTORED.sqlite --project-root "$PWD"
```

It uses the installed `/usr/bin/zstd` and `/usr/bin/prlimit`: level 6,
single-threaded, a 2-MiB encoder window, frame checksum, 8-MiB decoder-window
limit and a 48-MiB codec process address-space limit. The recovery deadline
bounds the process lifetime. The distinct Zstandard manifest records the codec
version and policy, exact sizes and hashes, and completed verification flags.
Restore requires a complete, single checksummed frame, verifies the archive
and raw bytes, then checks the separate SQLite file before non-overwriting
publication. It does not need the original database. A missing manifest,
partial frame, unsupported codec policy, or failed verification is not a
backup. Keep previous verified archives until a replacement and its separate
restore have both been verified.

The reported compressed-size allowance is conditional: actual compression may
not fit, and it does not reserve migration-index, journal or other upgrade
work. Measure current allocated space and filesystem availability immediately
before an authorized run, stop other project writers, and preserve the normal
operating reserve. Neither a sizing estimate nor a successful compressed
backup establishes that the subsequent native migration fits.

### Explicit offline archive-pair recovery

This separate offline mode unlinks its source. Before live use, obtain explicit
agreement on every project-local path, stopping and verifying the five services
above, the source unlink, and the specific offline exceptions to the normal
source-pinning and no-primary-replacement rules. The command-line acknowledgment
does not grant that permission. Keep the ordinary backup instructions as the
default. Do not run this mode against an active database.

After the approved maintenance and path checks, with all project writers
stopped, use a reviewed release and four distinct new paths on the same
filesystem. `SOURCE` must be a healthy, standalone DELETE-mode SQLite file.

```sh
"$release" -I -B -m chess_coach.cli offline-gzip-pair SOURCE ARCHIVE_A.gz ARCHIVE_B.gz RESTORED.sqlite --project-root "$PWD" --acknowledge-source-unlink
```

The command makes two independently written gzip archives, each limited to
900,000,000 bytes of logical and allocated space. It closes the source SQLite
and raw handles, obtains a Linux write lease on one raw descriptor, and compares
both complete decoded archives with that source before unlinking. A pending or
lost lease, source change, or insufficient projected space stops before unlink.
It then fsyncs the source directory and closes the source descriptor before
measuring actual space. It restores A to a distinct file, compares the complete
bytes against independently decoded B, and checks SQLite integrity and foreign
keys. It retains both archives and `ARCHIVE_A.gz.pair.json`; the metadata records
the observed physical comparison, not a typed-row comparison.

Space estimates are not a filesystem quota. The operator requires stopped
writers, checks actual project allocation and free space during each phase, and
reserves working and operating space. Compression is unknown: a refusal leaves
the source in place before unlink. The source can already be unlinked when a
later filesystem, timeout or restore failure occurs. The explicit operation has
a 3,600-second bound; it does not establish that a current-sized database will
finish within it or fit. On handled failures, the command removes its own
unpublished temporary files. Preserve the published archives and metadata;
do not assume automatic rollback. An abrupt process kill may leave temporary
files that require inspection before manual recovery.

If the error reports that the source was unlinked, retain the pair and metadata,
keep writers stopped, and choose a different approved new project-local path.
After checking current capacity, recover with the same byte and SQLite checks:

```sh
"$release" -I -B -m chess_coach.cli restore-offline-gzip-pair ARCHIVE_A.gz ARCHIVE_B.gz ARCHIVE_A.gz.pair.json RECOVERED.sqlite --project-root "$PWD"
```

This manual recovery never removes either archive or replaces an existing file.
The pair metadata and hashes detect accidental corruption; they do not
authenticate an adversarial replacement of both metadata and archives. A
completed generated rehearsal does not establish the live database, upgrade,
rollback or private acceptance gates.

For a coordinated read-only inventory of a project-contained schema-32 source,
without initializing or migrating it, use the dedicated process:

~~~sh
"$release" -I -B -m chess_coach.native_upgrade_check SOURCE --project-root "$PWD"
~~~

To revalidate a retained current archive and its separate restore against the
pinned source, add `--archive ARCHIVE --restored RESTORED --codec gzip` (or
`--codec zstd`). This may scan the complete source and recovery files within its
deadline; coordinate it with other database work. The command checks the pinned
SQLite build, supported layout, bounded complete index-key counts and retained
recovery fidelity. It returns only aggregate metadata, applies process and
SQLite memory limits, and reports unknown when a check is unavailable. Its
status is always unknown for migration admission: it does not establish a
journal or filesystem allocation bound, reserve space, verify all maintenance
preconditions, or authorize an upgrade. A separate reviewed operator and a
fresh verified recovery remain required.

For the distinct full restore from an explicitly authorized offline gzip pair,
the same read-only preflight can compare both retained archives against the
current source while it is pinned, without creating another raw copy:

~~~sh
"$release" -I -B -m chess_coach.native_upgrade_check SOURCE --project-root "$PWD" \
  --pair-a ARCHIVE_A.gz --pair-b ARCHIVE_B.gz --pair-metadata ARCHIVE_A.gz.pair.json
~~~

All three pair options are required together and cannot be mixed with the
ordinary archive and restore inputs. Pair mode has a 3,600-second limit. A
`physical_pair_current` result confirms only that both complete streams match
the current healthy pinned source; it does not establish that a historical
restore actually occurred. Retain the actual separate-restore operator receipt
for that event. Migration fit, fallback and activation remain unverified.

For a conditional page ceiling after a completed, separately attested offline
pair restore, the read-only admission command can additionally check the current
pair, the restored file, the reviewed application migration sources, filesystem
allocation and memory headroom:

~~~sh
"$release" -I -B -m chess_coach.native_upgrade_admit SOURCE --project-root "$PWD" \
  --pair-a ARCHIVE_A.gz --pair-b ARCHIVE_B.gz --pair-metadata ARCHIVE_A.gz.pair.json \
  --restore-receipt RECEIPT.json --receipt-sha256 REVIEWED_RECEIPT_SHA256 \
  --consent-sha256 REVIEWED_CONSENT_SHA256 --application-commit APPLICATION_COMMIT \
  --allocation-witness FSYNCED_4K_FILE --witness-fsynced
~~~

The receipt must be the root-attested event recording the successful complete
restore and its collected process, restored-file identity, metadata and log
hashes, and the reviewed consent packet hash. The witness is an existing
project-contained, fully written and fsynced 4 KiB regular file on the source
filesystem. The explicit flag attests that prior fsync; extent and allocation
checks do not prove it. This command scans the complete retained archives and
source, with a 3,600-second deadline. It remains read-only and reports
`conditional` only when all supported checks pass; otherwise it reports
`unknown`. The ceiling assumes a single quiescent writer, an initialized dense
source, memory-only temporary storage, disabled cache spill, and the recognized
SQLite and ext4 allocation models. It is not a prediction that the index will
fit, a migration, or authority to activate a release. A later writer must repeat
the checks on its own pinned connection, enforce and read back the page cap and
writer settings, and obtain the separately reviewed maintenance, recovery,
fallback, and activation approvals.

After separate approval of the exact offline maintenance window, current
recovery, layout, and source identities, the bounded writer can run once:

~~~sh
"$tool" -I -B -m chess_coach.native_upgrade_operator SOURCE --project-root "$PWD" \
  --pair-a ARCHIVE_A.gz --pair-b ARCHIVE_B.gz --pair-metadata ARCHIVE_A.gz.pair.json \
  --restore-receipt RECEIPT.json --receipt-sha256 REVIEWED_RECEIPT_SHA256 \
  --consent-sha256 REVIEWED_CONSENT_SHA256 --application-commit APPLICATION_COMMIT \
  --tool-commit TOOL_COMMIT --allocation-witness FSYNCED_4K_FILE --witness-fsynced \
  --acknowledge-offline-maintenance
~~~

This is a write operation. It repeats admission on its own pinned SQLite
connection and retains its raw descriptor until SQLite closes. The process
requires normal DELETE journaling and FULL synchronization, memory-only SQLite
temporary storage, disabled cache spill, a reviewed tool release, and a
byte-identical application migration closure. The computed ceiling is enforced
on the same connection before the unchanged initializer. An optional
`--max-page-count N` may choose a lower admitted ceiling, but never one below
the existing page count. Root must supervise the whole process under the
reviewed external time and storage bounds: the initializer itself has no
injected progress callback and may not stop at the internal deadline.

A `verified` result confirms the completed schema-42 upgrade and health checks;
it does not authorize activation or replace the separate live acceptance and
fallback gates. A `rolled_back` result requires independent schema-32, health,
and complete archive-to-source comparison after a recognized SQLite FULL,
NOMEM, or interruption. An uncertain I/O, timeout, failed rollback, or
post-commit check yields an indeterminate result: keep the archives, metadata,
and any journal SQLite leaves, and do not retry or claim automatic recovery.

To estimate a future analysis-history compaction without changing the database,
use the read-only planner against a project-contained file:

~~~sh
"$release" -I -B -m chess_coach.cli plan-analysis-history SOURCE --project-root "$PWD"
~~~

The report measures the analysis table, its indexes and relevant provenance
tables. It scans every run within explicit row, byte, distinct-profile and time
limits using the shared-profile writer's canonical identity and collision rule.
The older 1,024-row sample remains informational; it is never extrapolated.
A limit, conflicting identity, mismatched row count, changed view, or unsupported
layout leaves the inventory incomplete and capacity unknown. Schema 32 cannot
be marked native-ready, even when its conditional sizing succeeds.

The supported bound covers UTF-8, 4 KiB pages without reserved bytes or
auto-vacuum, the recognized rowid tables and either no analysis index or one
ordinary index on engine. For each tree it allows one leaf per record, at most
one interior page per leaf, a root, plus overflow and a separate balance
allowance. SQLite's [file format](https://www.sqlite.org/fileformat2.html)
describes interior fanout, record payload and overflow pages; its
[B-tree implementation](https://www3.sqlite.org/matrix/ev/src/btree.html)
documents the five-page sibling balance bound. A 34-level allowance covers the
32-bit page-number space. The original and replacement run trees can coexist;
all existing links plus one new link per run and every distinct stored or
observed profile are included. Temporary schema duplication and rebalancing are
budgeted separately. Fixed record allowances cover SQLite's varint
headers and integer fields; measured UTF-8 bytes cover variable fields.

The supported engine-index rebuild requires memory-only SQLite temporary
storage and a bounded index input. The original per-page rollback-journal
allowance also includes any supported SQLite statistics tables, because a table
drop can remove statistics for the rebuilt table; the working and operating
allowances remain unchanged. Reusable SQLite pages are
not filesystem truncation; their future maximum and independent compressed
backup size are unknown. The reported standalone restore size is not included
in the conversion allowance. No whole-database VACUUM is performed, and
estimates do not reserve space against other writers.

The conversion implementation currently accepts a fully synchronous SQLite
connection in rollback-journal DELETE mode; it rejects unsupported write
triggers. It has no production command. Before a later explicitly authorized
invocation, independently complete native #703
acceptance, verify a separate backup and restore, stop all project writers,
and approve a fresh capacity preflight. An interruption before commit rolls back;
older code that cannot read compact profiles requires the verified restore.
The planner and synthetic conversion tests do not establish those prerequisites.

For a release explicitly reviewed for schema-32 compatibility, an operator may
select CHESS_SCHEMA_COMPAT=32 for the configured service database. This mode
does not migrate the database, enable compact storage, or replace the backup and
separate-restore requirement above. With all five units stopped and verified
inactive, prepare the exact installed release's private attestation using the
existing project environment:

~~~sh
set -a
. .runtime/config.env
set +a
export CHESS_SCHEMA_COMPAT=32
release="$PWD/.runtime/releases/REVIEWED_COMMIT"
"$release/venv/bin/python" -m chess_coach.ops_schema_compat
~~~

Here release is the absolute path of the selected sealed release under this
project's .runtime/releases; it must match the release that will run all
services. The bounded preflight checks the schema and inline row formats and
writes one owner-only attestation under .runtime/planning. It refuses if the
database changes during the scan, exceeds the deadline, has newer objects or
compact rows, or does not match that release and database. Re-run it for a
different release or database. Supply the explicit mode to each reviewed
service environment; do not enable it for other databases. Opening and browser
reads create connection-local memory views, not persistent schema objects.
Removing the mode while still running new code on schema 32 would resume normal
migration behavior; stop the units and return to the prior release first.

Prepare and review new exact-SHA units before changing any links; require
authorization for external links and manager updates. Keep the old release,
units, database, and backup. If older code cannot safely read a newer schema,
restore the prior verified backup to a *new* database path and update private
`CHESS_DB` for both services. Never overwrite the original to force rollback.
Schema 33 leaves the `analysis_runs` table shape and inline provenance intact
while compact storage is disabled. A header reset alone is not a general rollback
procedure: it is only potentially compatible when compact writes are off and no
run-to-provenance bindings exist. Once any binding exists, older code cannot read
those compact rows without verified materialization. Keep compact writes disabled
until a separately reviewed downgrade procedure is available; follow the backup
and restore procedure above for deployment and rollback.
After authorization, relink the previously reviewed units, reload and restart,
and verify browser status and logs.

Perform end-to-end acceptance on a backup-derived separate database with an
explicitly labelled release-smoke review actor. Do not review production
evidence or invent candidate evidence or mastery to make the test pass;
insufficient evidence is a valid result.

### Synthetic native-pair compatibility

The reviewed primary `7b488e90a820ea15e1d8e129c2d5caf2a457f72e` and fallback
`fa863c7d566ad5f6740f65efcac663753600e35b` were exercised in fresh,
unpatched candidate processes against one anonymous native schema-41 fixture.
The sequence checked completed records and active-session continuation through
primary, fallback, and primary again. It checked the six supported learning
families, typed history and permitted changes, accepted-time and FSRS lineage,
due order, same-prompt conflicts, and idempotent replay. Ordinary and
opening-linked launches used actual issued forms and created their expected
enrollments; the opening experiment remained ungraded.

The fallback refused the newer primary cursor; the primary resumed a genuine
fallback-issued older cursor. The fallback accepted its supported opening form.
Wrong-owner, expired-window, and stale or unavailable source checks refused
without unintended typed writes. The source was restored
after the controlled currentness fault. A real expired window was tested
separately from the automated clock-controlled test for expiry during the final
source check; the latter is not evidence of a real-time crossing.

These observations apply only to the exact candidates, sealed dependencies,
fixture and accounted state transitions in the retained private evidence.
Independent review and a complete receipt are required before accepting a
qualification. A different candidate, runtime or fixture, or an unaccounted
source or state change, requires fresh qualification. Synthetic compatibility
does not establish a native upgrade, a production rollback, or private learner
acceptance. The separate backup and restore, capacity, quiescence and
schema-32-to-41 requirements above remain in force.

### Official puzzle snapshots

Install the `zstd` executable on the host. The following operator-only command
streams the official [Lichess puzzle export](https://database.lichess.org/#puzzles)
without credentials. Choose a unique version and set byte, disk reserve, and
time budgets from available capacity; the values below are examples, not a
claim about the current archive size:

```sh
chess-coach acquire-puzzles --project-root "$CHESS_PROJECT_ROOT" --version snapshot-2026-01 \
  --max-archive-bytes 10000000000 --max-csv-bytes 50000000000 \
  --reserve-bytes 10000000000 --seconds 7200 --connect-timeout 10 --read-timeout 30
chess-coach acquisition-status --project-root "$CHESS_PROJECT_ROOT"
```

Progress also appears on the authenticated browser status page; the browser
never starts a download. The command stops on provider backoff, honoring
`Retry-After` (at least one minute), and can be run again with the same version.
Snapshot paths reject existing symlink components to keep reads and writes
inside the selected project. Partial transfers resume only after matching a
strong ETag, exact range and length, and a locally checked partial hash. Without a strong ETag, or after a
mismatching response, the next attempt starts in a new directory. Failed and
partial files remain in the project; ready versions are never overwritten.
The transfer timeout is checked between reads, with each read bounded by the
configured read timeout. Decoding is bounded by the same overall time, decoded
size and disk reserve. It requires successful zstd EOF and valid UTF-8.

The ready `puzzle-snapshots/VERSION/manifest.json` identifies the immutable
CSV, archive and their byte counts and SHA-256 digests. Those hashes are
locally computed, not publisher-authenticated. Archive offsets are not CSV
record offsets; the staging command performs its own decoded-record
checkpoints.

### Stage a downloaded puzzle snapshot

Use a reviewed release and an isolated validation database before touching the
service database. Read `csv_path`, `version`, `csv_sha256`, `archive_sha256`,
and `source_url` from the ready manifest; pass them as `CSV`, `VERSION`,
`CSV_SHA256`, `ARCHIVE_SHA256`, and `SOURCE_URL` respectively. The archive
hash identifies the downloaded source, while the importer verifies the decoded
CSV hash; neither is an independently published checksum. Choose a database
and all output, backups, caches and temporary directories inside the selected
project. Do not overwrite a version or an existing backup.

```sh
chess-coach --db "$VALIDATION_DB" stage-puzzles "$CSV" --project-root "$CHESS_PROJECT_ROOT" \
  --version "$VERSION" --csv-sha256 "$CSV_SHA256" --archive-sha256 "$ARCHIVE_SHA256" \
  --source-url "$SOURCE_URL" --selection-manifest "$SELECTION_MANIFEST" \
  --max-rows 20000 --batch-size 50 \
  --min-free-bytes 16106127360 --enable-wal
chess-coach --db "$VALIDATION_DB" corpus-status
```

The row limit applies to each invocation. Inspect the reported state and
counts, including quarantined records and errors, before proceeding; a
`staging` version is intentionally unavailable for practice. Repeating the
same arguments resumes from a committed decoded-record checkpoint and hashes
the whole CSV again. Only after budgeting storage and runtime for the entire
source should the operator use `--max-rows 0` to process to EOF. Publication
occurs after the entire file is rechecked and reconciled. Do not call a
partially staged file a ready library. A derived subset needs a separate
version and a manifest recording its selection, count, its own hash, and both
parent hashes; its label must say that it is a subset. Pass the validated
selection JSON with `--selection-manifest` on every invocation, including
resumes. The selection is an operator declaration bound to the derived CSV
and archive identities; the importer does not independently reconstruct the
prefix from the parent CSV. The recorded selected count must match accepted
plus quarantined records before publication. Existing imports without selection
metadata remain unknown, not assumed to be full snapshots. For a full source
with no selection manifest, omit that option. For a prefix, the JSON fields are
`policy` (`source_order_prefix`), `fullsource_count`, `selected_count`,
`parent_csv_sha256`, `parent_archive_sha256`, `derived_csv_sha256`, and
`representative` (`false`). Hashes must be lowercase SHA-256; the selected
count cannot exceed the source count.

Test backup and restore to new project-local paths with `backup-db` and
`restore-db`, then verify old unfinished sessions and references on the
restored copy. Check query plans and measured resource use on the actual
snapshot. Before activating a production corpus, back up the service database,
finish and verify publication, and check the authenticated library and practice
flows on the reviewed release. Measure browser responsiveness during import
on the actual deployment; isolated database timings do not establish an HTTP
latency budget. Preserve old corpus versions and the rollback backup.

### Measured initial subset

The prepared October 2026 source snapshot contains 6,157,341 CSV records;
the archive is 307,234,795 bytes and the decoded CSV is 1,139,783,132 bytes.
The initial library is deliberately capped at the first 100,000 source-order
records. This prefix is not random or representative. Its derived CSV is
18,608,905 bytes, has a separate SHA-256 and manifest linking the parent CSV
and archive hashes, and remains separate from the unchanged full snapshot.
The isolated import accepted 100,000 and quarantined zero. It contains 73
themes, including 12,818 forks, 5,998 pins, 13,245 mate-in-two and 50,229
endgame tags. Rating counts were 22,628 below 1000, 32,830 at 1000–1499,
25,832 at 1500–1999, and 18,710 at 2000 or above. Tags describe content;
they do not establish skill evidence.

On Hermes, using 50-row transactions and a 15 GiB free-space reserve, this
isolated run took 355.57 seconds including a checkpoint backup, restore and
resume. The 2,000 batch operations measured 324.73 ms p95 and 5,509.01 ms
max. This duration may include waiting for SQLite locks and is not a direct measurement of lock
hold time; the smaller batch does not guarantee a shorter maximum delay.
The restored copy preserved an unfinished synthetic legacy session. Four
indexed theme/rating keyset probes measured 0.55–6.45 ms p95 over 100
queries each; the query plan used the covering theme index and puzzle key.
The ready database was 101,212,160 bytes after a passive checkpoint, with
5,228,312 WAL bytes before the checkpoint; the checkpoint reported no busy
readers and two frames checkpointed. These are isolated measurements, not
production HTTP or lock-latency guarantees.

The full snapshot is retained for later expansion. Before importing a larger
selection, record its deterministic selection and source hashes, measure its
storage and latency under the actual service workload, and use a new version.
Keep the 15 GiB reserve and old versions until recovery and historical
references have been verified.

### Observed production activation

The reviewed d711 release was activated with schema 20 and the ready
`lichess-20261002-first100000` source-order subset. The prior corpus and
35 existing tables were preserved. Verified backup and restore retained the
selection provenance. An authenticated plan and practice flow was checked,
and synthetic graded practice plus an unfinished legacy session were verified
on a restored copy; no production training writes were made for that test.

The live import took 503.85 seconds with 100,000 accepted records. During the
run, 757 authenticated library requests returned HTTP 200, with 307.87 ms p95
and 987.21 ms maximum observed latency. One connection was refused without a
timing measurement; its cause was not established. Twenty subsequent
readiness requests returned HTTP 200 and a missing identity was denied. An
external private HTTPS plan request also returned HTTP 200.

Measured transaction lock hold, from successful `BEGIN` acquisition through
commit, was 372.916 ms p95 and 3,129.248 ms maximum. An independent empty
writer measured acquisition waits of 229.656 ms p95 and 743.811 ms maximum.
Indexed production theme/rating queries measured 1.551–2.334 ms p95. A passive
checkpoint reported zero busy and 333 of 333 frames checkpointed; free space
remained above the 15 GiB reserve. These observations are not latency or
availability guarantees. The original source snapshot remained unchanged,
conflicting identities and corrupted snapshots were rejected, and staged rows
remained unavailable.

The retained full source can support later expansion. Related retrieval,
unified playable own-game and canonical sessions, and broader alternative
handling remain required in [#142](https://github.com/pavelkrotkov/chess-knowledge-coach/issues/142),
[#140](https://github.com/pavelkrotkov/chess-knowledge-coach/issues/140), and
[#144](https://github.com/pavelkrotkov/chess-knowledge-coach/issues/144).
Source tags describe material and do not establish mastery.

### Exact-runtime validation on GitHub

After the manual **Exact runtime validation** workflow exists on the default
branch, dispatch it with a full lowercase 40-character commit SHA. The commit
must contain `package-lock.json` and `scripts/js-quality.cjs`. The workflow
checks out that exact commit, verifies the pinned Python 3.12.13 executable and
Node 22.23.2, installs its locked dependencies, and runs the full suite with
a maximum of 200 collected cases and an informational coverage report. It
installs Stockfish from the runner's Ubuntu repository, reports its package
version and binary hash, and requires five native engine cases to run without
skips. This hosted run uses
public source and synthetic tests; its engine may differ from Hermes and it
does not replace private deployment or performance checks.

## Private tactical course export

To revalidate a saved `local-tactical-course-v1` preview and prepare a separate,
owner-read-only candidate, use the reviewed release and existing private environment:

```sh
release="$PWD/.runtime/releases/<reviewed-sha>/venv/bin/python"
"$release" -I -B -m chess_coach.ops_tactical_export --project-root "$PWD" \
  --preview "$PWD/.runtime/planning/<saved-preview>.json" \
  --preview-sha256 "<preview-sha256>" \
  --output "$PWD/.runtime/planning/<new-export>.json"
```

The supplied hash must match the preview envelope and its contents. The command
rechecks owned sources and included related chapters under a shared deadline, opens
the database read-only, and refuses an existing output. It retains provisional preview
ranking and coverage without reranking them. This export is a local candidate; the
existing fixed proof-of-concept Study publisher does not accept it. The opt-in
course preview and export each have a 60-second total budget and two-second
individual work limits; an interrupted familiarity scan is deferred, not a
completed search with no match. Each run checks for source changes before reuse.

To publish an explicitly reviewed tactical export as a separate private Study, use
its exact export hash and an owner-only file under the project planning directory.
The directory must be owned by the current user and accessible only to that user
(mode `0700`); publication fails before contacting Lichess otherwise:

```sh
timeout --signal=TERM 100s "$release" -I -B -m chess_coach.ops_tactical_study_publish --project-root "$PWD" \
  --export "$PWD/.runtime/planning/<reviewed-export>.json" \
  --export-sha256 "<export-sha256>"
```

The command revalidates the selected export and source lineage, uses the shared
Study and synchronization locks and provider cooldown, and retains a separate
version-specific intent. It checks owner, privacy and restrictions, then verifies
the ordered chapters, mainlines, comments, orientations and modes. A separate
anonymous request with no bearer token or cookies must be denied before the
private receipt is complete. The initial empty chapter and previous Study remain
untouched. Ambiguous writes remain pending and require a unique content match to
resume; do not remove or bypass the intent. Definite authentication, permission or
rate-limit denials can be retried after the underlying issue or cooldown is resolved.
The command prints only a generic status for a single Study; a verified course link
appears separately in private coaching. For a multi-part parent, inspect the qualified
layout and choose one exact part using the displayed hashes:

```sh
"$release" -I -B -m chess_coach.ops_tactical_study_publish --project-root "$PWD" \
  --export "$PWD/.runtime/planning/<reviewed-export>.json" \
  --export-sha256 "<export-sha256>" --list-parts

timeout --signal=TERM 100s "$release" -I -B -m chess_coach.ops_tactical_study_publish \
  --project-root "$PWD" --export "$PWD/.runtime/planning/<reviewed-export>.json" \
  --export-sha256 "<export-sha256>" --part <number> <part-sha256> <manifest-sha256>
```

The selection is rederived from the entire qualified parent, and each part has its
own private intent and verified link. Output marks the parent incomplete; publishing
one part does not establish delivery of the others. Keep each intent for reconciliation.
Exposure records retain the parent hash and original chapter index. Source qualification
is repeated at the existing write guards under the same 60-second deadline; a timeout
or changed source stops delivery and may require reconciliation. A synthetic reduced-cap
workflow exercises the mechanism, but does not establish large-course or real-account
delivery. The private course page can request one selected part or all parts;
the existing worker advances one missing part per turn and retains verified links
through interrupted or uncertain writes. Completion requires the exact ordered part
receipts and a currently qualified parent. Where the existing offer check cannot
fully qualify a parent, links remain historical and parent completion is unknown.
Deployment and real-account multipart acceptance remain separate gates.

The 60-second source freshness budget is checked before each provider request. The outer deadline bounds the operator action; if it interrupts
a request, treat the outcome as ambiguous and retain the intent for reconciliation.

## Private coaching Study

Prepare and inspect the owner-only course artifact before publication. Use the reviewed
release Python and the existing private environment. Both commands take absolute paths
under the project's `.runtime/planning` directory:

```sh
release="$PWD/.runtime/releases/<reviewed-sha>/venv/bin/python"
"$release" -I -B -m chess_coach.ops_course_preview --project-root "$PWD" \
  --preview "$PWD/.runtime/planning/<saved-preview>.json" \
  --output "$PWD/.runtime/planning/<new-course>.json"
"$release" -I -B -m chess_coach.ops_study_publish --project-root "$PWD" \
  --preview "$PWD/.runtime/planning/<saved-preview>.json" \
  --course "$PWD/.runtime/planning/<new-course>.json"
```

The preview opens the source database read-only and does not initialize it. Publication
requires reviewed course and release gates; it uses the existing synchronization lock,
checks the learner's authenticated account and the destination's ownership, privacy and
restrictions, and records one durable intent before any write. It verifies the exported
moves, comments, orientation and concealed chapter modes. The provider's first empty
chapter remains in place. A pending ambiguous result is reconciled against the unique
marker and exported content; never remove the intent or retry elsewhere to bypass an
unresolved outcome. The verified link appears in the private coaching view.

The authenticated Study view can return 404 for non-notable Studies if it treats a
client as a crawler. The publisher identifies itself with a Mozilla-compatible
ChessCoach user agent, as checked against the provider's Study controller. Any missing
privacy or chapter metadata still stops publication. Study activity is not imported as
a local practice attempt or mastery event.

## Offline opening reference sample

An operator can prepare one indexed sample from the pinned September 2026
Lichess broadcast archive under the private `.runtime/planning` directory:

```sh
"$release" -I -B -m chess_coach.ops_opening_reference_import --project-root "$PWD"
```

The source file must be named `opening-reference-source-2026-09.pgn.zst` and
match the pinned source bytes and SHA-256. The archive is published by Lichess
under CC BY-SA 4.0; the index retains attribution and source metadata. The
import stops at 32 MB decoded, 5,000 records, or 1,000 unique completed legal
standard games, and indexes the first 40 plies. It reports exclusions, duplicates,
missing context and truncation. The new index is exclusive and never replaces an
existing one. The private opening decision view can show up to three exact
position matches without decoding or replaying reference games on a request.
This convenience sample does not establish popularity, soundness, or fit.

## Explicit opening comparison

An operator can compare one displayed catalog alternative with the played move
from a current owned opening decision. The command uses one bounded search and
writes a new owner-only file directly in the private planning directory. It
never overwrites a previous result. Use the game and decision selected in the
private opening view; the alternative must be one of that view's catalog moves.

```sh
"$release" -I -B -m chess_coach.ops_opening_measure --project-root "$PWD" \
  --game-id "$game_id" --position-id "$position_id" \
  --alternative "$catalog_uci" --output "$PWD/.runtime/planning/opening-comparison.json"
```

The saved measurement binds the exact source history, pinned graph, engine binary
and configuration as checked at publication. Version 2 uses one unrestricted
MultiPV search covering every legal root at the same complete depth, with exact
side-to-move centipawn scores and legal, history-checked PV prefixes. It requests
180,000 nodes and 1.35 seconds, then admits results only when all reported work
stays within 200,000 nodes and 1.5 seconds; the worker's total deadline is 25
seconds. Missing capability, work, complete ranks, depth or safe lines leaves
the result unavailable. The alternative must be within 50 cp of both the played
move and the best measured root for the worked experiment. These are bounded
engine estimates, not proof of opening soundness, personal fit, or a learner
weakness. Earlier version 1 two-root results remain historical comparisons and
do not establish a best-root baseline. This private operator artifact is not
automatically refreshed or surfaced in the browser; that requires the separate
queued workflow.

The private opening view can also queue one selected catalog comparison for the
ordinary worker after higher-priority processing. The queue holds one request at
a time, allows at most three attempts, and retains completed attempt files.
Repeated submissions do not rerun a complete result. The browser rechecks the
source and engine configuration before showing scores; a changed source is stale.
The scheduled worker must use the same default Stockfish path as the request.

## Ordered public opening profiles

After the pinned September 2026 broadcast archive has been staged locally,
build the separate ordered profile index with:

```sh
"$release" -I -B -m chess_coach.ops_opening_profile_import --project-root "$PWD"
```

This bounded local import leaves the existing reference index in place and
refuses to overwrite an existing ordered index. The profile page uses exact
parent-and-move matches from the first 40 plies, at most ten deduplicated public
games, and up to twelve post-move positions per game, starting with the matching move. Named geometry is descriptive
of this convenience sample; no private game data enters the index.

For the optional later-opening opportunity comparison, prepare a separate v3
ordered index from that same pinned archive:

```sh
"$release" -I -B -m chess_coach.ops_opening_fit_context_import --project-root "$PWD"
```

It preserves a time-control header only when the public PGN supplies one. The v2
index is unchanged; if v3 is absent, the comparison uses v2 with its control
coverage unknown. Neither an absent header nor an unsupported control is treated
as a match. The import refuses to overwrite an existing v3 artifact.

An optional separate recent standard-rated CC0 sample can be prepared outside
browser requests after checking project capacity:

```sh
"$release" -I -B -m chess_coach.ops_opening_recent_import acquire --project-root "$PWD"
"$release" -I -B -m chess_coach.ops_opening_recent_import build --project-root "$PWD"
```

Acquisition requests only bytes 0–1048575 from the fixed October 2026 export,
without credentials. It preserves the received prefix and receipt without
replacement; the prefix hash does not verify the whole archive. The bounded
index retains legal complete games, actual nominal control, ratings and known
context, and leaves missing values unknown. It is selected explicitly in the
comparison; broadcast sources and existing course bindings are unchanged.
Respect the retained retry deadline if the provider asks for a delay. The prefix
is a biased convenience sample and a nominal control does not prove actual
thinking time.

To read a source-matched private profile without initializing or changing the
selected database, set the configured `CHESS_DB` and `CHESS_SUBJECT`, then use
the owned game, decision position and catalog alternative:

```sh
"$release" -I -B -m chess_coach.ops_opening_profile --project-root "$PWD" \
  --game-id "$game_id" --position-id "$position_id" --alternative "$uci" --reference recent
```

The command rechecks the owned decision, nominal control and source receipt,
and prints bounded queen-state observations and their limits as JSON. It uses a
read-only database connection; an explicitly selected schema-32 installation
requires the existing compatibility attestation. Omit `--reference recent`
for the unchanged broadcast profile. Recent indexed examples retain source
context and an archive link, but not individual game URLs.

For bounded public knight-fork prevention, first build the separate immutable
full-history index from the already verified recent prefix:

```sh
"$release" -I -B -m chess_coach.ops_opening_recent_import build-full-history --project-root "$PWD"
```

Prepare one window offline, then select the same family and window when reading:

```sh
"$release" -I -B -m chess_coach.ops_opening_profile --project-root "$PWD" \
  --game-id "$game_id" --position-id "$position_id" --alternative "$uci" --reference recent \
  --prepare-public-prevention --fork-window continuation
"$release" -I -B -m chess_coach.ops_opening_profile --project-root "$PWD" \
  --game-id "$game_id" --position-id "$position_id" --alternative "$uci" --reference recent \
  --proof-kind prevention --fork-window continuation
```

Use `initial` for the first window or `continuation` for the next one; the
private profile offers the same selectors and only reads prepared results.
Each preparation shares its deadline and 32 fork-proof attempts across both
branches and origins, checks at most eight alternative defenses per position,
and stops each game after its first example. The source checksum and exact
nominal-context filter bind the sample. Counts distinguish supported,
unsupported, incomplete, completed-without-example and records ending before
the window; other positions and unavailable sources remain unknown. A record
ending does not establish a terminal board. Public recorded moves and the
separately labeled counterfactual witnesses do not establish a learner mistake.

For an exploratory public opening comparison, first obtain the private
`selection_token` from the read-only repertoire inventory, then prepare that
exact public source offline:

```sh
"$release" -I -B -m chess_coach.cli --db "$CHESS_DB" repertoire \
  --learner "$CHESS_SUBJECT" --unfamiliar-contexts --project-root "$PWD"
"$release" -I -B -m chess_coach.ops_opening_public_comparison \
  --project-root "$PWD" --selection "$selection_token"
```

Keep the token and inventory private. The chooser reads only current prepared
results; it does not start an engine. A complete comparison covers every legal
root at one checked search depth and records the engine and source provenance.
Unavailable, stale or insufficient work remains unknown, and the public result
is not an owned performance record or a claim of opening soundness.

To publish a reviewed unfamiliar-opening course, set `preview_version` to the
version shown on its private course preview and use the existing Study credentials:

```bash
"$release" -I -B -m chess_coach.ops_opening_study_publish --project-root "$PWD" \
  --unfamiliar --preview-version "$preview_version"
```

The command rechecks the version and source, freezes the exact course, and verifies
the private Study and its chapters. A changed or unavailable preview cannot be
published under the earlier version. It retains the private intent for safe resume.

If an opening Study create has an uncertain outcome and the reviewed preview is
no longer current, set `original_preview_version` to the original reviewed preview
hash and reconcile its destination without publishing chapters:

```bash
"$release" -I -B -m chess_coach.ops_opening_study_publish --project-root "$PWD" \
  --preview-version "$original_preview_version" --reconcile-only
```

This checks the retained intent and frozen course, then finds and verifies the
uniquely marked private Study. If the marker is missing or ambiguous, the create
remains unresolved; retain the intent and investigate before trying again. The
command does not create a Study or upload the stale course.


### Prepared owned style choices

Prepare a private, bounded observation offline with the existing project environment:

```sh
python -m chess_coach.ops_style_projection --project-root PROJECT --learner LEARNER --prepare
```

The same command without `--prepare` reads a current preparation without recomputing
proofs. The authenticated private page is `/style-choices/prepared`. A missing, stale,
oversized, or timed-out preparation is unavailable until an offline refresh; it is not
negative evidence. The result describes the source and bounded observations at preparation
time, not a guarantee that a later proof run would reproduce every time-limited outcome.
Readers have a 12-second and 128-KiB limit. Inputs are bounded before materialization,
including a 1-MiB SQLite record ceiling and a 64-MiB configured-engine file ceiling.
The existing `/style-choices` route remains unchanged.
