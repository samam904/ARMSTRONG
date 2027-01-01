"""What changed in each version, newest first. Shown by the PATCH NOTES button and the 'patch notes' command."""

CHANGES = [
    ("1.4.1", [
        "Fixed: 'engine setup' stopped with 'Couldn't find a llama.cpp build for this computer'. llama.cpp now publishes its builds as pre-releases, so GitHub's 'latest release' had no Windows files. ARMSTRONG now looks through llama.cpp's recent releases and takes the newest complete build for your PC (the CUDA build for NVIDIA cards).",
        "If GitHub is limiting requests (this happens a lot on VPNs), the engine set-up now says so in plain words.",
    ]),
    ("1.4.0", [
        "New: ARMSTRONG's own AI engine, no Ollama needed. ARMSTRONG runs llama.cpp itself with two models, the way PewDiePie's Ajax does: a small 0.8B model answers greetings and small talk almost instantly, and a 9B model does everything else (music, home, mail, the web, code). Both stay loaded, so replies start straight away. Type 'engine setup' or use Settings > AI model > SET UP.",
        "Models you already have in Ollama are reused, so there's nothing to download twice. 'engine folder D:\\ARMSTRONG' keeps the engine's files (about 7 GB) on another drive.",
        "Speed boost: with models that support it (Qwen3.5), the main model guesses ahead and checks its guesses, so it writes faster.",
        "Private by design: the engine only listens on your own PC, with a new secret key every time, and has no web page.",
        "Gaming friendly: UNLOAD (or 'engine unload') frees the graphics memory, closing ARMSTRONG frees it too, and with 'While gaming' chosen the main model unloads itself after a few idle minutes. Making a picture frees it first as well.",
        "Ollama still works exactly as before: 'engine ollama' switches back any time.",
        "For making your own ARMSTRONG models: a training kit is in the 'training' folder on GitHub (see its guide).",
        "Fixed: songs that never started. Cider could switch to a song and then sit there paused with no sound (mostly when ARMSTRONG had started it out of sight, which the desktop app does). ARMSTRONG now checks the song is really playing, presses play if it isn't, brings Cider's window up if it still won't start, and tells you what to check instead of saying 'Now playing'. Problems are noted in music.log in your ARMSTRONG folder.",
        "Fixed: an error at the end of the desktop app's start-up loading bar.",
    ]),
    ("1.3.1", [
        "New: the ARMSTRONG desktop app. Type 'desktop' (or use Settings > Updates) to get it: a proper window with a tray icon, in the same green retro style, with every feature. It runs this same ARMSTRONG underneath, so your settings, memories, widgets, music and home set-ups come with you, and this terminal version keeps working too.",
        "The open-anywhere hotkey can open the desktop app or this terminal version (Settings > Start & window in the desktop app).",
        "Update problems are explained in plain words (for example 'the update files weren't found online') instead of 'HTTP Error 404'.",
        "Fixed: two settings saved at the same moment could clash and lose one of them.",
        "Small windows: long greetings like 'GOOD AFTERNOON' keep their ASCII-art look at the smallest size too.",
        "Nothing on the main screen draws on top of anything else now: the home buttons fit small windows (HOME opens the rest), and a widget steps aside when something takes its spot, then goes back when there's room.",
        "A widget that's too big for the window tells you each time it gets hidden, not just the first time.",
    ]),
    ("1.3.0", [
        "The customisation update! Everything about how ARMSTRONG looks is now in one CUSTOMISATION tab in Settings: theme, text alignment, widgets, the start-up screen, the visualizer, names and weather. Jump buttons at the top take you to each part.",
        "Make your own widgets: notes, big banner text, ASCII art, animated art, pictures from your own files, calendars (with your own dates), clocks, world clocks, countdowns, progress bars, rotating quotes, computer stats, command output, web page text, and 'Ask ARMSTRONG' widgets that it writes for you.",
        "A live preview shows your widget as you make it. Pick any widget to edit or delete it.",
        "Describe a widget and ARMSTRONG makes it: in the widget maker, by typing 'widget a tiny rocket animation', or just by asking in chat.",
        "Share widgets: COPY CODE gives you a code a friend can paste into their ARMSTRONG. Codes never include your file paths, and ARMSTRONG warns you before adding a shared widget that runs a command.",
        "New widgets find a free space on the screen by themselves. In small windows the chat always keeps at least half the room, and a widget that's too tall hides until the window is bigger.",
        "Fixed: a long song name no longer runs into the date and weather. It's shortened to fit, and the time left always shows.",
        "Start-up hotkey and window position now live in their own START & WINDOW tab.",
        "Special days: on New Year, Christmas, Easter, Halloween, Valentine's and more, the greeting banner changes and ARMSTRONG wishes you a happy one (UK days too: St David's, Bonfire Night and Boxing Day, which can be switched off). Add your birthday and your own special days in Settings > Customisation.",
        "Small windows keep the ASCII-art greeting (in a smaller font) instead of plain text, with shorter button labels so everything fits.",
    ]),
    ("1.2.9", [
        "ARMSTRONG can now find and start Cider or Spotify wherever it's installed, including the Microsoft Store versions, instead of saying it couldn't find it.",
        "The back, play/pause, skip and shuffle buttons have their own row, just under the RAM and GPU monitors.",
        "Playlist names with emoji no longer knock the grid out of line.",
    ]),
    ("1.2.8", [
        "Playlists are listed most recently played first, not in one long alphabetical list.",
        "Playlists and games now show as a tidy grid of columns, so they're much easier to read. Type a number to pick.",
        "'games' lists every installed Steam game. Type its number to play it.",
        "Cider or Spotify now starts out of sight in the background when it's needed (and when ARMSTRONG opens), so there's no big window to keep open. You can switch this off in Settings > Music.",
        "New: 'music show' brings the music app's window back, and 'music hide' tucks it away again.",
        "Small windows look much tidier: a one-line greeting and a compact top area, so the conversation gets most of the room. Settings uses the whole window too, and long titles wrap instead of getting cut off.",
    ]),
    ("1.2.7", [
        "Web pages read properly: cards (like BBC Food recipes) are one clickable line each instead of a name and 'Dish'",
        "Tables show as tidy grids, captions in italics, bold and italic kept, and line breaks stay in place (addresses, poems)",
        "Cookie banners, menus, share buttons, adverts and hidden text are left out of pages",
        "Clearer ASCII pictures (shapes and edges stand out), and the right pictures are picked: no tracking pixels, logos or blank placeholders",
        "Emails use the same reader, so newsletters laid out with tables read as normal paragraphs",
        "A number you type must be in the game's name, so 'bo2' never launches Black Ops III",
        "Games you haven't installed: ARMSTRONG says so, asks 'Install it? (Y/N)', and opens Steam's install on Y",
    ]),
    ("1.2.6", [
        "Fixed: Ollama looked 'off' on PCs with a proxy (VPN apps, antivirus web shields, work or school setups); ARMSTRONG now talks to it directly",
        "Fixed: an OLLAMA_HOST setting of 0.0.0.0, or one without a port, no longer stops ARMSTRONG finding Ollama",
        "Fixed: Settings > AI model froze for a few seconds while checking Ollama; it now checks in the background",
        "Status messages wrap onto the next line instead of being cut off, and start-up problems say where the details are",
        "Home devices, Cider and a local image server are reached directly too, so a proxy can't get in the way",
        "Setup lists the AI models already on your PC (ALREADY ON THIS PC): pick one with USE THIS ONE and nothing is downloaded",
        "Setup's DOWNLOAD works with one press even when Ollama is off: it starts Ollama, then downloads by itself",
    ]),
    ("1.2.5", [
        "Keep AI models in any folder you like: press BROWSE in Settings > AI model, or type the folder",
        "Folders that already hold your own files get an 'AI models' folder inside, so models never mix with your stuff",
        "Folders ARMSTRONG can't write to (like Program Files) are caught before anything moves",
        "Fixed: starting Ollama no longer opens its app full screen; ARMSTRONG runs just the engine, with no window",
        "Fixed: 'Ollama didn't start' on some PCs; when it really can't start, you're told why and what to try",
        "Downloads carry on by themselves once Ollama has started, instead of asking you to press again",
        "A stuck copy of Ollama is cleared automatically, and Ollama gets up to a minute to start on slower PCs",
        "Models left in Ollama's old folder (from before the models folder changed) are found and moved where Ollama can use them",
        "Give any installed model your own name in Settings > AI model (RENAME)",
        "The fast Heavy models are now the normal ones: if you have the slow 'thinking' version, ARMSTRONG switches by itself",
        "Model downloads show live progress (GB done, speed, time left) on one line instead of seeming stuck at 0%",
    ]),
    ("1.2.4", [
        "Choose which drive AI models live on, right in Settings > AI model, with each drive's free space shown",
        "Models you already have are moved to the new drive for you, one file at a time, so a nearly full drive is fine",
        "Downloads that won't fit are stopped before they start, with a pointer to the drive picker",
        "Settings explains why the installed list is empty (Ollama starting, not installed, or a full drive) instead of just 'none'",
        "Updates are one step: UPDATE (top bar), 'update', or Settings > UPDATE NOW checks GitHub, installs and restarts by itself",
        "When a new version is out, ARMSTRONG tells you on screen and shows an UPDATE button (also checked every 6 hours)",
    ]),
    ("1.2.3", [
        "The open-anywhere hotkey works straight away: a tiny helper waits for your key instead of relying on Windows shortcuts",
        "Pressing the hotkey brings ARMSTRONG to the front if it's already open, instead of doing nothing",
        "F12 is refused with an explanation (Windows keeps it for debuggers), and keys another app uses are reported",
        "Ollama is found wherever it's installed, and started automatically even before a model is chosen",
        "Models already installed in Ollama are picked up: if none was chosen, ARMSTRONG uses one instead of saying 'none'",
    ]),
    ("1.2.2", [
        "Much faster replies on the Heavy models: they now use the version that answers straight away instead of 'thinking' first",
        "If your model thinks before every reply, ARMSTRONG says so and offers 'model fast' to switch",
        "'model' shows which AI you're using; 'model delete old' frees the space of the one you switched from",
    ]),
    ("1.2.1", [
        "ARMSTRONG is listed in Windows Settings > Apps, with its icon and version, so you can uninstall it like any program",
        "New uninstaller: tick exactly what to remove (the program, your settings and memories, each AI model, Ollama, Python)",
        "Shows how much space each one frees; AI models are listed one by one with their sizes",
        "Only offers to remove Python or Ollama if ARMSTRONG installed them, and warns that other apps may use them",
    ]),
    ("1.2.0", [
        "Memory: ARMSTRONG remembers things about you between chats, kept only on your PC (encrypted with your Windows login)",
        "'remember ...', 'memories' and 'forget ...' commands; bigger models can also notice things themselves",
        "Settings > Memory: see, edit, delete or wipe everything he remembers, plus optional smart recall",
        "Memory is locked in any reply that read web pages or email, so nothing can plant or wipe memories",
        "Patch notes: this list, from the PATCH NOTES button or 'patch notes'",
    ]),
    ("1.1.9", [
        "Games get the short names a person would use: 'morrowind', 'skyrim', 'bo3', 'civ', 'valhalla'",
        "Editions, re-release words and publisher names are ignored ('Special Edition', 'Tom Clancy's')",
        "The games list shows each game's short names in brackets",
        "A series name that fits several games ('fallout') asks which one you mean",
    ]),
    ("1.1.8", [
        "Start games with short names: mw2, gta5, cs2, rdr2, bg3, and small typos",
        "Give any game your own nickname ('game nick') or in Settings > Mail & games",
        "When a short name fits two games, you get a numbered list instead of a guess",
    ]),
    ("1.1.7", [
        "New lunar lander icon on the Desktop and Start menu shortcuts",
        "An ARMSTRONG profile in Windows Terminal, with the lander on its tab",
    ]),
    ("1.1.6", [
        "Installer fixes for fresh PCs: tested package versions locked, Python found more reliably",
        "Ollama starts by itself when it's installed but not running",
        "AMD graphics cards are detected for AI model recommendations",
        "Lighter on slower PCs: cheaper GPU readings, AI memory sized to the PC, gentler visualizer",
        "Low disk space warning and a safer uninstaller",
    ]),
    ("1.1.5", [
        "Hotkey box: click it and press the key (F12 works), nothing gets typed",
        "Every start-up frame shows a sample, plus a drop-down with all of them",
        "The start-up screen is centred, whatever art you use",
    ]),
    ("1.1.4", [
        "ARMSTRONG matches your mood: formal when you are, playful when you're being weird",
        "Settings > AI model > Personality to keep him always calm and formal",
    ]),
    ("1.1.3", [
        "Replies sit on the right with a < pointing at them, in a slightly darker colour",
        "The name label above replies is gone",
    ]),
    ("1.1.2", [
        "Window sizes are smaller and wider (about 1.9 times as wide as tall)",
        "Settings: the left arrow jumps into a section's page, Shift+Tab comes back",
        "Function keys like F12 can be the open-anywhere hotkey",
    ]),
    ("1.1.1", [
        "The AI's greeting matches the time of day on the banner",
        "Settings pages scroll with the keyboard (PgUp / PgDn)",
    ]),
    ("1.1.0", [
        "Open-anywhere hotkey (Ctrl + Alt + a key)",
        "New Heavy uncensored AI model option",
        "Find articles from chosen years: 'sources 3 how to make pizza 2008-2012'",
        "The greeting banner changes by itself as the day goes on",
    ]),
    ("1.0.8", [
        "Fixed 'too many requests' errors when reading Wikipedia",
    ]),
    ("1.0.7", [
        "Email connections now check the server's security certificate",
        "Clear guide to app passwords for linking email accounts",
    ]),
    ("1.0.6", [
        "Commands page in neat columns with dotted leaders",
        "Step-by-step setup instructions for email, music and Steam",
        "How-to for the auto-updater",
    ]),
    ("1.0.5", [
        "Much faster replies: no hidden thinking, and the AI stays loaded between messages",
    ]),
    ("1.0.4", [
        "Fixed typing and clicking not working on some PCs (the installer now uses Python from python.org)",
    ]),
    ("1.0.3", [
        "Starting ARMSTRONG from the download folder runs the installer if needed",
    ]),
    ("1.0.2", [
        "Bigger, slanted greeting banner",
        "Accent colour wheel and gradients for themes",
        "Highlighted text is readable on every theme, with its own colour setting",
    ]),
    ("1.0.1", [
        "Jurassic theme (silver, black and teal) and a light mode theme",
        "Accent line under the date and greeting",
    ]),
    ("1.0.0", [
        "First release: a retro terminal AI that runs privately on your PC",
        "Setup wizard, themes, music (Cider / Spotify), home devices, mail, Steam, web search, widgets and a visualizer",
    ]),
]


def text(current=None):
    """The patch notes, newest first; wrapped lines stay lined up under their bullet."""
    from rich.console import Group
    from rich.table import Table
    from rich.text import Text
    from armstrong.core import themes
    t = themes.current()
    parts = []
    for i, (ver, items) in enumerate(CHANGES):
        head = Text(("\n" if i else "") + f"ARMSTRONG {ver}:", style=f"bold {t['primary']}")
        if ver == current:
            head.append("  (you're on this one)", style=t["accent"])
        parts.append(head)
        g = Table.grid(padding=0)
        g.add_column(width=4, no_wrap=True)
        g.add_column(ratio=1)
        for it in items:
            g.add_row(Text("  - ", style=t["accent"]), Text(it, style=t["secondary"] if ver == current else t["dim"]))
        parts.append(g)
    return Group(*parts)
