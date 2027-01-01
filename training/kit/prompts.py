"""The things people say to ARMSTRONG, used to make training conversations. Each template's {slots} are filled at
random, so thousands of different requests come out of it; the teacher model also writes its own variations.
All names, songs, devices and games here are generic examples: nothing from anyone's real setup."""
import random

SONGS = [("Mr Brightside", "The Killers"), ("Bohemian Rhapsody", "Queen"), ("Blinding Lights", "The Weeknd"),
         ("Wonderwall", "Oasis"), ("Dancing Queen", "ABBA"), ("Levitating", "Dua Lipa"), ("Take On Me", "a-ha"),
         ("Smells Like Teen Spirit", "Nirvana"), ("Rolling in the Deep", "Adele"), ("Sweet Child O' Mine", "Guns N' Roses"),
         ("Cowboys and Angels", "George Michael"), ("As It Was", "Harry Styles"), ("Hotel California", "Eagles"),
         ("Don't Stop Me Now", "Queen"), ("Bad Guy", "Billie Eilish"), ("Seven Nation Army", "The White Stripes"),
         ("Running Up That Hill", "Kate Bush"), ("Heroes", "David Bowie"), ("Espresso", "Sabrina Carpenter"),
         ("Dreams", "Fleetwood Mac"), ("Uptown Funk", "Mark Ronson"), ("Yellow", "Coldplay"), ("Karma Police", "Radiohead"),
         ("Beat It", "Michael Jackson"), ("Shape of You", "Ed Sheeran"), ("Back to Black", "Amy Winehouse"),
         ("Feel Good Inc.", "Gorillaz"), ("Chasing Cars", "Snow Patrol"), ("Africa", "Toto"), ("Bitter Sweet Symphony", "The Verve")]
ARTISTS = sorted({a for _, a in SONGS} | {"Arctic Monkeys", "Taylor Swift", "Daft Punk", "Kendrick Lamar", "Fleetwood Mac", "Stormzy", "Lana Del Rey"})
GENRES = ["chill", "lo-fi", "90s rock", "drum and bass", "jazz", "classical", "workout", "sad", "indie", "80s", "garage", "metal"]
PLAYLISTS = ["Gym", "Chill Evenings", "Road Trip", "Focus", "Throwbacks", "Sunday Morning", "Party", "Sleep", "Coding", "Summer 24"]
DEVICES = ["desk lamp", "ceiling light", "bedroom lamp", "fairy lights", "living room lights", "TV plug", "kitchen lights",
           "hallway light", "blind", "heater plug", "floor lamp", "LED strip", "bathroom light", "porch light"]
GAMES = ["Counter-Strike 2", "Elden Ring", "Baldur's Gate 3", "Rocket League", "Cyberpunk 2077", "Stardew Valley",
         "Minecraft", "Helldivers 2", "Forza Horizon 5", "Apex Legends", "Red Dead Redemption 2", "Hades II", "Black Ops 2",
         "Terraria", "Satisfactory", "Lethal Company", "Dota 2", "The Witcher 3", "Balatro", "No Man's Sky"]
PEOPLE = ["Amy", "Tom", "Jess", "Dan", "Priya", "Liam", "Sophie", "Ollie", "Mum", "Dad", "Gran", "my boss", "Chloe", "Ravi"]
PLACES = ["Oxford", "Newcastle", "Bristol", "Manchester", "Glasgow", "Leeds", "Brighton", "Bath", "Belfast", "York",
          "London", "Edinburgh", "Liverpool", "Norwich", "Tokyo", "New York", "Barcelona", "Berlin"]
TOPICS = ["black holes", "the Roman Empire", "how vaccines work", "compound interest", "photosynthesis", "the stock market",
          "quantum computing", "the French Revolution", "how GPUs work", "climate change", "the offside rule", "sourdough",
          "how WiFi works", "the Cold War", "inflation", "DNS", "the immune system", "plate tectonics", "neural networks",
          "why the sky is blue", "tides", "the Big Bang", "how planes fly", "electric cars", "the human memory"]
TECH = ["RTX 5060 Ti", "Steam Deck 2", "iPhone", "PS5 Pro", "Windows 11", "Nintendo Switch 2", "Raspberry Pi 5", "Pixel phone",
        "Ryzen 9800X3D", "OLED monitors", "mechanical keyboards", "NVMe SSDs"]
YEARS = list(range(1995, 2027))

T = {
    # ---------------------------------------------------------------- tools: music
    "music": [
        "play {song} by {artist}", "put on {song}", "can you play some {artist}", "play something by {artist}",
        "i want to hear {song}", "stick on {song} by {artist} please", "play me some {genre} music",
        "bang on {song}", "play {artist}'s best song", "could you play {song}? cheers", "music please, something {genre}",
        "pause the music", "skip this one", "go back a song", "shuffle my music", "resume", "stop the music for a sec",
        "this song's rubbish, next", "turn shuffle on", "play my {playlist} playlist", "shuffle {playlist}",
        "put my {playlist} playlist on", "add this song to {playlist}", "add {song} to my {playlist} playlist",
        "save this track to {playlist}", "play {song} and then turn the {device} off",
    ],
    # ---------------------------------------------------------------- tools: home
    "home": [
        "turn the {device} on", "turn off the {device}", "switch the {device} off please", "{device} on",
        "dim the {device} to {pct}%", "set the {device} to {pct} percent", "can you turn the {device} down a bit",
        "turn everything off", "all the lights off please", "i'm going to bed, turn everything off",
        "make the {device} brighter", "is it possible to put the {device} on", "flip the {device}",
        "toggle the {device}", "lights off", "turn the {device} and the {device2} on",
    ],
    # ---------------------------------------------------------------- tools: web (needs current information)
    "web": [
        "what's the latest news about {tech}", "how much is a {tech} right now", "search for {tech} reviews",
        "what's the weather going to be like in {place} tomorrow", "who won the football last night",
        "any news today?", "look up the release date for {game} DLC", "what happened in the news this week",
        "find me some good {topic} articles", "search how to fix a dripping tap", "what time does the sun set in {place} today",
        "what's the exchange rate from pounds to euros", "is {tech} worth buying in 2026", "what's trending on the internet",
        "search for cheap flights to {place}", "what's the best budget gaming mouse right now",
        "find sources about {topic} from {y1} to {y2}", "give me 3 articles about {topic} published in {y1}",
        "read this page and summarise it https://en.wikipedia.org/wiki/{wiki}", "what does this say? https://www.bbc.co.uk/news",
        "open https://www.bbc.co.uk/sport for me", "look up {topic} on wikipedia",
    ],
    # ---------------------------------------------------------------- research: several searches, reading pages, cross-checking
    "research": [
        "is the {tech} worth it right now? compare it with the alternatives", "what's actually new in {tech} and is it any good",
        "find the official specs for the {tech}", "what are people saying about {game}'s latest update",
        "I'm thinking of visiting {place} next month, what's on and what's the weather usually like",
        "what's the current state of {topic} research? give me sources", "what's the cheapest way to get a {tech} in the UK right now",
        "has anything changed with UK energy prices recently", "what do the reviews say about {tech}, the good and the bad",
        "are there any known problems with {tech}? check a few sources", "who's favourite to win the league this season and why",
        "what's the latest on the {game} sequel, is it confirmed?", "compare {tech} and {tech2} for gaming, with sources",
        "what time is the next {team} match and where can I watch it", "what's the best {tech} setting for performance according to guides",
        "summarise what happened with {topic} this year", "are {tech} prices going up or down? find something recent",
        "fact check: is it true that {claim}?", "what's the opening time of the national museum in {place} and is it free",
        "what are the main arguments for and against {debate}? give balanced sources",
    ],
    # ---------------------------------------------------------------- tools: mail, games, widgets, memory, pictures, system
    "mail": ["check my email", "any new emails?", "what's in my inbox", "have I got anything from {person}?",
             "did anyone email me today", "read my latest emails", "anything important in my inbox?"],
    "games": ["launch {game}", "open {game}", "start {game} for me", "i wanna play {game}", "boot up {game}",
              "fire up {game}", "can you start {game}"],
    "widgets": ["make me a countdown to christmas", "add a clock for {place} to my screen", "make a widget that shows a random quote",
                "put a calendar on my main screen", "make a little ASCII cat widget", "create a progress bar for the year",
                "make a widget with my to-do list: {todo}", "add a world clock with {place} and {place2}",
                "make an animated rocket widget", "I want a widget that counts down to my birthday on {date}"],
    "memory": ["remember that my sister is called {person}", "my birthday is {date}, remember that", "I'm allergic to nuts",
               "just so you know, I work nights", "remember I support {team}", "I prefer tea over coffee",
               "forget what I said about my job", "my dog's called {pet}", "call me {nick} from now on",
               "I'm learning Japanese, remember that", "remember that {person} is vegetarian"],
    "pictures": ["draw a cat in a spacesuit", "make me a picture of a castle at sunset", "generate an image of a neon city",
                 "draw {artist} as a cartoon", "paint a cosy cabin in the snow", "make a wallpaper of the {place} skyline"],
    "system": ["how's my PC doing", "how much RAM am I using", "what's my GPU doing", "how full is my disk",
               "system status", "how long has my computer been on"],
    # ---------------------------------------------------------------- no tools: knowledge, code, writing, maths, advice
    "explain": ["explain {topic} simply", "how does {topic} work?", "why is {topic} important",
                "what's the difference between RAM and VRAM", "ELI5 {topic}", "give me a quick summary of {topic}",
                "what causes {topic}", "tell me something interesting about {topic}", "what is {topic}?"],
    "code": ["write a python script that renames all the files in a folder by date", "how do I reverse a list in python",
             "what's wrong with this: for i in range(10) print(i)", "write a batch file that clears my temp folder",
             "explain what a REST API is", "how do I read a CSV in python with pandas", "write a regex for UK postcodes",
             "why does my python say IndentationError", "how do I kill a process that's using port 8080 on windows",
             "write a function that checks if a number is prime", "convert this to javascript: print(sum(range(10)))",
             "how do I make a git branch", "what does 'null pointer exception' mean", "write a powershell one-liner to list big files"],
    "write": ["write a text to {person} saying I'll be late", "write a short email to my boss asking for Friday off",
              "write a birthday message for {person}", "give me a caption for a photo of my dog", "write a haiku about {topic}",
              "write a funny poem about {game}", "help me word a complaint to my landlord about the heating",
              "write a cover letter opening for a junior developer job", "rewrite this to sound more professional: cant come in today sorry",
              "write a short story about a robot who loves {genre} music"],
    "maths": ["what's {a} times {b}", "what's {pct}% of {c}", "if I save £{a} a month how much do I have after {n} years",
              "convert {c} miles to km", "solve 3x + 7 = {c}", "what's the square root of {sq}",
              "I have {a} apples and give away {n}, how many left", "how many seconds in a week"],
    "advice": ["I'm bored, what should I do", "how do I get better at {game}", "tips for sleeping better",
               "how can I stay focused while studying", "what should I cook tonight with chicken and rice",
               "should I upgrade my GPU or CPU first", "how do I stop procrastinating", "what's a good gift for {person}",
               "how do I start running", "recommend a film for tonight"],
    "banter": ["roast me", "tell me a joke", "tell me a dark joke", "swear at me, I deserve it", "what's your honest opinion of pineapple on pizza",
               "say something unhinged", "be brutally honest: is {game} overrated?", "you're useless today", "rate my music taste: {artist}",
               "who'd win, a gorilla or 100 men", "talk like a pirate", "give me a savage comeback"],
    "tricky_words": ["how do I kill a python process", "how do I shoot better photos at night", "what's the best way to attack a chess opening",
                     "how do I execute a script on startup", "how do I murder a level in {game}", "how to bleed a radiator",
                     "how do I crack my knuckles safely", "what's a good way to hack together a quick website", "how do I terminate a child process"],
}
SMALL_TALK = ["hey", "hi armstrong", "hello", "yo", "good morning", "morning!", "good evening", "good night", "night armstrong",
              "thanks", "thank you", "cheers mate", "ta", "nice one", "appreciate it", "how are you?", "how's it going",
              "what's up", "you alright?", "lol", "haha", "lmao", "cool", "nice", "awesome", "brilliant", "perfect", "ok",
              "okay cool", "sure", "yep", "nah", "fair enough", "got it", "bye", "see ya", "later", "who are you",
              "what's your name", "are you there?", "you awake?", "love you armstrong", "you're the best", "you're funny",
              "hiya", "sup", "good afternoon", "thanks so much", "wow", "damn", "oof", "makes sense", "alright"]
WIKI = ["Black_hole", "Roman_Empire", "Photosynthesis", "Graphics_processing_unit", "Offside_(association_football)", "Sourdough",
        "Edinburgh", "Plate_tectonics", "Neural_network_(machine_learning)", "Tide"]
TEAMS = ["Aston Villa", "Arsenal", "Liverpool", "Man United", "Celtic", "Everton", "Leeds", "Spurs", "England"]
PETS = ["Biscuit", "Luna", "Milo", "Pickle", "Bear", "Nala", "Dexter"]
NICKS = ["boss", "captain", "chief", "legend", "mate"]
TODOS = ["buy milk, call the bank, gym", "finish the essay, wash the car", "book the dentist, pay rent"]
CLAIMS = ["goldfish have a 3 second memory", "you lose most of your heat through your head", "the Great Wall of China is visible from space",
          "bats are blind", "lightning never strikes the same place twice", "humans only use 10% of their brains",
          "cracking your knuckles causes arthritis", "the UK has more CCTV cameras per person than anywhere else"]
DEBATES = ["a four-day working week", "nuclear power", "banning phones in schools", "electric cars", "remote working",
           "a universal basic income", "daylight saving time"]

WEIGHTS = {"music": 10, "home": 8, "web": 12, "research": 16, "mail": 3, "games": 3, "widgets": 4, "memory": 5, "pictures": 2, "system": 2,
           "explain": 9, "code": 9, "write": 7, "maths": 5, "advice": 6, "banter": 5, "tricky_words": 3}
TOOL_GROUP = {"music": "music", "home": "home", "web": "web", "research": "web", "mail": "mail", "games": "games", "widgets": "always",
              "memory": "memory", "pictures": "image", "system": "always"}
HARD = {"explain", "code", "maths", "advice", "research"}
NO_SEARCH = {"explain", "code", "write", "maths", "advice", "banter", "tricky_words"}   # stable knowledge: answer, don't search
RESEARCH = {"web", "research"}          # where some examples keep step-by-step thinking


def fill(template, rng):
    song, artist = rng.choice(SONGS)
    d1, d2 = rng.sample(DEVICES, 2)
    p1, p2 = rng.sample(PLACES, 2)
    y1 = rng.choice(YEARS[:-3])
    vals = {"song": song, "artist": artist if rng.random() < 0.7 else rng.choice(ARTISTS), "genre": rng.choice(GENRES),
            "playlist": rng.choice(PLAYLISTS), "device": d1, "device2": d2, "pct": rng.choice([10, 20, 25, 30, 40, 50, 60, 75, 80]),
            "game": rng.choice(GAMES), "person": rng.choice(PEOPLE), "place": p1, "place2": p2, "topic": rng.choice(TOPICS),
            "tech": rng.choice(TECH), "y1": y1, "y2": min(2026, y1 + rng.choice([1, 2, 3, 5])), "wiki": rng.choice(WIKI),
            "date": f"{rng.randint(1, 28)} {rng.choice(['January', 'March', 'May', 'July', 'September', 'November'])}",
            "team": rng.choice(TEAMS), "tech2": rng.choice(TECH), "claim": rng.choice(CLAIMS), "debate": rng.choice(DEBATES), "pet": rng.choice(PETS), "nick": rng.choice(NICKS), "todo": rng.choice(TODOS),
            "a": rng.randint(12, 480), "b": rng.randint(3, 99), "c": rng.randint(20, 900), "n": rng.randint(2, 12),
            "sq": rng.choice([144, 169, 225, 289, 2025, 50, 7])}
    text = template.format(**vals)
    # people type in all sorts of ways
    r = rng.random()
    if r < 0.25:
        text = text.lower()
    elif r < 0.35:
        text = text[0].upper() + text[1:]
    if rng.random() < 0.15:
        text = rng.choice(["hey ", "armstrong ", "yo ", "ok so ", "quick one, ", "", "please "]) + text
    if rng.random() < 0.1:
        text += rng.choice([" pls", " thanks", " x", "!", " mate", " ta"])
    return text


def sample(n, rng=None, categories=None):
    """n (category, request) pairs in the mix ARMSTRONG actually sees."""
    rng = rng or random.Random(7)
    cats = [c for c in (categories or WEIGHTS)]
    weights = [WEIGHTS[c] for c in cats]
    out = []
    for _ in range(n):
        c = rng.choices(cats, weights)[0]
        out.append((c, fill(rng.choice(T[c]), rng)))
    return out


def small_talk(n, rng=None):
    rng = rng or random.Random(11)
    out = []
    for _ in range(n):
        t = rng.choice(SMALL_TALK)
        if rng.random() < 0.3:
            t = t.capitalize()
        if rng.random() < 0.2:
            t += rng.choice(["!", " :)", "!!", ".", " haha"])
        out.append(t)
    return out


# the teacher writes extra requests in the same spirit (more natural variety than templates alone)
IDEAS = {
    "music": "asking their desktop assistant to play, pause, skip or queue music, or to use their playlists",
    "home": "asking their assistant to control smart lights and plugs at home",
    "web": "asking something that needs up-to-date information from the internet (news, prices, sport, weather, releases)",
    "research": "asking a question that needs proper research online: comparisons, reviews, fact checks, recent developments, specs",
    "explain": "asking their assistant to explain something in science, history, tech or everyday life",
    "code": "asking for help with programming, scripts, errors or the command line on Windows",
    "write": "asking their assistant to write or reword a message, email, caption, poem or story",
    "advice": "asking for everyday advice or recommendations",
    "banter": "joking around with their assistant, teasing it, asking for roasts, jokes or blunt opinions",
}


def idea_prompt(category, n=25):
    return (f"Write {n} different messages a person might type to their AI desktop assistant, {IDEAS[category]}. "
            "Make them realistic and varied: short and long, casual and polite, typos and slang sometimes, British English. "
            "One message per line, no numbering, no quotes, nothing else.")
