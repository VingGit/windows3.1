# Profanity and Easter eggs in the Windows 3.1 source

I scanned the original Joliet directory in `Win31.bin` and checked the best hits against the staged files in `build/d`. The language counts come from original CD files identified as text. The two Easter eggs were also checked against the assembled binaries.

Run `python build_win31.py --stage-only` from the repository root to extract the CD files referenced below. The source paths are relative to the repository root.

## The count

| CD area | Text files scanned | Matching lines | Files with matches |
| --- | ---: | ---: | ---: |
| Windows 3.1 | 8,519 | 201 | 128 |
| SONIC multimedia | 507 | 16 | 13 |
| DOS | 174 | 9 | 4 |
| WinHelp | 776 | 32 | 19 |
| CD catalog and README | 2 | 0 | 0 |
| **Total** | **9,978** | **258** | **164** |

The broad search counted 258 lines, including milder phrases such as `screwed up` and `bloody`. The eight profanity families alone matched 175 lines across 106 files. `Fuck` and `shit` forms, including `bullshit`, accounted for 71 lines in 53 files. The broad list shrinks to 180 distinct lines after folding case and normalizing whitespace. These are keyword counts, so copies, comments, strings, and occasional identifiers can all count. The archive had 15,071 files in all.

The [language index](strong-language.tsv), [colorful-comment index](colorful-comments.tsv), and [counts by term and area](scan-summary.json) are in this directory. The indexes give staged paths and original CD line numbers. Some build inputs are copies of one another, and a regenerated staged copy can have a different line layout.

## The swearing worth reading in context

| Find | What the code is doing |
| --- | --- |
| “BIOS is fucking with us - give up” | The swap-file partition checker bails out if a BIOS disk call returns with carry set. The phrase shows up in multiple code paths and in another copy of the partition checker. `build/d/WIN31/win386r/w386cpl/PARTCHK.ASM:599` · `build/d/WIN31/drivers/dos/bambi/doubleb/BADPART.ASM:269` |
| “MAKE BLOODY DAMN SHURE!!!!!” | The swap-file code calls `FlushDOS()`. The exact line occurs ten times. The same directory's `SP.ASM` has 22 matches, 21 of them repeating a grievance about how the `CMACROS` option interacts with the `ParmX` macros. `build/d/WIN31/win386r/w386cpl/SPWIN.C:394` · `build/d/WIN31/win386r/w386cpl/SP.ASM:855` |
| “absolute path? don't fuck with it!” | File Manager's `MessWithRenameDirPath` returns early for a drive root or a path that's already too long. Its initialization also says “turn off critical error bullshit” immediately before setting DOS-style hard errors and open-file errors to fail without their usual boxes. `build/d/WIN31/core/shell/winfile/WFDLGS2.C:1048` · `build/d/WIN31/core/shell/winfile/WFINIT.C:906` |
| “Publisher fucked things up” | The clipboard manager's comment explains the workaround. Publisher supplies that metafile via delayed rendering, so Windows checks it when an application retrieves it. The same file has a much less settled “SHIT! What do we do about ‘private’ formats?” above a handle-management case. `build/d/WIN31/core/user/CBMGR.C:425` · `build/d/WIN31/core/user/CBMGR.C:300` |
| “damn that solar/lunar bullshit anyway...” | Print Manager's Unix-to-DOS timestamp conversion has reached August. July and August both have 31 days, so the short/long month pattern needs a special case. `build/d/WIN31/core/shell/printman/SPOOLAUX.ASM:229` |
| “MAGIC SHIT THAT SAVED MY BALLS” | An attributed, dated comment in the multimedia timer's initializer marks the local heap, atom table, stack pointers, and other startup definitions that keep the C runtime out. The author signs off on the block with a second complaint about the time it took. `build/d/SONIC/timer/LIBINIT.ASM:28` |
| “Random Shit” | Both of the USER subsystem's `WINMISC` assembly files give themselves the same heading. `build/d/WIN31/core/user/WINMISC1.ASM:5` · `build/d/WIN31/core/user/WINMISC2.ASM:5` |
| “RIP those bastards!” | GDI's debug path reports an object being deleted while still selected, or a mismatch in how many device contexts reference it. The comment appears at both diagnostic call sites. `build/d/WIN31/core/gdi/OBJDEL.ASM:179` |
| “You fucked up, not me.” | A kernel SLM source-control record puts this in the free-text note of an `unlock` event, between entries about memory debugging. `build/d/WIN31/core/kernel/LOG.SLM:966` |

## Three ways to swear at runtime

- **A debug message that can actually fire.** The MIDI sequencer's `List_Unlock` emits `**** List code fucked *****` and calls `DebugBreak()` if the list's lock count is already zero. `build/d/SONIC/mciseq/LIST.C:218`
- **A command-line tool that swears and returns success.** WinHelp's B-tree exerciser writes `Fuck!  Error %d inserting record '%s'.` to `stderr` if keyword insertion fails. The next line is `exit(0)`. `build/d/_CD/winhelp/help3.1/src/fs/BB.C:104`
- **A message box left in an inactive branch.** `Craig's Debugging Crap` is the proposed title of a diagnostic dialog in the 386 Control Panel. `#if 1` selects `OutputDebugString` instead of that message box. `build/d/WIN31/win386r/w386cpl/SPWIN.C:163`

## Compatibility, cookies, and other hardware opinions

- **The mouse team owed someone cookies.** `IUpdateWindow` leaves AX set to `0xCDEF` for the older mouse Control Panel, which had come to rely on a nonzero result. The comment says they're doing it even though the other team “didn't send over any cookies.” `build/d/WIN31/core/user/WMUPDATE.C:688`
- **Quarterdeck gets several paragraphs.** The VMM's QEMM compatibility routines explain why Windows works around particular `LOADHI` builds. The author then imagines Quarterdeck's rebuttal and defends the resulting “patchy watchy garbage” on behalf of “Mr. USER.” The routine even has a failure label named `Q5xPukeAndDie`. `build/d/WIN31/win386r/vmm/SYSCTRL.ASM:1267` · `build/d/WIN31/win386r/vmm/SYSCTRL.ASM:1491`
- **The font code has a font complaint.** “I HATE THE WAY FONTS WORK IN WINDOWS!!!” appears twice in GDI's physical-font selection routine, both times where it sets up a font transform. `build/d/WIN31/core/gdi/FINDPFON.ASM:1702`
- **An XGA cursor palette almost had “pukey pink or yukky yellow.”** The display driver author notices Windows hasn't supplied a sprite color and briefly considers the options before settling on white. In the 4-plane driver, finishing a solid pattern fill earns a beer. `build/d/WIN31/drivers/display/8plane/xga/asm/SPRITE.ASM:707` · `build/d/WIN31/drivers/display/4plane/SPECIAL.INC:1842`
- **A Panasonic printer may “puke and die.”** The driver history says large graphics with a lot of white space could trigger it. The workaround strips trailing blanks in graphics mode on that model. `build/d/WIN31/drivers/printers/generic/minidriv/panson24/HISTORY.TXT:3`

## Easter eggs in the build

**Minesweeper's one-pixel mine detector.** Type `XYZZY` while Minesweeper has focus, press `Shift` once, and move over the board. The handler paints the desktop pixel at `(0,0)` black over a mine and white over a safe square. Holding `Ctrl` while moving also works after entering the word, without toggling Shift. The source defines `XYZZY` under `#ifndef DEBUG`, and the assembled `WINMINE.EXE` contains the literal. Escape separately sets `fPanic` and minimizes the game. `build/d/WIN31/apps/games/winmine/MAIN.C:91` · `build/d/WIN31/apps/games/winmine/MAIN.C:560` · `build/d/WIN31/apps/games/winmine/MAIN.C:634` · `build/d/WIN31/apps/games/winmine/MAIN.C:518`

**Watson's hidden About-box credits.** In Program Manager, use **Help → About Program Manager**. Hold `Ctrl+Shift` and double-click the dialog background above and to the left of the registered name. Close and reopen the dialog between attempts. The source calls this a “tickle,” counts only one per opening, shows an animation on the second, and scrolls the credits on the third. The credits include `billg/mikehal/steveb/t-bear` in Special Thanks. I found the two Watson bitmap resources and the credits data resource in the built `SHELL.DLL`. The activation sequence comes from the source. `build/d/WIN31/core/shell/library/WATSON.C:151` · `build/d/WIN31/core/shell/library/WATSON.C:256` · `build/d/WIN31/core/shell/library/messages/usa/WATSON.SRC:104`

**Your Solitaire robot runs on timer 666.** The blue robot back in your screenshot is `BROBOT.DIB` in the resource table. `CARDS.C` also lists two robot animation frames, `ABROBOT1` and `ABROBOT2`. The deck code cycles through them on the 250 ms game timer, whose ID is `666`. The same deck routine calls another back “krazy kastle” and handles an animation interrupted by a menu overlapping it. `build/d/WIN31/apps/games/sol/messages/usa/CARDS.RC:7` · `build/d/WIN31/apps/games/sol/CARDS.C:60` · `build/d/WIN31/apps/games/sol/KLOND.C:524` · `build/d/WIN31/apps/games/sol/SOL.C:282`

## The strangest file on the disc

`LUNCH.N` sits next to the WinHelp compression code and contains 59 mbox-style message separators. It opens with a mock newspaper review of Microsoft Cafeteria 10 and includes a sermon called *The Victory Lunch Broadcast*, the product announcement *New Microsoft Lunch 3.0*, a fake text adventure, and *The Cafeteria at the End of the Campus*. The phrase “The Lunch environment transforms your hunger” is in the Lunch 3.0 announcement. I found no reference to `LUNCH.N` in the neighboring source or makefile, so its role in the directory is uncertain. `build/d/_CD/winhelp/help3.1/src/zeck/LUNCH.N:1` · `build/d/_CD/winhelp/help3.1/src/zeck/LUNCH.N:218` · `build/d/_CD/winhelp/help3.1/src/zeck/LUNCH.N:365` · `build/d/_CD/winhelp/help3.1/src/zeck/LUNCH.N:622`
