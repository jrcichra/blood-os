# MESSAGES.md — every word the desktop and the Terminal say, when, and when it would lie

The question of every row: *when does this appear and is it NOT true then?* A
row whose case is found is repaired, and the repair stands tested; a row whose
case is not found stands with the reason it cannot be false.

| message | where | when it appears | a case where it would be false |
|---|---|---|---|
| `NAME has stopped` | desktop, task bar | a program window closed with its program gone | none found: a window closes with its program only; an ending is an ending, asked or asked-for |
| `TITLE (Not Responding)` | desktop, title bar | a program window that fetched no event for three seconds | **found**: a program sleeping or waiting on its own fetches nothing by choice, and the title said stuck about a program only listening — repaired: a program the scheduler has on its wait list does not wear it; `test/nrline.py` is red without the repair |
| `no sound card` | Terminal, tone plays | the tone door answers ENODEV: the card is not ready | none found: the door answers ENODEV only when `sound_ready` says no |
| `the sound was refused` | Terminal, tone plays | the tone door answers EINVAL: a number out of 20..20000 Hz or 1..10000 ms | none found: the bounds are the door's own |
| `could not run NAME: WORD` | Terminal, run door refuses | the run door answers an errno; the word stands for it | **was found**: the bare number `errno -3` told a person nothing — repaired: `mach.errno_word` speaks the word, and the refusal stands on the serial line too; `test/errnowords.py` |
| `kill: WORD` / `ps: WORD` / `killall: WORD` | Terminal | the door answers an errno | **was found**: bare numbers — repaired to the same words |
| `term: a command is running; wait for it to end` | Terminal, typed line | a console job of the window is still running | none found: the job's end stands in the window before the word can come |
| `term: a command is running, or the line is too long` | Terminal, run path | one of two reasons, hedged in one breath | **was found**: a person could not tell which of the two it was — repaired: the two reasons stand apart, each in its own word |
| `TERM: the command line is too long` | Terminal | the argv will not stand in the job's room | none found: the room is checked before the spawn |
| `NAME ended: code N, M bytes` | Terminal | a console job ended | not false: the code is the program's own word, and PROGRAMS.md stands what the codes mean |
| `not enough memory for this program` | console, and the task bar for code 3 | a spawn or a window refused for want of frames | **was found and repaired by the leader before this task**: a plain failure with code 1 told the person a memory lie; only code 3 and a refused window stand it now |
| `not loaded` | shell, and the Terminal's reasons | an image the shell cannot stand in the machine | none found: the word stands for exactly that |
| `cd: no such directory`, `unknown command: X`, `kill: no such program` | Terminal | the word is not there | none found: each stands for its own absence |

`realfs.why` stands the file errors as words in the Terminal's file mouths;
`mach.errno_word` stands the door errnos the same way, and the units of
`user/lib` hold the two tables together.
