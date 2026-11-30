# User guide

## Logging in

1. Open the client at `http://localhost:5002`.
2. Enter the Telegram `api_id` / `api_hash` for the account that will do
   the collecting.
3. Scan the QR code with the Telegram app on your phone promptly (it
   expires in roughly 30 seconds; the UI/testkit will refresh it if
   needed).
4. If the account has 2FA enabled, enter the cloud password when prompted.

Once authorized, the session persists (see `docs/installation.md`) - you
will not need to scan a QR code again unless the `sessions/` file is
removed or the account is logged out elsewhere.

## Collecting comments

From the menu, open the comment-collection form and supply:

- the channel username (exactly as it appears in Telegram, without `@`
  unless the UI itself shows one)
- how many recent posts to scan, and how many comments per post
- the country tag (`UK` or `RU`) to attach to this batch

Collection runs synchronously from the UI's point of view - for large
post/comment counts (there is a hardcoded 0.5s pause per post and per
comment, see `docs/architecture.md`) expect this to take minutes, and call
the API on port `:8030` directly rather than through the `:5002` front end
if it may exceed 60 seconds (nginx's default `proxy_read_timeout`).

## Viewing statistics and analytics

After a collection finishes, a background worker updates
cross-country sender statistics and triggers the two analytics services.
The "senders" / statistics view shows the aggregated result once that
finishes; `channel-audience-app`'s analysis typically finishes in single-
digit minutes, `detection-app`'s can take noticeably longer (see
`docs/architecture.md`).

## Exporting

The export form produces an Excel (`.xlsx`) file via
`/comments/export_excel`. Two exports of the same underlying data will not
be byte-identical (the file's own creation timestamp differs), but their
actual row content will match - see `docs/metadata_registry.md` /
`STAGE_1_RESULTS.md` for the measured details.
