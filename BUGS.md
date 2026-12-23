# Bugs found by the test suite

Version tested: 1.8.2. All 34 bugs are fixed. The line numbers below are from
before the fixes. Each bug has at least one test that failed because of it and
guards the fix now. For a new bug, write the correct test first and mark it
with `bug(number, "why")` from `tests/qa/conftest.py` until it is fixed.

Severity: **Critical** silently damages or loses the user's data ·
**High** a main feature fails in normal use · **Medium** wrong behaviour with
a workaround · **Low** cosmetic or rare.

| # | Severity | Summary |
|---|---|---|
| 01 | Critical, **fixed** | Two downloads with the same file name can overwrite each other |
| 02 | Critical, **fixed** | A briefly locked `mdi.json` wipes the download list and settings |
| 33 | Critical, **fixed** | A shortened partial file is resumed with zeros in it |
| 03 | High, **fixed** | Download fails when the server says "slow down" to every connection |
| 04 | High, **fixed** | Adding a big playlist freezes the window (25 s for 1000 videos) |
| 05 | High, **fixed** | Pausing or closing while the server is busy turns the download into an error |
| 06 | Medium, **fixed** | Finished videos show 0.0% after MDI is reopened |
| 07 | Medium, **fixed** | Updating: if the installer can't start, MDI just disappears |
| 08 | Medium, **fixed** | Links with non-English characters fail |
| 09 | Medium, **fixed** | Enter on Cancel / Close does the opposite |
| 10 | Medium, **fixed** | Double-clicking a column header or empty space opens the selected file |
| 11 | Medium, **fixed** | A download paused just before closing starts again next time |
| 12 | Medium, **fixed** | Pausing a stalled download takes up to 30 s |
| 13 | Medium, **fixed** | Settings: one bad number silently discards the next one |
| 14 | Medium, **fixed** | Removing a video can delete the partial files of the same video added again |
| 15 | Medium, **fixed** | Ctrl+V and the other Ctrl shortcuts don't work with Caps Lock on |
| 16 | Medium, **fixed** | Command line: an older interrupted download blocks the new one |
| 17 | Medium, **fixed** | Pause, or Remove + Undo, turns a failed download into "Paused" |
| 18 | Medium, **fixed** | Links with `user:password@` fail |
| 19 | Medium, **fixed** | A full disk is reported as "The connection dropped" |
| 34 | Medium, **fixed** | The Status column runs past the right edge of the window |
| 20 | Low, **fixed** | Words in the file name can trigger the wrong advice |
| 21 | Low, **fixed** | Opening a missing file or folder does nothing, without a message |
| 22 | Low, **fixed** | Folder deleted while paused: the advice is "Try again", which can't work |
| 23 | Low, **fixed** | File names sent as raw UTF-8 are garbled |
| 24 | Low, **fixed** | Negative speed after a download restarts from zero |
| 25 | Low, **fixed** | A speed limit under 0.05 MB/s becomes "no limit" |
| 26 | Low, **fixed** | Emoji: long names can't be saved, long notifications are lost |
| 27 | Low, **fixed** | Update checks stop if the PC's clock was once ahead |
| 28 | Low, **fixed** | Impossible port numbers are accepted |
| 29 | Low, **fixed** | One damaged entry in `mdi.json` hides the whole list |
| 30 | Low, **fixed** | Command line crashes after finishing when a Unicode name is piped |
| 31 | Low, **fixed** | Settings doesn't close with Esc |
| 32 | Low, **fixed** | "Url is empty or too long" |

## Critical

### BUG-01 Two downloads with the same file name can overwrite each other
- **Fixed in 1.8.3:** The name is claimed by creating its `.part` file in one step (`reserve_path`). The 60-pair check went from 9 bad pairs to 0. A download whose `.part` was deleted picks a new name if another one has taken it.
- **Where:** `mdi/engine.py:496` (name chosen) and `:503` (file created); `unique_path` at `:256`
- **Steps:** Add two links that end in the same name (`/1/image.bin`, `/2/image.bin`), or the same link twice, so both start together.
- **Result:** Both choose the same path and write into one `.part`. In 60 natural tries (3 MB files, no thread tricks) 9 went wrong: 8 left **no** intact file and 1 left one of two. In 8 of the 9 both rows said "Completed".
- **Fix:** Hold one module-wide lock while choosing the name and creating the `.part` with mode `"xb"`; on `FileExistsError` choose again.
- **Tests:** `test_two_downloads_of_the_same_name_at_once`

### BUG-02 A briefly locked `mdi.json` wipes the list and settings
- **Fixed in 1.8.3:** MDI tries for half a second, then starts without the list and never saves over the file until it could be read. The saved list then comes back by itself, together with anything added meanwhile.
- **Where:** `mdi/manager.py:254` (`except OSError: return  # first run`)
- **Steps:** Have another program (antivirus, backup, sync) hold `%APPDATA%\MDI\mdi.json` while MDI starts, then let go.
- **Result:** MDI starts empty and within 10 s saves that empty list over the real one. No copy is kept.
- **Fix:** Treat only `FileNotFoundError` as a first run. For other errors retry for a second or two, then keep a copy before the first save (or refuse to save and say so).
- **Tests:** `test_list_locked_at_start_isnt_lost`

### BUG-33 A shortened partial file is resumed with zeros in it
- **Fixed in 1.8.3:** A `.part` shorter than the file starts over from zero.
- **Where:** `mdi/engine.py:506-508`
- **Steps:** Pause a download. Something cuts its `.part` short (disk repair, a sync tool, a restore). Resume.
- **Result:** The file is stretched back to full size, the missing part is zeros, and the download says "Completed".
- **Fix:** If the `.part` is shorter than expected, drop the segments and start over. Cutting back a longer one is fine.
- **Tests:** `test_shortened_part_file_isnt_trusted`

## High

### BUG-03 Download fails when the server says "slow down" to every connection
- **Fixed in 1.8.3:** A connection gives up its piece in the same locked step in which it checks that others are still running.
- **Where:** `mdi/engine.py:610` and `:634` (`_shed_connection`)
- **Steps:** Download with 8 connections from a server that answers 429 (or 503) to all of them at the same moment and works again right after.
- **Result:** Each connection sees the others still active and leaves, so none is left: "all connections failed". It happened 20 times out of 20 when the replies arrived together.
- **Fix:** Decide and mark the segment inactive under the same lock, so the last connection always stays and backs off.
- **Tests:** `test_all_connections_told_to_slow_down_at_once`

### BUG-04 Adding a big playlist freezes the window
- **Fixed in 1.8.3:** The list is saved once per playlist instead of once per video.
- **Where:** `mdi/gui.py:187` (`add_many`) calling `mdi/manager.py:99` (`self.save()` for every item)
- **Steps:** Add a playlist of 1000 videos (MDI's own maximum).
- **Result:** The whole, growing list is written to disk 1000 times on the window's thread: 25 s frozen on this PC.
- **Fix:** Give `Manager.add` a `save=False` option and save once at the end of `add_many`.
- **Tests:** `test_adding_a_big_playlist_doesnt_freeze_the_window`

### BUG-05 Pausing or closing while the server is busy ends in an error
- **Fixed in 1.8.3:** Stopping during the first retries ends as paused, or continues next time after closing.
- **Where:** `mdi/engine.py:468-469` (`or self._halt.wait(...)`: `raise`)
- **Steps:** Start a download while the server is unreachable or answers 503. Within the first 14 s press Pause, or close MDI.
- **Result:** The download becomes "error". After closing, it does **not** continue by itself next time, although the close dialog promises that.
- **Fix:** When `_halt` is set, stop without raising, so `_run` ends as paused.
- **Tests:** `test_pausing_while_the_first_connection_is_retried`, `test_closing_while_the_server_is_busy_continues_next_time`

## Medium

### BUG-06 Finished videos show 0.0% after reopening
- **Fixed in 1.8.4:** Progress is saved. Finished videos from older versions show 100% too.
- **Where:** `mdi/engine.py:385` (`to_dict` has no `_media_got`), shown at `mdi/gui.py:341`
- **Steps:** Download a video, close MDI, open it again.
- **Result:** Status "Completed", progress "0.0%". A paused video also loses its progress figure.
- **Fix:** Save and load `_media_got`; show 100% for anything completed.
- **Tests:** `test_finished_video_shows_100_percent_after_reopening`, `test_finished_video_still_counts_as_complete_after_restart`

### BUG-07 Updating: if the installer can't start, MDI just disappears
- **Fixed in 1.8.4:** MDI stays open, says why, offers the update again and the downloads continue.
- **Where:** `mdi/flows.py:132-137`
- **Steps:** Click Update while antivirus or a policy blocks the new installer.
- **Result:** MDI saves, closes, and nothing else happens. The reason is only in the log.
- **Fix:** On `OSError`, show an error and keep the window (the download queue then has to be restarted), or launch before shutting down.
- **Tests:** `test_installer_that_wont_start_is_reported`

### BUG-08 Links with non-English characters fail
- **Fixed in 1.8.4:** Links are encoded when they are sent; impossible host names are refused at once.
- **Where:** `mdi/safety.py:35` (`check_url` returns them unchanged) and `mdi/engine.py:161`
- **Steps:** Add `http://host/файл.txt`.
- **Result:** "The download stopped unexpectedly"; the detail is a Python `UnicodeEncodeError`. Trying again never helps.
- **Fix:** Percent-encode the path and query as UTF-8, and the host as IDNA, before the request.
- **Tests:** `test_link_with_unicode_characters`

### BUG-09 Enter on Cancel / Close does the opposite
- **Fixed in 1.8.4:** Enter presses the button that has the focus.
- **Where:** `mdi/dialogs.py:124` (Add) and `:249` (Fix)
- **Steps:** Open Add download, press Tab until Cancel is focused, press Enter. In the Fix dialog do the same on Close.
- **Result:** The download starts. In the Fix dialog the fix runs; for "Start over" and "Choose folder" that deletes the partial file.
- **Fix:** In the `<Return>` handler, if a button has the focus, invoke that button instead.
- **Tests:** `test_enter_on_the_cancel_button_doesnt_start`, `test_fix_enter_on_close_doesnt_run_the_fix`

### BUG-10 Double-clicking beside the rows opens the selected file
- **Fixed in 1.8.4:** Only a double-click on a row counts.
- **Where:** `mdi/gui.py:300` (`_on_double`)
- **Steps:** Select a finished download and double-click a column header or the empty area.
- **Result:** The file opens; for an `.exe` that runs it.
- **Fix:** Act only if `self.tree.identify_row(event.y)` returns a row.
- **Tests:** `test_double_click_beside_the_rows_does_nothing`

### BUG-11 A download paused just before closing starts again next time
- **Fixed in 1.8.4:** A download you paused stays paused.
- **Where:** `mdi/manager.py:245-246`
- **Steps:** Press Pause, then close MDI before the connections have stopped.
- **Result:** It is saved as "queued" and downloads again on the next start.
- **Fix:** In `shutdown`, leave out downloads whose pause was already requested.
- **Tests:** `test_paused_just_before_closing_stays_paused`

### BUG-12 Pausing a stalled download takes up to 30 s
- **Fixed in 1.8.4:** Pausing closes the connections, so it takes a fraction of a second. While a server hasn't answered at all yet it can still take up to 30 s; the row then says "Pausing…". Videos (yt-dlp) are unchanged.
- **Where:** `mdi/engine.py:674` (blocking read, `TIMEOUT = 30`)
- **Steps:** The server stops sending without closing the connection. Press Pause.
- **Result:** The row keeps saying "Downloading" until the socket times out. Closing MDI then freezes the window for up to 5 s.
- **Fix:** Keep the open responses and close their sockets on pause, or show "Pausing…" at once.
- **Tests:** `test_pausing_a_stalled_connection_is_quick`

### BUG-13 One bad number in Settings silently discards the next one
- **Fixed in 1.8.4:** Each number is read separately.
- **Where:** `mdi/dialogs.py:399-403`
- **Steps:** In Settings clear "Connections per download", change "Downloads at the same time" to 6, Save.
- **Result:** The dialog closes as if saved, but the second number is unchanged.
- **Fix:** Parse each field in its own `try`.
- **Tests:** `test_one_bad_setting_doesnt_discard_the_next`

### BUG-14 Removing a video can delete the same video's new partial files
- **Fixed in 1.8.4:** Clean-up leaves files alone that a download in the list uses, or may use because it is the same video.
- **Where:** `mdi/manager.py:152` (`discard`), `mdi/media.py:238` (`leftovers`)
- **Steps:** Remove an unfinished video, add the same link again within 10 s.
- **Result:** When the undo time ends, the clean-up deletes the new download's partial files, because both share a name.
- **Fix:** In `discard`, skip files that belong to a download still in the list.
- **Tests:** `test_removing_a_video_spares_the_same_video_added_again`

### BUG-15 Ctrl shortcuts don't work with Caps Lock on
- **Fixed in 1.8.4:** The capital letters are bound for Caps Lock.
- **Where:** `mdi/gui.py:103-105` and `:143-145`
- **Steps:** Turn Caps Lock on, press Ctrl+V.
- **Result:** Nothing. Tk reports "V", but only `<Control-v>` is bound. Ctrl+N, Z, A and O are bound the same way. (Tested by sending Tk the real key code with the Caps Lock bit, not by pressing the physical key.)
- **Fix:** Bind the upper-case versions too.
- **Tests:** `test_ctrl_shortcuts_with_caps_lock_on`

### BUG-16 Command line: an older interrupted download blocks the new one
- **Fixed in 1.8.4:** Older entries are paused until you ask for them again.
- **Where:** `mdi/cli.py:25-34`
- **Steps:** `python -m mdi.cli A`, Ctrl+C, then `python -m mdi.cli B`.
- **Result:** A is downloaded first, while B shows "0 B/?" with no explanation.
- **Fix:** Pause every other entry when the command starts.
- **Tests:** `test_cli_downloads_what_was_asked_first`

### BUG-17 Pause, or Remove + Undo, turns a failed download into "Paused"
- **Fixed in 1.8.4:** Only waiting and running downloads can be paused.
- **Where:** `mdi/engine.py:362`
- **Steps:** Select all and press Pause with a failed download in the list; or remove a failed download and undo.
- **Result:** The error, its explanation and its fix button are gone.
- **Fix:** Pause only `QUEUED`, not `ERROR`.
- **Tests:** `test_pausing_a_failed_download_keeps_the_reason`, `test_undo_of_a_failed_download_keeps_the_failure`, `test_pause_button_leaves_a_failed_download_failed`

### BUG-18 Links with `user:password@` fail
- **Fixed in 1.8.4:** Name and password are sent the way browsers do, only to that site. In `mdi.json` they are encrypted, and forgotten once the file is complete. The window doesn't show them.
- **Where:** `mdi/safety.py:44-49`, `mdi/engine.py:156`
- **Steps:** Add `http://me:secret@host/file.zip`.
- **Result:** "Couldn't reach the website" or a similar error after about 14 s of retries.
- **Fix:** Move the credentials into an `Authorization` header, or refuse such links with a clear message.
- **Tests:** `test_link_with_a_user_name_and_password`

### BUG-19 A full disk is reported as "The connection dropped"
- **Fixed in 1.8.4:** Write errors stop the download at once, with advice about the disk.
- **Where:** `mdi/engine.py:619` (all `OSError`s are treated as network errors)
- **Steps:** The disk fills up, or the drive is unplugged, during a download.
- **Result:** Each connection retries for about 2.5 minutes, then the advice blames the connection.
- **Fix:** Catch errors from `fh.write` separately and make them fatal; add an "errno 28 / no space" rule in `advice.py`.
- **Tests:** `test_disk_fills_up_during_the_download`

### BUG-34 The Status column runs past the right edge of the window
- **Fixed in 1.8.4:** The columns fit, and the scrollbar, which was pushed out of view as well, is always visible. A few long messages are still shortened; the full text is below the list.
- **Where:** `mdi/gui.py:84-87` (column widths; only `name` stretches), window size at `:57`
- **Steps:** Open MDI at its default size with a failed download in the list.
- **Result:** The end of the message is cut off ("The file isn't at this address any n"), and there is no horizontal scrollbar. Found on the screenshots of the live run.
- **Fix:** Make the columns fit in 900 px (narrower File or Status start width, Status stretching too).
- **Tests:** `test_all_columns_fit_in_the_window`

## Low

### BUG-20 Words in the file name can trigger the wrong advice
- **Fixed (not released yet):** Quoted file paths are left out before the error text is matched.
- **Where:** `mdi/advice.py:82-84`
- **Steps:** Download `openssl.zip` into a folder you can't write to.
- **Result:** "The site's security certificate couldn't be verified", because the path contains "ssl".
- **Fix:** Match system errors (errno / WinError) first, or remove quoted paths before matching.
- **Tests:** `test_words_in_the_file_name_dont_confuse_the_advice`

### BUG-21 Opening a missing file or folder does nothing
- **Fixed (not released yet):** MDI says that the file or folder doesn't exist any more, or why it couldn't be opened.
- **Where:** `mdi/gui.py:270` (`open_folder`), `:303` (`activate`)
- **Steps:** Move a finished file and press Enter on it; or delete the download folder and click Open folder.
- **Result:** Nothing visible. The folder case only writes to the log.
- **Fix:** Show "The file was moved or deleted" / "This folder no longer exists".
- **Tests:** `test_opening_a_finished_file_that_was_moved_says_so`, `test_open_folder_that_no_longer_exists_says_so`

### BUG-22 Folder deleted while paused: the advice can't work
- **Fixed (not released yet):** The folder is created again and the download continues.
- **Where:** `mdi/advice.py:51` (no rule for errno 2), `mdi/engine.py:503`
- **Steps:** Pause a download whose size is unknown, delete its folder, resume.
- **Result:** "The download stopped unexpectedly" with "Try again", which fails forever.
- **Fix:** Create the folder again in `_prepare`, or map errno 2 to "Choose folder…".
- **Tests:** `test_folder_deleted_while_paused[False]`

### BUG-23 File names sent as raw UTF-8 are garbled
- **Fixed (not released yet):** Plain UTF-8 names are recognised; older Latin-1 names still work.
- **Where:** `mdi/engine.py:193`
- **Steps:** The server sends `filename="résumé.pdf"` as plain UTF-8, as many do.
- **Result:** Saved as `rÃ©sumÃ©.pdf`. Browsers handle this.
- **Fix:** Try `value.encode("latin-1").decode("utf-8")` and keep the original if that fails.
- **Tests:** `test_utf8_name_sent_raw`

### BUG-24 Negative speed after a restart from zero
- **Fixed (not released yet):** Speed measuring starts afresh after a resume or a restart from zero.
- **Where:** `mdi/engine.py:553` (`_samples` survives restarts)
- **Steps:** Pause and resume a download from a server without resume support.
- **Result:** For about 3 s the row shows something like "-2499988 B/s".
- **Fix:** Clear `_samples` in `start()` and never go below 0.
- **Tests:** `test_speed_is_never_negative`

### BUG-25 A speed limit under 0.05 MB/s becomes "no limit"
- **Fixed (not released yet):** Limits keep two decimals, down to 0.01 MB/s. "nan" is ignored.
- **Where:** `mdi/dialogs.py:423`
- **Steps:** Type 0.04 (40 KB/s) as the speed limit.
- **Result:** It is rounded to 0.0, which means unlimited. "nan" becomes 10000.
- **Fix:** Use at least 0.1 (or two decimals) for any positive number; reject `nan`. `manager.py:273` rounds the same way.
- **Tests:** `test_a_tiny_limit_isnt_turned_into_no_limit`, `test_nan_isnt_a_limit`

### BUG-26 Emoji count double for Windows
- **Fixed (not released yet):** Names and notifications are shortened by Windows' own way of counting.
- **Where:** `mdi/engine.py:186`, `mdi/winshell.py:168-169`
- **Steps:** A video or file title with more than about 125 emoji; or a long notification text with emoji.
- **Result:** The file can't be created; the notification is lost with a logged `ValueError`.
- **Fix:** Shorten by UTF-16 length.
- **Tests:** `test_long_names_can_be_created`, `test_notification_with_long_emoji_text`

### BUG-27 Update checks stop if the PC's clock was once ahead
- **Fixed (not released yet):** Damaged or future times count as "never checked".
- **Where:** `mdi/selfupdate.py:87`, `mdi/updater.py:200`
- **Steps:** Start MDI once with the date set years ahead, then correct it. Or damage the `checked` value.
- **Result:** No checks until that date. A `checked` value that isn't a number raises, although `check()` promises it never does.
- **Fix:** Treat a non-number or a time in the future as "never checked".
- **Tests:** `test_check_works_after_the_clock_was_wrong`, `test_ytdlp_check_works_after_the_clock_was_wrong`, `test_check_never_raises_on_a_damaged_state_file`

### BUG-28 Impossible port numbers are accepted
- **Fixed (not released yet):** Impossible ports are refused when the link is added.
- **Where:** `mdi/safety.py:44`
- **Steps:** Add `http://host:99999/x` or `http://host:abc/x`.
- **Result:** Added to the list, then fails after retries.
- **Fix:** Read `p.port` in `check_url`; it raises `ValueError` by itself.
- **Tests:** `test_impossible_port_is_refused_at_once`

### BUG-29 One damaged entry hides the whole list
- **Fixed (not released yet):** Fields with a wrong type fall back to their default, and a row that can't be shown says "Damaged entry" without hiding the others.
- **Where:** `mdi/engine.py:403-407` (`from_dict` doesn't check types), `mdi/gui.py:406`
- **Steps:** An entry in `mdi.json` has `"size": "1000"` (text).
- **Result:** Every refresh fails, so that entry and all after it never appear.
- **Fix:** Check types in `from_dict` (bad entries are already skipped there), and guard each row in `_refresh_rows`.
- **Tests:** `test_one_damaged_entry_doesnt_hide_the_rest`

### BUG-30 Command line crashes after finishing when a Unicode name is piped
- **Fixed (not released yet):** Characters the output can't show are printed as `?`.
- **Where:** `mdi/cli.py:58`
- **Steps:** `python -m mdi.cli URL > log.txt` for a file named `文.bin`.
- **Result:** The file is saved, but the command ends with a traceback and exit code 1.
- **Fix:** `sys.stdout.reconfigure(errors="replace")` at the start.
- **Tests:** `test_cli_output_with_a_unicode_name_in_a_pipe`

### BUG-31 Settings doesn't close with Esc
- **Fixed (not released yet):** Esc closes Settings and Enter saves.
- **Where:** `mdi/dialogs.py:340`
- **Result:** Add, Fix and About close with Esc; Settings doesn't.
- **Fix:** Bind `<Escape>` (and `<Return>` to Save).
- **Tests:** `test_settings_escape_closes_like_the_other_dialogs`

### BUG-32 "Url is empty or too long"
- **Fixed (not released yet):** Only the first letter is changed.
- **Where:** `mdi/dialogs.py:191`, `mdi/flows.py:42`
- **Result:** `str.capitalize()` turns "URL" into "Url".
- **Fix:** Upper-case only the first letter.
- **Tests:** `test_add_error_text_reads_well`
