# MDI Downloader test plan

App: MDI Downloader, a small Tkinter download manager for Windows (files over
HTTP plus video sites through yt-dlp). Start command: `python -m mdi`.

Run: `.venv\Scripts\python -m pytest` (see "How the suite works" at the end).
Status: **T** tested · **B** tested and exposes a bug (see BUGS.md) ·
**L** checked in the live run only · **N** not testable here (reason given).

## 1. Windows, dialogs and controls

| ID | Item | Behaviours to test | Status | Tests |
|---|---|---|---|---|
| W1 | Main window | builds, columns, sizes, title, hints when empty / idle | T | `test_empty_window`, `test_missing_icons_dont_stop_the_app` |
| W2 | Add URL button | opens dialog, clipboard link prefilled, junk ignored | T | `test_add_button_and_keys_prefill_the_clipboard` |
| W3 | Resume button | paused and failed go on; completed ignored; nothing selected | T | `test_pause_and_resume_buttons`, `test_buttons_with_nothing_selected` |
| W4 | Pause button | running and queued stop; completed untouched; failed stays failed | T | `test_pause_and_resume_buttons`, `test_pause_button_leaves_a_failed_download_failed` |
| W5 | Remove button | row goes, Undo appears, list saved, nothing selected, double click | T | `test_remove_then_undo_with_keys`, `test_buttons_with_nothing_selected`, `test_two_clicks_on_every_button_with_a_running_download` |
| W6 | Open folder button | completed: reveal; unfinished: folder; none: default; folder gone | T | `test_open_folder`, `test_open_folder_that_no_longer_exists_says_so` |
| W7 | Settings button | opens dialog with current values | T | `test_settings_and_about_buttons` |
| W8 | About button | opens dialog | T | `test_settings_and_about_buttons` |
| W9 | List | rows, numbers, percent, speed, status text, colours, Unicode names, sorting of refresh | T | `test_rows_show_each_state`, `test_all_columns_fit_in_the_window`, `test_unnamed_download_shows_its_link`, `test_finished_video_shows_100_percent_after_reopening`, `test_one_damaged_entry_doesnt_hide_the_rest`, `test_scrollbar_is_visible`, `test_pausing_shows_until_it_has_stopped`, `test_password_isnt_shown` |
| W10 | List double-click | open / fix / start; on header or empty space; file missing | T | `test_double_click_opens_a_finished_file`, `test_double_click_beside_the_rows_does_nothing`, `test_enter_on_each_state`, `test_opening_a_finished_file_that_was_moved_says_so`, `test_a_file_that_wont_open_is_explained` |
| W11 | Detail label and bar | selection, error advice, segments, media, completed | T | `test_detail_area` |
| W12 | Status bar | active count, speed, limit, notes | T | `test_rows_show_each_state`, `test_limit_in_the_status_bar`, `test_status_notes` |
| W13 | Undo link | click restores, times out, second removal, double click | T | `test_undo_link_click`, `test_undo_expires_and_the_part_file_goes`, `test_second_removal_finalizes_the_first` |
| W14 | HD video link | shown when helpers are missing; ask, progress, success, failure | T | `test_helper_link`, `test_helper_failure` |
| W15 | Update link | shown when newer; cancel, progress, failure, install, launch failure | T | `test_update_link_appears_by_itself`, `test_update_cancelled`, `test_update_downloads_installs_and_closes`, `test_update_download_failure`, `test_installer_that_wont_start_is_reported`, `test_downloads_go_on_if_the_installer_wont_start` |
| W16 | Window close | confirm when active, cancel, saves, undo pending | T | `test_closing_with_active_downloads_asks`, `test_closing_idle_doesnt_ask_and_finishes_a_removal` |
| D1 | Add: URL, Save to, File name, Connections, … , Start, Cancel | valid, empty, invalid, Unicode, huge, out-of-range | T | `test_add_with_every_field`, `test_add_refuses_and_stays_open`, `test_add_connections`, `test_add_blank_folder_uses_the_default`, `test_add_browse`, `test_add_cancel_and_escape`, `test_add_error_text_reads_well`, `test_usual_ports_are_accepted` |
| D2 | Add: Quality box | only for video links, starts at Best, passed on | T | `test_quality_box`, `test_quality_appears_once_the_site_list_has_loaded` |
| D3 | Add: playlist checkbox | only for playlists; success, empty, failure, cancel, double Start | T | `test_playlist_option`, `test_playlist_failure_and_cancel`, `test_playlist_is_read_off_the_window_thread` |
| D4 | Fix dialog: action button, Close | each of the 7 actions and "no action" | T | `test_fix_retry`, `test_fix_new_link`, `test_fix_folder`, `test_fix_start_over`, `test_fix_video_setup`, `test_fix_update_ytdlp`, `test_fix_js_helper`, `test_fix_without_a_remedy`, `test_fix_close_and_escape`, `test_unknown_fix_does_nothing` |
| D5 | Settings: 5 fields, …, Save, Cancel | valid, clamped, invalid, blank, cancel, persistence | T | `test_settings_save_and_persist`, `test_settings_cancel_changes_nothing`, `test_settings_are_clamped`, `test_one_bad_setting_doesnt_discard_the_next`, `test_settings_browse`, `test_parse_limit`, `test_a_tiny_limit_isnt_turned_into_no_limit` |
| D6 | About: version, Check for updates, link, Close | newer, latest, offline, closed while checking | T | `test_about`, `test_about_check`, `test_about_closed_while_checking` |
| D7 | "Already running" message | second start with and without links | T | `test_second_start_hands_over_links` |

## 2. Keyboard

| ID | Key | Status | Tests |
|---|---|---|---|
| K1 | Ctrl+V, Ctrl+N: Add dialog (also with Caps Lock on) | T | `test_add_button_and_keys_prefill_the_clipboard`, `test_ctrl_shortcuts_with_caps_lock_on` |
| K2 | Ctrl+Z: undo | T | `test_remove_then_undo_with_keys` |
| K3 | F1: shortcuts help | T | `test_f1_help` |
| K4 | Delete: remove | T | `test_remove_then_undo_with_keys` |
| K5 | Shift+Delete: delete files, confirm yes / no | T | `test_shift_delete` |
| K6 | Space: pause / resume toggle | T | `test_space_toggles`, `test_toggle_plan` |
| K7 | Enter: open / fix / start | T | `test_enter_on_each_state` |
| K8 | Ctrl+A, Esc: select all / none | T | `test_select_all_none_and_arrows` |
| K9 | Ctrl+O: open folder | T | `test_open_folder` |
| K10 | Down / Up with nothing selected | T | `test_select_all_none_and_arrows`, `test_arrows_in_an_empty_list` |
| K11 | Dialogs: Enter and Esc; Enter while Cancel / Close has the focus | T | `test_double_enter_adds_once`, `test_enter_on_the_cancel_button_doesnt_start`, `test_fix_enter_on_close_doesnt_run_the_fix`, `test_settings_escape_closes_like_the_other_dialogs`, `test_settings_keys_work_without_clicking_first` |

## 3. Files, network and system operations

| ID | Operation | Behaviours to test | Status | Tests |
|---|---|---|---|---|
| F1 | Probe and headers | size, ranges, 206/200/416, redirects, file names, HTML | T | `test_servers_with_fewer_features`, `test_redirect_is_followed_and_named_after_the_target`, `test_redirect_to_other_protocols_is_refused`, `test_redirect_loop_ends`, `test_name_from_headers`, `test_html_without_yt_dlp_is_explained`, `test_login_in_the_link`, `test_what_is_sent_for_a_unicode_link`, `test_host_name_that_cannot_exist_is_refused` |
| F2 | Segmented download | integrity at boundary sizes, splits, empty, no length, no ranges | T | `test_boundary_sizes_arrive_intact`, `test_any_number_of_connections`, `test_slow_part_is_split_and_still_intact`, `test_next_segment_splits_the_biggest_piece`, `test_small_remainders_are_not_split` |
| F3 | Retry and back-off | 5xx, 429 on some / on all, dropped connection, wrong range, changed file | T | `test_busy_server_is_retried`, `test_refusals_fail_at_once`, `test_dropped_connections_continue_where_they_stopped`, `test_all_connections_told_to_slow_down_at_once`, `test_giving_up_a_piece_keeps_the_last_connection`, `test_range_reply_for_another_offset_is_refused`, `test_server_stops_accepting_ranges_midway` |
| F4 | Pause / resume / crash resume | progress kept, part file gone, changed on server | T | `test_pause_and_resume_keep_the_bytes`, `test_resume_after_restart_from_saved_state`, `test_file_changed_while_paused_starts_over`, `test_part_file_deleted_while_paused`, `test_shortened_part_file_isnt_trusted`, `test_pausing_while_the_first_connection_is_retried`, `test_pausing_a_stall_never_looks_finished` |
| F5 | File naming | reserved, long, Unicode, emoji, spoofing, clashes, two at once | T | `test_sanitize_filename`, `test_long_names_can_be_created`, `test_utf8_name_sent_raw`, `test_existing_files_are_never_overwritten`, `test_two_downloads_of_the_same_name_at_once`, `test_many_downloads_of_one_name`, `test_name_taken_after_the_part_file_was_deleted`, `test_file_appearing_during_the_download`, `test_latin1_name_sent_raw`, `test_shortening_never_splits_an_emoji` |
| F6 | Disk errors | no space before / during, folder gone, denied, target locked | T | `test_not_enough_space`, `test_folder_that_cannot_be_created`, `test_folder_deleted_while_paused`, `test_disk_fills_up_during_the_download`, `test_target_locked_at_the_very_end`, `test_part_file_locked_by_another_program`, `test_write_errors_arent_blamed_on_the_connection`, `test_folder_deleted_while_paused_is_made_again` |
| F7 | `mdi.json` load / save | round trip, corrupt, wrong types, locked, denied, crash mid-save | T | `test_everything_survives_a_restart`, `test_corrupt_state_starts_empty_and_is_kept`, `test_one_bad_record_doesnt_lose_the_others`, `test_list_locked_at_start_isnt_lost`, `test_locked_list_comes_back_by_itself`, `test_locked_while_saving_is_retried`, `test_crash_while_writing_keeps_the_old_list`, `test_state_path_that_cannot_be_written`, `test_password_in_a_link_is_encrypted_and_forgotten`, `test_the_queue_can_go_on_after_shutdown`, `test_a_wrong_type_doesnt_lose_the_entry` |
| F8 | Cookies at rest and in transit | encrypted, forgotten, not sent to other hosts | T | `test_cookies_are_encrypted_on_disk_and_forgotten`, `test_cookies_stay_with_their_site`, `test_old_yt_dlp_never_sees_cookies`, `test_protect_round_trip`, `test_same_site_in_both_spellings_keeps_cookies` |
| F9 | Inbox (browser requests) | good, bad, huge, many | T | `test_inbox`, `test_inbox_is_taken_in_batches`, `test_browser_request_brings_the_window_back` |
| F10 | Native-messaging host | framing, limits, origin, launch | T | `test_native_message_framing`, `test_native_host_requests`, `test_native_host_process_checks_the_caller`, `test_launch_falls_back_when_breakaway_is_forbidden` |
| F11 | Instance lock | second instance, released on close | T | `test_instance_lock`, `test_second_start_hands_over_links` |
| F12 | Queue / scheduler | parallel limit, order, survives errors | T | `test_parallel_limit_and_order`, `test_a_failure_doesnt_block_the_queue` |
| F13 | Speed limiter | rate, pause interrupts, off | T | `test_limiter_holds_the_rate_and_pause_interrupts`, `test_apply_limit`, `test_small_saved_limits` |
| F14 | yt-dlp download | progress, pause, naming, playlist, failures, leftovers | T | `test_video_success`, `test_video_pause`, `test_video_failures_are_explained`, `test_playlist_link_takes_the_first_video`, `test_leftovers`, `test_formats_are_valid_for_yt_dlp`, `test_removing_a_video_spares_the_same_video_added_again`, `test_cleanup_waits_for_no_names_when_the_video_was_added_again`, `test_video_progress_from_an_older_version` |
| F15 | yt-dlp updater | due / not due, verify, bad zip, clock and corrupt state | T | `test_ytdlp_update_and_activation`, `test_bad_ytdlp_downloads_are_rejected`, `test_damaged_ytdlp_copy_isnt_used`, `test_broken_ytdlp_copy_is_dropped_for_good`, `test_ytdlp_check_works_after_the_clock_was_wrong` |
| F16 | MDI self-update | due / not due, verify, clock and corrupt state, launch | T | `test_new_version_is_found_once_a_day`, `test_tampered_releases_are_refused`, `test_installer_with_changed_bytes_is_refused`, `test_check_works_after_the_clock_was_wrong`, `test_check_never_raises_on_a_damaged_state_file`, `test_launch_uses_the_silent_arguments` |
| F17 | Helpers (ffmpeg, Deno) install | verify, partial failure | T | `test_failed_second_helper_keeps_the_first`, `test_get_reports_progress_and_limits` |
| F18 | Clipboard watch | offers, repeats, off / on, junk | T | `test_copied_link_offer`, `test_what_the_clipboard_watch_offers` |
| F19 | Notifications | texts, long and emoji text, clicks | T | `test_finish_and_failure_notify`, `test_no_notification_while_the_window_is_in_front`, `test_notification_with_long_emoji_text`, `test_notification_clicks`, `test_notifications` |
| F20 | Command line `mdi.cli` | success, failure, Ctrl+C, resume, other queued items, Unicode output | T | `test_cli_success`, `test_cli_failure_and_bad_link`, `test_cli_ctrl_c_then_resume`, `test_cli_downloads_what_was_asked_first`, `test_cli_output_with_a_unicode_name_in_a_pipe` |
| F21 | Browser registration `mdi.install` | files and registry keys written and removed | T | `test_browser_registration`, `test_is_installed`, `test_app_identity_registry_calls` |
| F22 | `main()` start-up | links as arguments, updates scheduled, second instance | T | `test_start_with_links`, `test_installed_app_checks_for_updates_at_start`, `test_second_start_hands_over_links` |
| F23 | Mark of the Web | written, redacted, unsupported disk | T | `test_zone_mark_has_no_secrets`, `test_zone_mark_on_a_missing_file` |
| F24 | Error advice | each rule, paths that contain rule words | T | `test_words_in_the_file_name_dont_confuse_the_advice`, `test_every_action_has_a_label` |
| F25 | Log | rotates, no secrets | T | `test_log_rotates`, `test_scheduler_starts_and_logs_failures` |

## 4. Workflows, persistence, responsiveness

| ID | Item | Status | Tests |
|---|---|---|---|
| J1 | Paste, download, finish, open | T | `test_journey_paste_download_open` |
| J2 | Download, pause, close, reopen, resume, intact file | T | `test_journey_pause_close_reopen_resume` |
| J3 | Fail (404), fix with a new link, finish | T | `test_journey_fix_a_dead_link` |
| J4 | Remove while downloading, undo, finish | T | `test_journey_remove_while_running_then_undo` |
| J5 | Remove while downloading, let it expire, partial file gone | T | `test_undo_expires_and_the_part_file_goes`, `test_remove_waits_and_cleans` |
| J6 | Close mid-download, reopen, continues by itself | T | `test_journey_close_mid_download_and_reopen`, `test_running_download_continues_next_time` |
| J7 | Pause then close at once: still paused next time | T | `test_paused_just_before_closing_stays_paused` |
| J8 | Close while the first connection is being retried: continues next time | T | `test_closing_while_the_server_is_busy_continues_next_time` |
| J9 | Same link added twice at once | T | `test_two_downloads_of_the_same_name_at_once` |
| J10 | Actions out of order: resume a running one, pause twice, remove twice, undo with nothing | T | `test_two_clicks_on_every_button_with_a_running_download`, `test_resume_pressed_while_still_stopping` |
| R1 | Window stays responsive with thousands of rows | T | `test_thousands_of_rows_refresh_quickly` |
| R2 | Adding a large playlist doesn't freeze the window | T | `test_adding_a_big_playlist_doesnt_freeze_the_window` |
| R3 | Pausing a stalled download is quick | T | `test_pausing_a_stalled_connection_is_quick` |
| R4 | Closing with a stalled download is bounded | T | `test_closing_with_a_stalled_download_is_bounded` |
| R5 | Background threads never touch widgets | T | `test_background_threads_never_touch_widgets` |
| R6 | Slow dialog work (playlist, update check) runs off the window's thread | T | `test_run_in_background`, `test_playlist_is_read_off_the_window_thread`, `test_about_closed_while_checking` |

## 5. Not covered by automated tests

| Item | Why |
|---|---|
| Real YouTube and other video sites | Tests may not use the network, and sites change. yt-dlp is replaced by a stand-in with the same calls; the format strings are checked against the real yt-dlp. |
| Real GitHub update, installing, reopening | Needs a release and an installed copy. `tools/smoke_test.py` covers installing in CI; the update click itself is only tested up to starting the installer. |
| How notifications, taskbar progress and file icons look | Drawn by Windows. The calls are tested with the system call replaced. |
| Physical Caps Lock key, high-DPI screens, screen readers | Needs hardware or a person. |
| Links to hosts with non-English names, HTTPS certificate errors | Needs DNS / a certificate authority; only the texts for those errors are tested. |
| Power loss while writing | Can't be simulated safely. A crash while saving the list is tested. |
| `extension/` (browser part) | Parked. The native-messaging side it talks to is tested. |
| `tools/` (build, icon, release scripts) | Developer tools, not part of the running app; checked by the release workflow. |

## How the suite works

- `tests/conftest.py` points `%APPDATA%` and `%LOCALAPPDATA%` at a temporary
  folder before MDI is imported and blocks every host except this PC.
- `tests/qa/conftest.py` has a local file server with programmable faults and
  a fixture that opens the real window. Any callback error, logged error or
  widget call from another thread (in the guarded test) fails the test.
- The clipboard, message boxes, file pickers, Explorer, the registry and
  notifications are replaced, so nothing blocks and nothing on the PC changes.
- Windows open briefly and take the keyboard focus. Don't type during a run.
- No application code was changed to make these tests possible.

Set up once:

    python -m venv .venv
    .venv\Scripts\python -m pip install -r requirements-test.txt

Run everything with branch coverage (about 5 minutes):

    .venv\Scripts\python -m pytest --cov=mdi --cov-branch --cov-report=term-missing

The older `python -m unittest discover -s tests -t .` still works and runs
only the original 187 tests.
