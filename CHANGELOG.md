# Changelog

## Unreleased

- **Missing files.** Opening a file or folder that was moved or deleted now says so. If the folder is deleted while a download is paused, it's made again.
- **File names.** Accented names that some sites send in an unusual way come out right, and long names with emoji can be saved.
- **Slow speed limits.** Limits below 0.05 MB/s work instead of meaning "no limit".
- **Settings keys.** Esc closes Settings and Enter saves.
- **Clearer errors.** Words in a file's name no longer lead to the wrong advice, and links with an impossible port are refused at once.
- **Sturdier.** One damaged entry no longer hides the whole list, a wrong PC clock no longer stops update checks, speed is never negative, and the command line copes with any file name.

## 1.8.4

- **Quick pause.** Pausing a download that has stalled no longer takes up to 30 seconds. A download you pause just before closing stays paused.
- **More links work.** Links with non-English characters, and links with a user name and password in them.
- **Clearer list.** The columns and the scrollbar fit the window, finished videos show 100% after a restart, and a failed download keeps its reason when you press Pause or undo a removal.
- **Safer clicks and keys.** Enter on Cancel or Close no longer starts the main action, double-clicking a column header no longer opens a file, and shortcuts work with Caps Lock on.
- **Better messages.** A full or disconnected disk is no longer reported as a dropped connection. If the update installer can't start, MDI says so and stays open.
- **Smaller fixes.** Settings no longer ignores one number because another is wrong, removing a video no longer deletes the files of the same video added again, and the command line starts with the download you asked for.

## 1.8.3

- **Same file name.** Two downloads with the same name that start together no longer write into one file.
- **Your list is safe.** If another program is holding MDI's saved list at startup, the list is no longer replaced by an empty one. It comes back by itself.
- **Damaged partial files.** A partial file that lost data starts over instead of finishing with a gap in it.
- **Busy servers.** A download no longer fails when the server asks all its connections to slow down at once, and pausing or closing while MDI waits for a busy server no longer turns it into an error.
- **Big playlists.** Adding hundreds of videos no longer freezes the window.

## 1.8.2

- **Numbered list.** Each download has a number in a new **#** column. The numbers close up when you remove one and come back on Undo.

## 1.8.1

- **Updates show up sooner.** MDI now checks for a new version once a day instead of once a week, and keeps checking while it stays open (before, it only checked at start). *About → Check for updates* checks straight away.

## 1.8.0

- **Clipboard watch (off by default).** Turn on Settings → *Offer to download links I copy*, and copying a link to a file or a supported video page shows a "Download with MDI?" notification; clicking it opens the Add dialog with the link filled in. Ordinary page links are ignored, each link is offered once, and it never takes focus.

## 1.7.0

- **New icon.** A cleaner, softer version of the arrow-and-globe mascot. The small taskbar and title-bar sizes are drawn separately, so they stay sharp instead of blurring.
- **Toolbar icons** next to each button's label, and an **About** box (ⓘ at the right of the toolbar) with the version and project link.
- **Status colours:** downloading rows are blue, paused grey and failed red, so the ones that need attention stand out. Finished rows stay plain.

## 1.6.1

- **Video quality always starts at Best.** The Add dialog no longer remembers the last quality you picked; choosing 720p, say, applies to that download (or playlist) only.

## 1.6.0

- **Speed limit.** Settings → Speed limit (MB/s) caps all downloads together, files and YouTube alike, so downloads don't make browsing or video calls laggy. It applies instantly, and the status bar shows it while it's on. 0 = no limit (the default).
- Releases now stop if the pinned Deno version is more than 6 months old.

## 1.5.0

- **Smoother with big lists.** The download list only redraws rows that changed; finished, paused and failed downloads cost nothing until they change. With 2,000 downloads a refresh takes about 45 ms instead of 120 ms, and 5,000 costs about the same.
- Every release is now smoke-tested before it's published: the installer is installed, the installed MDI downloads a file, and it's uninstalled again.

## 1.4.2

- **Fixed:** after updating itself (or when started from the installer's last page), MDI couldn't find an ffmpeg installed through WinGet and offered to download it again. The installer now starts MDI through Explorer, so it runs as a normal program. Updating to this version fixes it.

## 1.4.1

- No visible changes. The window code is split into smaller modules (dialogs, flows, wording), and four copies of the "work in the background, then update the window" code are now one shared helper.
- This release is also the first real test of self-update: MDI 1.4.0 offers it through the status-bar link.

## 1.4.0

### New
- **MDI updates itself.** The installed app checks GitHub weekly for a newer release and shows "MDI x.y.z is available · Update" in the status bar. One click (after confirming) downloads the installer, verifies it against GitHub's SHA-256 digest and the release's SHA256SUMS.txt, saves your list, installs silently and reopens MDI. Running downloads continue afterwards.

## 1.3.0

### New
- **One-click HD video support.** While ffmpeg or a JavaScript engine is missing, the status bar offers to download them: ffmpeg from yt-dlp's FFmpeg builds (about 86 MB) and the Deno JavaScript engine (about 41 MB). Both come from the projects' GitHub releases, are checked against GitHub's SHA-256 digests (Deno also against a pinned hash), and stay in MDI's own folder. They work without a restart.
- The "YouTube wants a quick check" fix now downloads the JavaScript engine for you instead of giving install commands, then retries the download.

## 1.2.0

### New
- **yt-dlp updates itself.** MDI checks once a week in the background and uses the latest official yt-dlp from the next start. Each download is checked against the SHA-256 checksum yt-dlp publishes. If a new copy fails to load, MDI falls back to the built-in one. The fix dialog's "Update now" button checks straight away.
- **Video quality.** The Add dialog shows a Quality choice for video links: Best, 1080p, 720p, 480p or Audio only (MP3 with ffmpeg). The choice is remembered and used for whole playlists too.
- **Licensed under GPL-3.0.**
- **Automatic tests and releases.** GitHub Actions runs the tests on every push and builds the installer for every version tag.

### Fixed
- YouTube videos that need a JavaScript check (such as videos made for kids) no longer fail with "This video is not available" when Node.js, Deno or Bun is installed.
- A failed save no longer stops the download queue, and an error no longer stops the window updating.
- Busy servers and invalid folders get the right advice and fix button.
- A damaged settings file no longer prevents MDI from starting; it's kept as `mdi.json.damaged`.
- Removing an unfinished video deletes its temporary files.
- Shift+Delete and Undo no longer freeze the window.
- Resume pressed straight after Pause is no longer ignored.
- "Paste new link" no longer sends cookies to a different site.
- An unusual filename header no longer fails the download.
- Video progress no longer shows over 100% or a negative time left.
- Closing MDI with downloads running now asks first, and closes within 5 seconds.

## 1.1.0
- Windows installer (per-user, no admin) with Start Menu shortcut and uninstaller.
- Whole-playlist downloads, taskbar progress, notifications, keyboard shortcuts and undo.
- Plain-language error advice with one-click fixes.
- Honest User-Agent, rate-limit handling and first-request retries.
