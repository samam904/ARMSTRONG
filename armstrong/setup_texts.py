"""Help text for setting things up (mail accounts, home hubs). Shared by the terminal app's settings and the desktop app."""


def mail_help_key(addr, is_microsoft):
    """Which help to show for an email address."""
    dom = addr.split("@")[-1].lower() if "@" in addr else ""
    return ("start" if not dom else "gmail" if dom in ("gmail.com", "googlemail.com") else "icloud" if dom in ("icloud.com", "me.com", "mac.com")
            else "yahoo" if dom.startswith("yahoo.") else "microsoft" if is_microsoft(addr) else "other")


MAIL_HELP = {
    "gmail": ("GMAIL: HOW TO GET AN APP PASSWORD",
              "1. Go to myaccount.google.com/security and turn on 2-Step Verification (Google only allows app passwords with it on).\n"
              "2. Go to myaccount.google.com/apppasswords (search 'App passwords' in your Google Account if the link doesn't open).\n"
              "3. Type the name ARMSTRONG and click Create.\n"
              "4. Google shows a 16-letter password. Copy it into 'App password' below (spaces don't matter) and press ADD & TEST.\n"
              "Your normal Gmail password won't work here; that's Google's rule, not ARMSTRONG's."),
    "icloud": ("ICLOUD: HOW TO GET AN APP-SPECIFIC PASSWORD",
               "1. Go to account.apple.com and sign in.\n"
               "2. Open 'Sign-In and Security' > 'App-Specific Passwords' and click 'Generate an app-specific password'.\n"
               "3. Name it ARMSTRONG. Apple shows a password like abcd-efgh-ijkl-mnop.\n"
               "4. Copy it into 'App password' below and press ADD & TEST. Use your @icloud.com address as the email."),
    "yahoo": ("YAHOO: HOW TO GET AN APP PASSWORD",
              "1. Go to login.yahoo.com/account/security.\n"
              "2. Click 'Generate app password' (or 'Manage app passwords'), name it ARMSTRONG and click Generate.\n"
              "3. Copy the password into 'App password' below and press ADD & TEST."),
    "microsoft": ("OUTLOOK / HOTMAIL",
                  "Microsoft no longer lets apps like ARMSTRONG sign in with an app password, so Outlook.com and Hotmail accounts "
                  "can't be added. Tip: in Outlook.com you can forward your mail to a Gmail address and add that instead."),
    "other": ("OTHER PROVIDERS",
              "1. Look in your email provider's security settings for 'app passwords' and create one called ARMSTRONG.\n"
              "   (If they don't have app passwords, your normal password may work.)\n"
              "2. Make sure IMAP access is switched on in your provider's settings (most have it on already).\n"
              "3. Type your address and password below and press ADD & TEST. The server is filled in for you; if signing in fails, "
              "search '<your provider> IMAP server' and type it in."),
    "start": ("HOW TO ADD AN EMAIL ACCOUNT",
              "Type your email address below and the exact steps for your provider (Gmail, iCloud, Yahoo...) appear here.\n"
              "You'll need an 'app password': a separate password made just for ARMSTRONG, which you can cancel any time "
              "without changing your real one."),
}


# kind: (address label, code label or None, name label or None, can FIND, connect button, help)
HOME_FORMS = {
    "dirigera": ("Hub IP address", None, None, True, "CONNECT & IMPORT",
                 "1. Press FIND IT FOR ME (or type the hub's IP: IKEA Home smart app > Hub > Settings).\n"
                 "2. Press CONNECT & IMPORT, then press the action button on the bottom of the hub within 90 seconds.\n"
                 "Every light, plug, blind and scene is imported with its room."),
    "tradfri": ("Gateway IP address", "Security code", None, False, "CONNECT & IMPORT",
                "The security code is printed on the bottom of the gateway. The first time, ARMSTRONG installs a small extra "
                "package for this older gateway. It can fail to install on Windows; if it does, connect the gateway to Home Assistant "
                "and choose Home Assistant here instead."),
    "applehome": ("Home Assistant address", "Long-lived token", None, False, "CONNECT & IMPORT",
                  "Apple only lets iPhones, iPads and Macs talk to Apple Home directly, so ARMSTRONG reaches your Apple Home devices "
                  "through Home Assistant (free: runs on a Raspberry Pi, an old PC or a virtual machine).\n"
                  "1. Matter devices can be in Apple Home and Home Assistant at the same time: in the Home app open the accessory > "
                  "settings > Turn On Pairing Mode, then in Home Assistant go to Settings > Devices > Add device > Matter > "
                  "'It's already in use' > Apple Home and enter that code.\n"
                  "2. Older HomeKit-only accessories can only have one owner: remove them from Apple Home, then add them in Home "
                  "Assistant with the HomeKit Device integration.\n"
                  "3. In Home Assistant: your profile > Security > Long-lived access tokens > Create. Paste it here with Home "
                  "Assistant's address (e.g. http://homeassistant.local:8123) and press CONNECT & IMPORT."),
    "homeassistant": ("Home Assistant address", "Long-lived token", None, False, "CONNECT & IMPORT",
                      "Address like http://homeassistant.local:8123. Token: your profile (bottom left) > Security > "
                      "Long-lived access tokens > Create. Lights, plugs, fans, covers, speakers and scenes are imported with their areas."),
    "hue": ("Bridge IP address", None, None, True, "CONNECT & IMPORT",
            "Press FIND IT FOR ME (or see the Hue app > Settings > Bridges). Press CONNECT & IMPORT, then the round button "
            "on the bridge within 30 seconds."),
    "http": ("ON link", "OFF link", "Name (e.g. Fan)", False, "ADD DEVICE",
             "For a single device with web links (Shelly, Tasmota, WLED, webhooks). Example ON link for a Shelly: "
             "http://192.168.1.50/relay/0?turn=on"),
}

