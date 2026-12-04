# API Specification (v1, proposed)

Status: **Proposed contract.** FastAPI will generate the authoritative OpenAPI document from code in Milestone 1+; this file defines intent, and the generated spec must match it. Changes to endpoints update this file in the same pull request.

## 1. Conventions

| Topic | Rule |
|-------|------|
| Base path | `/api/v1` |
| Format | JSON (`application/json`); uploads `multipart/form-data` |
| Auth | Session cookie `lkd_session`; CSRF header `X-CSRF-Token` on non-GET |
| IDs | UUIDv7 strings |
| Time | ISO 8601 UTC (`2026-10-11T20:44:29Z`) |
| Pagination | Cursor-based: `?limit=50&cursor=…` → `{ "items": [...], "next_cursor": "…" | null }` |
| Idempotency | `Idempotency-Key` header (UUID) on POST creating resources or uploading; replay returns the original response for 24 h |
| Concurrency | Text revisions require `base_revision_id`; mismatch → `409` |
| Errors | RFC 9457 Problem Details: `{"type": "https://lokdhara.example/errors/consent_required", "title": "...", "status": 422, "code": "consent_required", "detail": "...", "errors": [{"field": "...", "code": "..."}]}`. The SPA translates `code`. |
| Rate limits | `429` with `Retry-After` |
| Versioning | Breaking changes → `/api/v2`; additive changes allowed in v1 |

Auth column: role(s) required. 🔒 = also audit-logged.

## 2. Authentication and accounts

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| POST | `/auth/login` | public (rate-limited) | `{username, password, code?}` → sets session cookie; returns `{user, roles, csrf_token, mfa_enabled, mfa_setup_required}`. With two-step sign-in on, a missing `code` gives `401 mfa_required` (the password was right) and a wrong one `401 invalid_mfa_code`, which counts towards the lockout. `code` is the authenticator code or an unused recovery code. |
| POST | `/auth/signup` | public (limited per network) 🔒 | `{username, display_name, password, locale}` → a **contributor** account, signed in at once (session cookie, same body as `/auth/login`, `201`). `409 username_taken`, `422 weak_password`, `429 signup_limited`, `404 signup_closed` when `LKD_OPEN_SIGNUP=false` (ADR-028). |
| POST | `/auth/logout` | any | Revokes current session |
| GET | `/auth/me` | any | Current user, roles, locale, `mfa_enabled`, `mfa_setup_required`. When admins must use two-step sign-in (`LKD_REQUIRE_ADMIN_MFA`, on outside development) and this admin has not set it up, `admin` is left out of `roles` until they do. |
| POST | `/auth/mfa/setup` | any 🔒 | A new authenticator secret, not yet in use: `{secret, uri, qr_svg}` (the base32 key, the `otpauth://` link, and its QR code as SVG). Replaces an unconfirmed one; `409 mfa_already_enabled` once on. |
| POST | `/auth/mfa/confirm` | any 🔒 | `{code}` turns two-step sign-in on and returns `{recovery_codes}` (ten, shown once); signs out the user's other sessions. `422 invalid_mfa_code`, `409 mfa_not_started`. Turning it off for a lost phone is a server command: `python -m app.cli reset-mfa --username …`. |
| POST | `/auth/invitations` | admin 🔒 | `{role, expires_in_hours}` → `{invite_url}` (token shown once) |
| POST | `/auth/invitations/accept` | public 🔒 | `{token, username, display_name, password, locale}` |
| POST | `/auth/password-reset` | public 🔒 | `{token, password}`; signs the user out of all sessions |
| GET | `/admin/users?q=` | admin | Accounts whose username or display name contains `q` (up to 50, newest first): `{items: [{id, username, display_name, status, roles, created_at, last_login_at}]}`. Used to help someone who forgot their password. |
| POST | `/admin/users/{id}/password-reset` | admin 🔒 | Returns one-time `{reset_url, expires_at}` |
| POST | `/admin/users/{id}/roles` | admin 🔒 | Grant role |
| DELETE | `/admin/users/{id}/roles/{role}` | admin 🔒 | Revoke role |
| POST | `/admin/users/{id}/sessions/revoke` | admin 🔒 | Revoke all sessions |

Invitation and reset tokens travel in the URL **fragment** (`/invite#<token>`, `/reset-password#<token>`), which browsers never send to servers, and then in the request body. They never appear in URL paths or query strings, so they cannot leak into access logs.

Implemented in Milestone 2. Error codes: `invalid_credentials` (401, same response for unknown user, wrong password, and suspended account), `login_locked` (429 with `Retry-After`), `not_authenticated` (401), `csrf_failed` (403), `forbidden` (403), `invitation_invalid` / `reset_invalid` (404, same answer for unknown, used, revoked, and expired), `username_taken` (409), `weak_password` (422), `role_already_granted` / `last_admin` (409).

## 3. Speakers and consent

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| POST | `/speakers` | contributor (self) / facilitator 🔒 | `{for_self, dialect_label?}`; create speaker; returns `speaker_code` (`SPK_7Q3M9A_X` until a gender is given; ADR-034) |
| GET | `/speakers?mine=true` | contributor/facilitator | Speakers created by me or that are me (`mine=false`: admins see all) |
| GET | `/speakers/{id}` | owner/facilitator/admin | Pseudonymous profile, incl. `has_active_consent` |
| PATCH | `/speakers/{id}` | owner/facilitator (creator)/admin 🔒 | Dialect; demographics only with demographics consent. `gender` is one of `female`, `male`, `other`, `undisclosed` (422 otherwise); the reply's `speaker_code` ends with its letter (F, M, O, else X), and the speaker's `recording_code`s follow |
| PUT | `/speakers/{id}/identity` | the speaker themselves/facilitator (creator)/admin 🔒 | Set restricted identity details (`{full_name, contact, village, notes}`; a missing field is cleared) |
| GET | `/speakers/{id}/identity` | the speaker themselves/facilitator (creator)/admin 🔒 | Read restricted identity |
| GET | `/consent-forms/current?language=hi` | any | Current form text + version |
| POST | `/speakers/{id}/consents` | facilitator (creator)/self/admin 🔒 | Multipart: answers as JSON in field `consent`; `evidence` audio file for `oral_recorded`. Supersedes the active record |
| GET | `/speakers/{id}/consents` | owner/facilitator/admin | History |
| POST | `/withdrawal-requests` | self / facilitator (creator) / admin 🔒 | Log a request: `{scope, speaker_id?, submission_id?, received_via?, note?}` |
| GET | `/withdrawal-requests` | any | Requests I logged and requests about my own speaker profile |
| GET | `/withdrawal-requests/{id}` | the person who logged it / the speaker / admin | One request |
| GET | `/admin/withdrawal-requests?open=true` | admin | Queue: open requests oldest first (`open=false`: all, newest first) |
| POST | `/admin/withdrawal-requests/{id}/verify` · `/reject` · `/complete` | admin 🔒 | Process (see below) |

Consent answers, sent as the JSON value of the `consent` form field (example):

```json
{
  "consent_form_id": "…",
  "method": "in_app",
  "guardian_involved": false,
  "allow_store_and_review": true,
  "allow_research": true,
  "allow_public_access": false,
  "allow_ai_training": false,
  "allow_commercial_use": false,
  "attribution_preference": "pseudonymous",
  "demographics_consented": true,
  "applies_to_past_contributions": false
}
```

Speakers and consent are implemented in Milestone 3, withdrawal requests in Milestone 7. Error codes: `speaker_not_found` (404, also when the speaker exists but is not yours), `self_speaker_exists` (409), `speaker_withdrawn` (409), `demographics_not_consented` (422), `minors_not_enabled` (422, only when `LKD_ALLOW_MINORS=false`; minors take part by default since ADR-028), `consent_form_not_found` (404), `consent_form_invalid` / `test_form_not_allowed` (422), `store_consent_required` (422), `evidence_required` / `evidence_not_expected` / `evidence_not_audio` (422), `evidence_too_large` (413). Responses never include identity values except from the identity endpoints, nor the consent evidence key or paper reference.

### Withdrawal requests

A request is `full` (everything of a speaker; names `speaker_id`), `narrow` (some consent answers; names `speaker_id`), or `specific_items` (one submission; names `submission_id`). Whoever may act for the speaker can log one: the speaker in the app (`received_via` = `in_app`), the facilitator who registered them (`facilitator`), the person who sent that submission, or an admin, who says how it arrived (`phone`, `in_person`, `email`, …). Researchers cannot withdraw items they only read in the catalogue. `note` (at most 1,000 characters) is kept with the request; only admins see `actions_taken`, the record of what was done. An admin decides each request with a `note` (1–2,000 characters). **Verify** (`received` → `verified`) says the requester was confirmed as the speaker or someone allowed to speak for them, and takes effect at once: for `full` the speaker, their active consent and all their submissions become `withdrawn`; for `specific_items` that submission does. Withdrawn items are visible to admins only, and every frozen release holding them is marked (`withdrawn_after_release_at`), its packages deleted and its open export requests rejected. Verifying a `full` or `specific_items` request also queues the deletion routine (`withdrawal.erase`, [DATA_RETENTION_AND_DELETION.md](DATA_RETENTION_AND_DELETION.md) §2), which sets `erased_at` when it is done. A `narrow` request is carried out by recording the speaker's new consent answers (§3 above), which marks the releases whose purpose they no longer allow; it can be verified only after that. **Reject** (`received` → `rejected`) closes a request that could not be confirmed and changes nothing else. **Complete** (`verified` → `completed`) closes a request once everything is done, with a note on how the requester was told; for `full` and `specific_items` only after the deletion routine finished.

Error codes: `speaker_not_found` / `submission_not_found` (404, also when it is not yours), `forbidden` (403), `already_withdrawn` / `speaker_withdrawn` (409), `already_requested` (409, one waiting request per speaker, item and scope), `withdrawal_not_found` (404), `withdrawal_decided` / `withdrawal_not_verified` / `erasure_pending` (409), `consent_not_changed` (409).

## 4. Submissions

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| POST | `/submissions` | contributor | Create draft. Body: `client_submission_id, speaker_id, kind, content_type, language_tag, dialect_label?, region_coarse?, recorded_on?, collection_method, recording_mode?, prompt_id?, collection_context, topics?` |
| GET | `/submissions?mine=true&status=…` | contributor | My submissions |
| GET | `/submissions/{id}` | per access rules | Detail incl. layers, current revisions, quality flags, status; each recording's `rejection_reason` (e.g. `decode_errors`, `too_long`) when the checks refused it |
| PATCH | `/submissions/{id}` | owner, draft/changes_requested only | Edit metadata |
| POST | `/submissions/{id}/recordings` | owner | Multipart `file`; `Idempotency-Key`; → `202 {recording_id, upload_status: "quarantined"}` |
| POST | `/submissions/{id}/text-layers` | owner (draft or accepted) | Create layer + first revision: `{layer_type, recording_id?, source_layer_id?, entry_type?, language_tag, script_code, content}` |
| POST | `/submissions/{id}/submit` | owner | Draft → processing; checks consent and required parts |

Implemented in Milestone 3: create, list, read, edit, upload, text layers, and submit. A single submission is withdrawn with a withdrawal request (§3, scope `specific_items`).

- **Create** takes the body above plus optional `title`; `collection_context` accepts only the keys in [DATA_DICTIONARY.md](DATA_DICTIONARY.md) §3. Sending the same `client_submission_id` again returns the same draft (`201`). `collection_method` must fit: `self_recorded` only for your own speaker profile, `facilitator_field` / `facilitator_remote` only for someone else's (facilitators and admins), `imported_archive` only for admins. A prompt must be approved and fit the mode (image or situation for `prompted`, read sentence for `read`). `topics` is up to 10 keys from `GET /topics` (`422 unknown_topic` otherwise); left out, a prompted or read item starts with its prompt's topic tags that are on the list (ADR-030).
- **List** is newest first, `limit` 1–100 (default 50), with `next_cursor`. `mine=true` (default) lists what you created; `mine=false` adds what you may see under the access rule (facilitators: their speakers' submissions; admins: all).
- **Edit** changes `content_type`, `title`, `dialect_label`, `region_coarse`, `recorded_on`, `collection_context`, `topics` (a topic retired since it was chosen may stay). What was recorded, of whom, and how is fixed at creation.
- **Upload** needs the speaker's active consent and an `Idempotency-Key` header; the same key returns the stored recording, or, when the draft's copy expired after 30 days (Q-T7), stores the same file again under the same recording (a different file gets `recording_changed`). Optional form field `source` (`browser_recorder` or `file_upload`). One recording per submission (assumption A11). The file goes to quarantine under a server-made key; ffprobe and the full decode run later in the worker (M4).
- **Submit** attaches the active consent record, moves the draft to `processing`, and queues `audio.validate` for the recording and `text.derive` when there is text. For read speech the sentence that was read becomes an unverified transcription with origin `prompt_text`. The server keeps a submission in `draft` while its file uploads; `uploading` in the state machine is the device's state.
- Error codes: `submission_not_found` (404), `forbidden` (403), `client_submission_id_taken` (409), `collection_method_not_allowed` / `prompt_mismatch` (422), `prompt_not_found` (404), `prompt_retired` (409), `submission_not_editable` / `submission_not_draft` (409), `consent_required` (422), `recording_not_expected` (422), `recording_exists` (409), `bad_signature` (415), `too_large` (413), `upload_rate_limited` (429 with `Retry-After`, `LKD_UPLOADS_PER_USER_PER_HOUR`), `recording_required` / `text_required` (422), `recording_missing` / `recording_expired` / `recording_changed` (409), `speaker_withdrawn` (409).

## 4a. Topics and prompts

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| GET | `/topics` | signed in | `{items: [{key, label_en, label_hi}]}`: the topics offered for an item, in display order |
| GET | `/admin/topics` | admin | Every topic, with `sort_order`, `retired_at`, `created_at` |
| POST | `/admin/topics` | admin 🔒 | Add a topic: `key` (`^[a-z][a-z0-9_]{1,39}$`, never changes), `label_en`, `label_hi`, `sort_order?` |
| PATCH | `/admin/topics/{key}` | admin 🔒 | Change labels or order; `retired: true/false` hides or offers it again |

Topics (ADR-030) start with 23 provisional ones from migration `0018` (Q-X5). Every change is audited (`topic.create`, `topic.update`). Error codes: `topic_not_found` (404), `topic_exists` (409), `unknown_topic`, `too_many_topics` (422).


| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| GET | `/prompts/next?type=image|situation|read_sentence&script=Deva&exclude=…` | contributor | One approved prompt the person has not been shown before (random, balanced by topic; ADR-036) |
| GET | `/prompts/{id}` | contributor | Prompt text, image/audio signed URLs |
| GET | `/admin/prompts?status=` | reviewer/admin | Prompt library |
| POST | `/admin/prompts` | reviewer/admin 🔒 | Create draft prompt (multipart for image/audio) |
| POST | `/admin/prompts/{id}/approve` · `/retire` | admin 🔒 | Status change |
| POST | `/admin/prompts/{id}/versions` | reviewer/admin 🔒 | Edit = new version |

Implemented in Milestone 3. Library entries carry `prompt_number`, the sentence number in recording codes, kept by every version of a prompt key (ADR-034). `POST /admin/prompts` and `/versions` are multipart: the prompt as JSON in field `prompt`, an `image` file (PNG, JPEG, or WebP; image prompts only) and an optional spoken version as `audio`. `GET /prompts/next` takes `type`, optional `script`, and repeated `exclude` IDs (the prompts shown on this page, newest last); it picks a topic at random first, then a prompt within it, from the prompts this person has never been shown (`prompt_views`, by prompt key, ADR-036). When they have seen them all it starts again, skips the last ID in `exclude` if there is another, and returns `started_again: true`. Prompts carry optional `translation_hi` and `translation_en` (what they mean); both are accepted on create and new versions. `no_prompt_available` now means there are no approved prompts of that kind at all. Approving a version retires the previously approved version of the same prompt key. Media URLs are signed and expire with `LKD_SIGNED_URL_TTL_SECONDS`. Error codes: `prompt_not_found` (404), `no_prompt_available` (404), `prompt_key_taken` (409), `prompt_not_draft` / `prompt_retired` (409), `image_mismatch` / `prompt_invalid` (422), `image_unsupported` / `audio_unsupported` (422), `image_too_large` / `audio_too_large` (413).

## 5. Recordings and playback

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| GET | `/recordings/{id}` | per access rules | Technical metadata, quality metrics/flags, rendition list. Recordings in a submission's `recordings` list carry `recording_code` (null while a draft; ADR-034) |
| GET | `/recordings/{id}/playback` | per access rules (🔒 if restricted) | `{sources: [{url, content_type}]}`: signed URLs for the listening copies, Opus (`audio/webm`) first, then AAC (`audio/mp4`) |
| GET | `/recordings/{id}/waveform` | per access rules | Peaks JSON |
| GET | `/recordings/{id}/download` | sender, not withdrawn or hidden | `303` redirect to a signed link that saves the listening copy (AAC `.m4a`, else Opus `.webm`) |
| GET | `/me/recordings.zip` | any signed-in user | Zip of the listening copies of every recording the user sent, not withdrawn or hidden |
| GET | `/admin/recordings/{id}/original?reason=…` | admin 🔒 | Streams original; reason required |

`/recordings/{id}/playback` is implemented (Milestone 5): `sources` is empty until `audio.renditions` has made the copies, and links expire with `LKD_SIGNED_URL_TTL_SECONDS`. Error code: `recording_not_found` (404, also for recordings the user may not see). `/recordings/{id}/download` and `/me/recordings.zip` are implemented (ADR-026). Both are plain GETs so the app links to them directly. Files are named by their recording code, e.g. `SPK_7Q3M9A_F_S012_read.m4a` (ADR-034); a recording sent before codes existed keeps `lokdhara-<recording day>-<mode>-<content type>-<last 8 characters of the recording ID>.<ext>` (never the title; ADR-029); the zip is `lokdhara-recordings-<today>.zip`, oldest recording first, ends with `details.csv` (title, date, prompt, dialect, area, length, status, transcription and translations of each file), and leaves out recordings whose listening copy is not made yet. Error codes: `recording_not_found` (404, also for someone else's, withdrawn or hidden recordings), `download_not_ready` (409, the copy is not made yet), `no_recordings` (404, nothing to zip). The other routes in this table are not built yet.

## 6. Text layers and revisions

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| GET | `/text-layers/{id}` | per access rules | Layer + current revision |
| GET | `/text-layers/{id}/revisions` | per access rules | Full history |
| POST | `/text-layers/{id}/revisions` | owner (draft or accepted) | `{base_revision_id, content, change_note?}` → `201` or `409 revision_conflict` |
| GET | `/text-revisions/{a}/diff/{b}` | per access rules | Differences between two versions of the same text: `{from_revision_id, to_revision_id, parts: [{op: equal|delete|insert, text}]}` |

Implemented in Milestone 3; the diff in Milestone 5. There are no reviewer revisions (ADR-021).

**Listen and write (ADR-035):**

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| GET | `/clips/next?exclude=…` | contributor/facilitator/reviewer/admin | A random recording of someone else that still needs writing down: `{recording_id, duration_ms, recording_mode, sources: [{url, content_type}]}`. `exclude` (repeatable, at most 200) skips clips already skipped. `404 no_clip_available` when there is none |
| POST | `/clips/{recording_id}/text` | same | `{transcription, script?, translation_hi?, translation_en?}` → `201 {transcription_layer_id}`. `script` is `Nagm` (Mundari Bani) or `Deva` (default) and the transcription must be written in it (`422 wrong_script`), Hindi in Devanagari and English in Latin (`422 translation_hi_script` / `translation_en_script`); empty translations are left out. Saved as a transcription layer (`unr`, chosen script) of that recording with translations from it, origin `human_contributor`, author the listener, unverified. `409 already_transcribed` when someone else was first; `404 clip_not_found` for a recording that is not offered |

Clips are accepted free or prompted speech (read speech already has the sentence that was read) with a listening copy and no Devanagari transcription, never the listener's own (sent by them or of their own speaker profile), and only where `transcription_filter()` allows (docs/ACCESS_CONTROL.md §3).

- **`POST /submissions/{id}/text-layers`** (owner, while the submission is a draft or once it is accepted; there is no reviewer, ADR-021): standalone text needs `entry_type` and fits `text` and `audio_text` submissions; a transcription names a `recording_id` of the same submission; a translation names a `source_layer_id` of the same submission (standalone or transcription) and must be in another language. One transcription per recording and script, one translation per source and language; later changes are revisions. Returns the layer with its first revision (`201`).
- **Revisions** keep `content` exactly as sent; the server also stores an NFC copy. `uncertainty_markup` is true when the text contains `[?…]` or `[inaudible]`. `detected_scripts` lists the scripts the text actually uses (ISO 15924 codes, the most used first; letters in any other script count as `Zyyy`), and the layer shows `script_mismatch: true` when its chosen `script_code` does not appear in its current text. This is a warning for the contributor and a hint for the reviewer; the text is never changed. A translation's revision records the source revision it was made from, and the layer shows `source_changed: true` once the source has a newer revision. `POST /text-layers/{id}/revisions` returns the layer with its new current revision; `GET …/revisions` is newest first. A text added or changed after acceptance queues `text.derive` again (script and duplicate checks); the submission stays `accepted`. While the submission is being processed, text cannot change (`submission_not_editable`).
- **Diff** compares by user-perceived characters (grapheme clusters), so a Devanagari consonant keeps its vowel sign. Joining the `equal` and `delete` parts gives the first version, the `equal` and `insert` parts the second.
- Error codes: `text_layer_not_found` / `text_revision_not_found` (404), `different_layers` (422), `layer_not_allowed` / `layer_link_invalid` / `same_language` (422), `layer_exists` (409), `text_empty` / `text_too_long` / `disallowed_character` (422), `revision_conflict` (409), `submission_not_editable` (409), `forbidden` (403). Invalid UTF-8 cannot reach these checks: the JSON body is refused first (`validation_failed`).

## 7. Reports and hiding

There is no reviewer (ADR-021). Anyone who can see an item can report it, and an admin answers the report by hiding the item with a restriction flag or by dismissing the report.

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| POST | `/submissions/{id}/reports` | anyone who can see the item | `{reason, note?}`; `201` with the report |
| GET | `/admin/reports?limit=50` | admin | Items with open reports, the longest-waiting first: `{items: [{submission, reports}]}` |
| POST | `/admin/submissions/{id}/hide` | admin (not own) 🔒 | `{restriction, note}`: adds the flag and closes the item's open reports as `hidden` |
| POST | `/admin/submissions/{id}/dismiss-reports` | admin (not own) 🔒 | `{note}`: closes the open reports as `dismissed`; the item is unchanged |
| POST | `/admin/submissions/{id}/unhide` | admin (not own) 🔒 | `{restriction, note}`: removes the flag |

- `reason` is one of `personal_information`, `third_party_voice`, `culturally_restricted`, `wrong_content`; `note` is up to 1,000 characters and only admins see it. One open report per person and item. Drafts and withdrawn items cannot be reported.
- `restriction` is one of `sensitive`, `third_party_voice`, `contains_pii`, `culturally_restricted`, `minor`. The admin's `note` (up to 2,000 characters) is required and kept with the reports and as a review event. Every decision is in the audit log; the audit log keeps the report's reason, never its note.
- Submissions show their `restriction_flags`, so a contributor sees that their item was hidden and why.
- Error codes: `submission_not_found` (404), `already_reported` / `not_reportable` / `no_open_reports` / `not_restricted` (409), `own_submission` (403: another admin must decide on an admin's own item).

## 8. Research access and datasets

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| GET | `/catalogue?q=&kind=&content_type=&recording_mode=&dialect=&limit=50&cursor=` | researcher/admin | Search the items effective access allows, newest first (built in M6) |
| POST | `/datasets` | researcher/admin | Draft release `{slug, purpose, selection_criteria?, licence?, data_card_markdown?}` (built in M7) |
| GET | `/datasets`, `/datasets/{id}` | researcher/admin | Releases, newest first |
| PATCH | `/datasets/{id}` | the draft's starter or an admin | Change a draft's `purpose`, `selection_criteria`, `licence` or `data_card_markdown`; `409 release_frozen` once frozen |
| GET | `/datasets/{id}/preview` | researcher/admin | Counts by content, dialect and kind, total duration, how many accepted items consent or flags leave out, and a sample of 5 |
| POST | `/datasets/{id}/checks` | researcher/admin | Runs the pre-freeze checks D1–D9 without freezing: `{passed, checks: [{code, passed, blocking, message}]}` |
| POST | `/datasets/{id}/freeze` | admin 🔒 | `{version}` (SemVer). Runs D1–D9 again; `422 prefreeze_checks_failed` names the failed ones |
| POST | `/datasets/{id}/retract` | admin 🔒 | `{note}`. Open export requests are rejected and built packages deleted |
| POST | `/datasets/{id}/patch` | researcher/admin | Starts the PATCH draft that replaces a frozen release (or returns the one already started) |
| POST | `/datasets/{id}/exports` | researcher/admin 🔒 | `{purpose_statement}` |
| GET | `/exports`, `/exports/{id}` | requester/admin | Admins see every request, researchers their own |
| POST | `/admin/exports/{id}/approve` | admin 🔒 | `{note?}`; any admin, including the requester (ADR-027). Queues `dataset.export` |
| POST | `/admin/exports/{id}/reject` | admin 🔒 | `{note}` |
| POST | `/exports/{id}/download` | requester 🔒 | `{download_url, file_name, sha256, size_bytes, expires_at}`; the link lasts `LKD_SIGNED_URL_TTL_SECONDS`. Every call is recorded (`downloaded_at`, audit `export.download`) |

**Releases.** A release takes the accepted items whose speaker's consent allows its purpose (`allow_research` for research, `allow_public_access` for public, `allow_ai_training` for AI training), without any restriction flag, as decided by `release_filter` in `app.modules.consents.access`. Releases other than internal research cannot be frozen until `LKD_EXTERNAL_RELEASES_ENABLED=true` (set only once Q-G1, Q-G5 and Q-L5 are answered) and a licence and data card are present (check D7). Packages are built by the worker from the files stored at freezing and expire after `LKD_EXPORT_RETENTION_DAYS` (default 7). A package is never built or downloaded from a retracted release, or from one an item was withdrawn from after it was frozen. Error codes: `release_not_found`, `export_not_found` (404); `release_frozen`, `release_not_frozen`, `release_retracted`, `release_has_withdrawn_items`, `version_exists`, `export_decided`, `export_not_ready`, `export_expired` (409); `prefreeze_checks_failed` (422).

**Withdrawals and PATCH releases.** Each release shows `withdrawn_item_count`, the items withdrawn (or no longer allowed by consent) after it was frozen; such a release can no longer be exported. `POST /datasets/{id}/patch` starts a draft with the same slug, purpose, criteria and licence, `replaces_id` set, and a data card that opens with a notice naming the replaced release and how many items were taken out. The draft only takes items of the replaced release, so withdrawn items are left out and nothing new comes in; its purpose cannot change (`409 patch_purpose_fixed`). `next_version` suggests the next free PATCH of the same MAJOR.MINOR, and freezing it as anything else gets `422 version_not_patch`.

**Catalogue.** Lists accepted items whose speaker's consent still allows research, without hidden items, as decided by `app.modules.consents.access` (ADR-012, [ACCESS_CONTROL.md](ACCESS_CONTROL.md) §3). `q` matches the title and the current text of each layer, ignoring case. Each item has its kind, content, mode, language, dialect and coarse region, the recording's `duration_ms` and `quality_flags`, a `text_preview` of up to 200 characters with its `text_script`, and `text_status: "unverified"`. Speaker and contributor identities are not included. An item the catalogue lists can be opened with `GET /submissions/{id}` (`mine: false`), its texts and their history read, and its recording played; it cannot be changed. Contributors get `403 forbidden`.

## 9. Administration and operations

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| GET | `/admin/jobs?status=failed&limit=50` | admin | Jobs by status (`queued`, `running`, `succeeded`, `failed`); payloads are not returned |
| POST | `/admin/jobs/{id}/retry` | admin 🔒 | Re-queue a failed job (attempts reset); its submission goes back from `processing_failed` to `processing` once none of its checks is still failed; `409 job_not_failed` otherwise |
| GET | `/admin/archive.zip?reason=…` | admin | Everything, unfiltered (ADR-027): `README.txt`, `data/<table>.jsonl` (one row per line; `data/speaker_identities.jsonl` decrypted), `originals/` (named by recording code, or by recording ID for drafts; ADR-034), `consent_evidence/`, `prompts/`, `files.jsonl` (each stored file and whether it was found), `recordings_overview.csv` (one row per recording and per text-only item, the tables joined; ADR-029), `people.csv` (one row per speaker: account, sign-up details and current consent, no names), `people_names.csv` (names, contacts, villages and account details), `consents.csv` (every consent record) and `consent_forms/` (each form's text; ADR-033). `reason` is 10 to 500 characters (422 otherwise) and goes in the `archive.download` audit event; do not put names in it. Optional `from` and `to` (dates, India time, both or neither; 422 `date_range_incomplete` or `date_range_backwards`) limit it to the submissions sent on those days and what belongs to them (ADR-037); the audit event then records the range. Plain GET so the page links to it; named `lokdhara-archive-<UTC time>.zip`, or `lokdhara-archive-<from>-to-<to>.zip` for a range |
| GET | `/admin/archive/summary?from=…&to=…` | admin | What that download would hold, counted without reading files: `{submissions, recordings, speakers, recordings_bytes}` (the originals' total size). Same optional range and errors (ADR-037) |
| GET | `/admin/status` | admin | Counts and times only: jobs queued, running and failed, when the oldest due job became due, the last run and last success of each backup kind, submissions sent, accepted and rejected and failed sign-ins in the last 24 hours, open reports, withdrawals and export approvals, database size, disk use, and `alerts` (codes such as `backup_missing:database`, `queue_behind`, `jobs_failed`; docs/OBSERVABILITY_AND_BACKUPS.md §2) |
| GET | `/admin/audit-events?target_type=&target_id=&actor=` | admin | Audit log |
| POST | `/admin/consent-forms` | admin 🔒 | New form version |
| GET | `/healthz` | public | Liveness |
| GET | `/readyz` | internal | DB + storage reachable |

## 10. Status codes used

`200, 201, 202` (upload accepted for processing), `204, 400` (malformed), `401` (no session), `403` (role/data access), `404` (also used instead of 403 where existence itself is sensitive), `409` (conflict/transition), `413` (too large), `415` (unsupported format), `422` (validation), `429, 500, 503`.
