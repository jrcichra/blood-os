# PROGRAMS.md — what the menu starts, and what each side lacks

Written against the merged tree (main-new.tar settled under `0eae570`). Browser
excluded: js does it, and neither side's window is a program's concern here.

## How the menu starts an entry

`open_app` in `kernel/desktop.blood` starts **the program** of an entry only
when both hold: `sys.settings.apps_programs` (the `apps programs` setting, off
by default) **and** `bloodos.shell.user_image(prog)` — the image stands in the
machine. Otherwise the entry stands as **the built-in window** of the desk's
own slot. `program_of` names a program for every entry, About among them; the
Browser is the entry whose image stands in no machine, so its entry stands the
built-in window. The `Makefile`'s `USER_PROGS` builds every program named here,
so with `apps programs` on, every entry but the Browser's stands a program.

The programs of the merged tree share the built-ins' logic where the built-in
keeps it in one file the program rides too: Files rides
`kernel/files_app.blood`, Editor `kernel/editor_app.blood`, Pictures
`kernel/viewer.blood`, Paint `kernel/paint.blood`, Settings
`kernel/settings.blood`, Mines `kernel/mines.blood`, Calculator
`kernel/calc.blood`. Terminal and System monitor are the two that are their
own code; what they lack is listed below by function.

## Terminal — program `term`, built-in `term_app`

Since TASK13 point 4 the program (`user/term/main.blood`) rides the shared
file `kernel/term_app.blood` for everything but one thing: `term_cmd` for the
commands, `term_hist_step` for the up and down keys, `term_sel_key`,
`term_sel_now`, `term_sel_text`, `term_select_all`, `term_has_sel` and
`term_copy` for selection and copy, `term_cols` and `push_text` for wrapping,
and `draw_term` for the window. Nothing is copied: one library function each.

What the program keeps for itself is the job runner: `start_job`,
`build_argv`, `split_words`, `take_output`, `finish_job` run an image binary
with two pipes and stand its output out a glyph at a time, and the mapping of
the control bytes the desk stands for ctrl combinations at a program window.
The built-in has none of that: a window of the built-in cannot run a program.

At call level the program now lacks nothing of the built-in, and the built-in
lacks the job runner; the built-in window can go when its slot does.

## Files — program `files`, built-in `files_app`

The program rides `draw_files`, `files_click`, `files_key`, `cd`, `read_dir`,
`join`, `parent_of` over its own seeded tree. It lacks, at call level:

- nothing of the built-in's is left at call level: the program stands
  `files_scroll` with `files_fit_win` (which is `files_rows_fit`) after every
  key and every press, as the built-in window does, so a long directory
  scrolls and the selection stays in sight — twenty downs from the top move
  9812 pixels of the window and the selection stands on the last row shown.

A press asking to open an app or play a sound is noted by the program and
acted by the desk only while the built-in window stands.

## Editor — program `editor`, built-in `editor_app`

No call-level gap: the program rides `draw_editor`, `editor_click`,
`editor_key` and `save_editor`, and stands the clipboard over `sys_clip_put`
and `sys_clip_get`. Its tree is the machine's too, over the `realfs` doors —
the load before any event, the journal after every event and the save on
close — so a note saved in the program stands in the machine's tree; the six
rounds of `savesafe` check it. The only seeding from the program's own files
is the `run` harness of its tests, which has no machine behind it.

The program also names its own window: the title says the file it stands and
the unsaved mark, following Open and Save as, and Pictures names the picture
shown. The name goes over door 56, `win_set_title`, one's own window only:
a length over 256 is refused, text that is not UTF-8 is refused, a pointer
that lies is refused, another program's window is refused, and no control
character stands on the bar. The desk's bar and the task bar follow it.

## About — program `about`, built-in `about` logic

The program (`user/about/main.blood`) stands the same window the desk's slot
stands — the same size, the same title and the seven lines of `about_lines` —
over the calls a program already has: the cpu's name through the cpu door, the
memory through the monitor door's `mem` line and the uptime through the time
door, turned over once a second by the window's timer. There is no call for the
kernel's version or the build date and the built-in line carries neither, so
nothing stands left out. The program rests between wakes: the wait in
`win_event` sleeps it past any slice and only the wake redraws the uptime line.
`apps builtin` still opens the built-in window in the desk's own slot.

## Mines — program `mines`, built-in `mines` logic

The program rides `bloodos.mines.Game` with `draw`, `key`, `click` and
`tick` — the same logic and draw as the window it replaces. It does not call
`level_of` and `height`, which the desk's own window chrome reads.

## Calculator — program `calc`, built-in `calc` logic

The program rides `bloodos.calc.Calc` with `draw`, `key` and `click`, and its
ctrl keys stand over the same three library calls the built-in window makes:
`Calc.text` and `Calc.cut` into the clip and `Calc.paste` out of it. The ctrl
combinations reach a program window as their codes with no character beside
them, which the program reads the way the Terminal program reads its own.

## Pictures — program `pictures`, built-in `viewer`

The program rides `load`, `step`, `draw`, `key`, `set_room`, `is_picture`,
`name` and `tick_anim`, by which an animated picture steps by the clock the
way it does in the built-in window: two shots a moment apart of the program's
window on `/demo/anim.gif` differ in 47085 pixels. What it still lacks of the
viewer's own is `drag` (moving the picture under the pointer) and the `busy`,
`msg` and `title` lines (the status the built-in window stands). The demo
folder now holds a two-frame gif, `anim.gif`, for the viewer to step; a unit
test pins its two frames to the kernel's own decoder.

## Paint — program `paint`, built-in `paint` logic

The program rides `draw`, `click`, `key`, `move_to`, `take_saved`, `set_room`
and `body`, and the pointer's release stands the shape on the canvas by the
built-in window's own `paint.up`: without it a stroke was previewed and then
thrown away. What the program still lacks is the `msg` and `title` lines the
built-in window stands over its canvas.

## Settings — program `settings`, built-in `settings` logic

The program rides `draw`, `click`, `parse_checked` and `to_text`: it reads
the machine's settings text through the settings door and stands `parse_checked`
on it — the function the door itself stands — with the default behind a
malformed text. A click saves through the same door, whose handler sets the
live `sys.settings` and saves the tree file with `Settings.save`, so the
machine's windows and the desk read the change as it happens; two clicks on
the program's window move 117 pixels of it. The `run` harness of the program's
own tests still loads and saves the program's files, for a test with no
machine behind it.

## System monitor — program `sysmon`, built-in `sysmon` logic

The program rides the built-in window's own renderer: `draw` with `mem_text`,
`up_text`, `part_text` and `baseline_at` inside it, over a `Mon` read through
the monitor door, which stands the desk's last sample — the windows' shares
from its tick accumulator and the programs' shares from its runs — as text. A
sample stands in the machine whether or not a monitor window is open, so the
door always has one. The program's window shows the memory, the uptime, the
network, the disk, the windows and the programs with their shares; a press on
the row of this program ends it, the one row a program may end without a door
of its own. Two shots a second apart of the program's window differ in 180
pixels as the uptime turns over.