# Changelog

## 0.6.6 (2026-12-19)

- Updated the libraries that handle web requests, file uploads and notifications, along with the tools used to test Plants.

## 0.6.5 (2026-12-19)

- Today now opens Next 7 days and Weather by default on phones. Tap either heading to collapse it.

## 0.6.4 (2026-12-19)

- Find Graveyard at the bottom of the Plants page, below the plant list.

## 0.6.3 (2026-12-19)

- The release guide now explains how to check the published image, back up Plants and verify the version on the server homepage.

## 0.6.2 (2026-12-14)

- The README now identifies this fork and compares its Journal, Graveyard, daily backups, and Today layout with upstream Plants 0.3.5.

## 0.6.1 (2026-12-14)

### Fixed

- Tests and image publishing now run on separate Plants runners on nikolai-server. Browser tests select the Linux Chromium build supplied by the pinned Playwright version.

## 0.6.0 (2026-12-14)

### Added

- Plants saves a verified daily backup with a checksum on the server and keeps the seven latest copies. Administrators can check the latest backup date and audit photo storage in Settings.
- Sign-in and Settings show the app version. Each Conventional Commit now has a dated release and matching offline cache.
- CI checks version increments and Python and JavaScript complexity.

### Changed

- Split the server, browser screens, styles and tests by feature. Browser and token requests now share task creation logic.
- Added a check that all scripts and styles used by the app shell are available offline.

### Fixed

- A failed starter library request no longer prevents saving a plant. Slow requests time out and failed saves leave the form open.
- Push reminders retry missed deliveries without repeating successful ones on other devices.
- Backup export stops and explains the problem if a referenced photo is missing or invalid.
- Restoring a backup now checks referenced photos before replacing records. A missing or corrupt photo cancels the restore and keeps the current data intact.

## 0.5.1 (2026-12-14)

### Changed

- Plant pages use a compact header and matching controls on desktop and phones. Done, Add task, and Add photo or note stay visible. Plant, task, and timeline actions each open from their own controls.

### Fixed

- Editing a plant preserves hidden Info. If the first photo upload fails, the saved plant opens so you can retry the photo without creating a duplicate.
- New tasks receive reminders even when they reuse a deleted task’s ID.
- Plant names cannot be blank. Copied names fit the 80-character limit and remain editable.
- The API returns a validation error for null values in required text fields.

## 0.5.0 (2026-12-10)

### Added

- Move a plant to the Graveyard to keep its photos and history while pausing care tasks and reminders. Restore it to resume its care schedule.

## 0.4.0 (2026-12-03)

### Added

- The Plant Journal shows care actions, notes, and photos from all plants, newest first. Entries share one heading per day, including when you load older entries.

### Changed

- The Journal uses the same typography, header alignment, and content width as the other Plants tabs.
- Plants changes are committed, pushed, and deployed to the home server. The release workflow uses Conventional Commits and records each change in this changelog.

### Fixed

- An online connection failure during startup opens the sign-in page and preserves the requested tab. Offline launches still offer a retry.

## 0.3.5

- Upstream Plants release used as the base for this fork.
