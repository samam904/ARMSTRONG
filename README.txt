=====================================================================
  ARMSTRONG  -  a low-memory terminal hub for your own local AI
=====================================================================

INSTALL
  Windows 10/11 : double-click  "Install ARMSTRONG.cmd"
                  (it fetches Python and Ollama with your OK if you don't have them,
                   then walks you through setup; a desktop shortcut is created)
  Linux         : bash install.sh      then run:  armstrong

  Setup asks for a name for your assistant, helps you pick an AI model that fits your
  computer (it shows the RAM / graphics memory each one needs), and offers the optional
  extras: Apple Music (Cider) or Spotify, HOME devices, and email. Skip anything; it's
  all in [SETTINGS] later.

PRIVACY
  Everything you enter (tokens, passwords, devices, playlists, chats) stays on your
  computer: %APPDATA%\ARMSTRONG on Windows, ~/.local/share/armstrong on Linux.
  Passwords and tokens are encrypted with your Windows account (DPAPI) on Windows and
  readable only by you on Linux. The AI runs locally through Ollama.

USING IT
  Type 'help' for every command. Only the first word counts; capitals don't matter.
    search pizza dough    -> AI overview + top 5 results; arrow keys + Enter open a page
                             (pictures become ASCII art); [< BACK] / Esc returns
    mailbox               -> every email account in one list; Enter opens an email on the
                             right, / searches, S saves attachments, Esc goes back
    home                  -> every device by room; Enter on/off, left/right dims,
                             W/C warmer/cooler, A all off
    song beat it          -> numbered results; type 1 to play
    playlist / playlist 2 / playlist 2 songs / queue / skip / play / pause
    add to playlist 1     -> adds what's playing     remove beat it from playlist 1
    play game portal      on lamp 40% / off bedroom / dim lamp 30 / scene movie
  Anything else is a normal conversation with your assistant.
  Keys: Ctrl+S settings, Ctrl+G playlists, F1 help, Ctrl+Q quit.

HOME DEVICES
  IKEA DIRIGERA: press FIND, then CONNECT and the button under the hub. Everything imports.
  Apple Home: Apple only lets its own devices talk to Apple Home, so ARMSTRONG goes through
  Home Assistant (free). Settings > Home devices > Apple Home explains the steps.
  Also: Philips Hue, Home Assistant, the older IKEA TRADFRI gateway, and web-link plugs.

EMAIL
  Gmail, iCloud, Yahoo and most providers, with an app password. Read-only.
  Outlook.com / Hotmail can't be added: Microsoft switched off app passwords for other apps.

WINDOW
  Settings > Startup > Window position puts ARMSTRONG in a corner at a size worked out
  from your screen (Windows; on Linux only X11 with xdotool).

ARMSTRONG'S OWN AI ENGINE (no Ollama)
  Type 'engine setup' (or Settings > AI model > SET UP). ARMSTRONG runs llama.cpp itself
  with a small model for instant replies and a 9B model for everything else, both kept
  loaded. 'engine folder D:\ARMSTRONG' keeps its files on another drive, 'engine unload'
  frees the graphics memory, and 'engine ollama' switches back to Ollama.

DESKTOP APP (optional, Windows)
  Type 'desktop' (or Settings > Updates > GET THE DESKTOP APP) for ARMSTRONG in its own
  window with a tray icon. It runs this same ARMSTRONG underneath, so everything you've
  set up comes with you, and this terminal version keeps working. Its source is in the
  desktop-src folder on GitHub.

NEEDS
  Python 3.10+, about 45 MB of memory for ARMSTRONG itself, plus whatever the AI model
  needs (shown in Settings > AI model). Music needs Cider or the Spotify app.

---------------------------------------------------------------------
FOR WHOEVER DISTRIBUTES ARMSTRONG (updates without reinstalling)
---------------------------------------------------------------------
  1. Put your update address in distribution.json before handing out the installer:
        { "update_url": "https://your.site/armstrong/latest.json" }
  2. For each new version: bump VERSION in armstrong/__init__.py, then
        python tools/make_release.py --base-url https://your.site/armstrong/ --notes "What's new"
     and upload both files from dist/ (the zip and latest.json) to that address.
     To offer the desktop app too, add  --desktop-zip ARMSTRONG-Desktop-<version>.zip
     --desktop-version <version>  and upload that zip as well.
  Installed copies check on start (and with the 'update' command), verify the download's
  SHA-256, swap in the new program without touching anyone's settings, and keep the
  previous version for 'Settings > Updates > GO BACK A VERSION'. Use https.
