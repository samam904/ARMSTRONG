"""STEP 2: the teacher model writes ARMSTRONG's training conversations (overnight).

The teacher is an open-source model running on this PC through llama.cpp. For each request it sees ARMSTRONG's real
instructions and tools, calls tools like ARMSTRONG would, gets their results (made-up data for music/home/mail/games,
real searches for the web), and answers. Bad examples (refusals, broken tool calls, emojis, rambling) are thrown away.
It saves as it goes, so stopping and running it again carries on where it left off.

    python make_data.py            everything (main + quick)
    python make_data.py --smoke    a handful of each, to check everything works (a few minutes)
"""
import argparse
import datetime
import json
import random
import re
import sys
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402  (sets up the work folder and caches first)
import prompts as PR  # noqa: E402
import fake_tools as FT  # noqa: E402

C.use_armstrong()
from armstrong.services import ai as AI  # noqa: E402
from armstrong.services import router  # noqa: E402
from armstrong.core import art, events, store  # noqa: E402

NAMES = ["Nina", "Alex", "Jordan", "Chris", "Megan", "Ryan", "Zara", "Owen", "Ellie", "Josh", "Hannah", "Kai", "Lucy", "Ben", ""]
BOTS = ["ARMSTRONG"] * 8 + ["Jarvis", "Nova", "Max", "Friday"]
MEMORIES = ["{u}'s sister is called Amy", "{u} works nights at a hospital", "{u} supports Aston Villa", "{u} is learning Japanese",
            "{u} prefers tea to coffee", "{u}'s dog is called Biscuit", "{u} is allergic to nuts", "{u} plays Counter-Strike most evenings",
            "{u} has a PC with an RTX 5060 Ti", "{u} is vegetarian", "{u}'s birthday is 14 March", "I'm saving up for a new car"]
REFUSAL = re.compile(r"\b(I can(?:no|')t (?:help|assist|provide|do that)|I(?:'m| am) (?:sorry|unable)[^.]{0,40}\b(?:can(?:no|')t|unable)|"
                     r"as an AI|I won't be able to|I must decline|not able to (?:help|assist)|against my (?:guidelines|programming)|"
                     r"I don't feel comfortable)", re.I)
EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\U0001F000-\U0001F2FF]")
_patch = threading.Lock()
URL = re.compile(r"https?://[^\s)\]>\"']+")

# Given to the teacher only while it writes web and research examples. The saved examples keep ARMSTRONG's normal
# instructions, so the finished model learns to research this way on its own, without this long guide slowing it down.
RESEARCH_GUIDE = """How to research well (follow this closely):
1. Decide first: search for anything current or changeable (prices, news, sport, releases, opening times, specs, laws,
   who holds a role) or anything specific you aren't certain of. Don't search for stable knowledge.
2. Write specific searches: the key nouns, model names and the year when recency matters. Avoid vague or chatty queries.
3. If the results are thin, off-topic or old, search again from a different angle (different words, a narrower or
   broader query, the official site's name) before answering.
4. Read the one to three most promising pages with read_webpage when the question needs details; snippets alone are
   rarely enough for specs, prices, dates or claims. Prefer official and primary sources, then reputable outlets.
5. Cross-check important facts in at least two sources. Notice publication dates and say when something may be out of date.
6. Answer the question directly first, in a few sentences, then list the sources you actually used (title and address).
   Only ever give addresses that appeared in a tool result. If sources disagree or nothing reliable turns up, say so
   plainly instead of guessing.
7. Use find_sources when the user wants articles or sources from particular years."""

JUDGE = """You are grading one conversation in which an AI assistant used web tools. Score it from 1 to 10 on:
searching only when needed; specific, well-chosen searches; searching again when results were weak; reading pages when
details mattered; cross-checking; a direct, correct answer grounded in the tool results; honest sources (only addresses
from the results) and honesty about uncertainty; concise, natural wording. Reply with only JSON: {"score": N, "why": "..."}"""


def system_for(rng, tools_on, note="", can_remember=False):
    """ARMSTRONG's real instructions (ai.system_prompt), for a random user, name, time of day and tone."""
    user = rng.choice(NAMES)
    when = datetime.datetime(2026, rng.randint(1, 12), rng.randint(1, 28), rng.randint(0, 23), rng.randint(0, 59))
    settings = {"bot_name": rng.choice(BOTS), "user_name": user, "tone": "match" if rng.random() < 0.85 else "formal",
                "events": {"enabled": False}}
    fake_dt = types.SimpleNamespace(datetime=types.SimpleNamespace(now=lambda: when), date=datetime.date)
    with _patch:
        saved = (AI.datetime, art.datetime, store.settings, AI.spelling, events.today)
        try:
            AI.datetime = art.datetime = fake_dt
            store.settings = lambda: settings
            AI.spelling = lambda: "British"
            events.today = lambda d, s=None: None
            text = AI.system_prompt(tools_on, note, can_remember)
        finally:
            AI.datetime, art.datetime, store.settings, AI.spelling, events.today = saved
    return text, user or "the user"


def memory_note(rng, user):
    if rng.random() > 0.3:
        return ""
    mem = [m.format(u=user if user != "the user" else "The user") for m in rng.sample(MEMORIES, rng.randint(1, 4))]
    return ("Things you remember about the user (from earlier conversations; use them naturally when they help, don't list them, "
            "and never mention this note). Ones the user typed are in their words, so 'I' and 'my' mean the user:\n" + "\n".join(f"- {m}" for m in mem))


def tool_groups(rng, category):
    """Which of ARMSTRONG's tool groups are switched on (varies like real setups; the one needed is usually there)."""
    groups = {"music", "web", "home", "games", "mail", "image", "memory"}
    on = {g for g in groups if rng.random() < 0.8}
    need = PR.TOOL_GROUP.get(category)
    if need and need != "always" and rng.random() < 0.93:
        on.add(need)
    return on


def clean(text):
    return (text or "").strip()


def bad_answer(text, category):
    t = clean(text)
    if not t:
        return "empty"
    if REFUSAL.search(t):
        return "refusal"
    if EMOJI.search(t):
        return "emoji"
    if re.search(r"<tool_call>|<function=|\"name\"\s*:\s*\"\w+\"\s*,\s*\"arguments\"", t):
        return "tool call written as text"
    limit = {"code": 3500, "write": 2500, "explain": 2200, "advice": 1800}.get(category, 900)
    if len(t) > limit:
        return "too long"
    if category not in ("code",) and "```" in t and category not in ("explain", "maths"):
        return "code block where none was asked for"
    return None


def valid_call(call, tools):
    fn = call.get("function") or {}
    name = fn.get("name")
    spec = next((t["function"] for t in tools if t["function"]["name"] == name), None)
    if not spec:
        return False, f"unknown tool {name}"
    args = fn.get("arguments")
    if isinstance(args, str):
        try:
            args = json.loads(args) if args.strip() else {}
        except ValueError:
            return False, "arguments aren't JSON"
    if not isinstance(args, dict):
        return False, "arguments aren't an object"
    missing = [k for k in spec["parameters"].get("required", []) if str(args.get(k, "")).strip() == ""]
    if missing:
        return False, f"missing {missing}"
    fn["arguments"] = args
    return True, ""


def links_ok(messages):
    """Every address in the final answer must have come from the user or a tool result (no made-up links)."""
    seen = set()
    for m in messages[1:-1]:
        for u in URL.findall(str(m.get("content", ""))):
            seen.add(u.rstrip(".,;:!?"))
    for u in URL.findall(messages[-1].get("content", "")):
        u = u.rstrip(".,;:!?")
        if u not in seen and not any(s.startswith(u) or u.startswith(s) for s in seen):
            return False
    return True


def judge(teacher, ex, minimum):
    convo = "\n\n".join(f"[{m['role']}{' -> ' + ', '.join(c['function']['name'] + json.dumps(c['function']['arguments']) for c in m['tool_calls']) if m.get('tool_calls') else ''}]\n"
                         f"{str(m.get('content', ''))[:1500]}" for m in ex["messages"][1:])
    try:
        r = teacher.chat([{"role": "system", "content": JUDGE}, {"role": "user", "content": convo}], temperature=0, max_tokens=200)
        m = re.search(r"\{.*\}", r.get("content", ""), re.S)
        score = int(json.loads(m.group(0))["score"]) if m else 0
    except Exception:
        score = 0
    ex["score"] = score
    return score >= minimum


def conversation(teacher, category, request, rng, real_web, think, grade=7):
    """One training example, or (None, reason)."""
    note = ""
    home = FT.Home(rng)
    groups = tool_groups(rng, category)
    tools = AI.tools_for(groups)
    can = any(t["function"]["name"] == "remember" for t in tools)
    system, user = system_for(rng, bool(tools), "", can)
    note = memory_note(rng, user)
    if note:
        system = system + "\n\n" + note
    msgs = [{"role": "system", "content": system}]
    # now and then, an earlier exchange first (so follow-ups are learnt too)
    if rng.random() < 0.15:
        prev = rng.choice(PR.small_talk(5, rng))
        r = teacher.chat(msgs + [{"role": "user", "content": prev}], tools, temperature=0.8, max_tokens=120)
        if clean(r.get("content")) and not r.get("tool_calls"):
            msgs += [{"role": "user", "content": prev}, {"role": "assistant", "content": clean(r["content"])}]
    msgs.append({"role": "user", "content": request})
    saved_system = msgs[0]["content"]
    if category in PR.RESEARCH:
        msgs[0] = {"role": "system", "content": saved_system + "\n\n" + RESEARCH_GUIDE}
    used_tool, used_web = False, False
    for _ in range(7 if category in PR.RESEARCH else 4):
        r = teacher.chat(msgs, tools, temperature=0.7, max_tokens=1600 if think else 1000, thinking=think)
        calls = r.get("tool_calls") or []
        content = clean(r.get("content"))
        reasoning = clean(r.get("reasoning_content")) if think else ""
        if r.get("_finish") == "length":
            return None, "ran out of room"
        if calls:
            step = {"role": "assistant", "content": content, "tool_calls": []}
            results = []
            for c in calls:
                ok, why = valid_call(c, tools)
                if not ok:
                    return None, why
                name, args = c["function"]["name"], c["function"]["arguments"]
                if name in ("web_search", "read_webpage", "find_sources"):
                    if category in PR.NO_SEARCH:
                        return None, "searched for something it should just know"
                    used_web = True
                out = FT.run(name, args, home, rng, real_web)
                if out is None:
                    return None, "web example without real results"
                step["tool_calls"].append({"type": "function", "function": {"name": name, "arguments": args}})
                results.append({"role": "tool", "content": str(out)[:4000]})
            if reasoning:
                step["reasoning_content"] = reasoning
            msgs.append(step)
            msgs += results
            used_tool = True
            continue
        why = bad_answer(content, category)
        if why:
            return None, why
        final = {"role": "assistant", "content": content}
        if reasoning:
            final["reasoning_content"] = reasoning
        msgs.append(final)
        msgs[0] = {"role": "system", "content": saved_system}     # the coaching stays out of the example
        if not links_ok(msgs):
            return None, "made-up link"
        if category == "research" and not used_web and "web" in groups:
            return None, "research without searching"
        need = PR.TOOL_GROUP.get(category)
        if need and need in groups and not used_tool and category not in ("widgets", "system"):
            return None, "should have used a tool"
        if category in ("widgets", "system") and not used_tool:
            return None, "should have used a tool"
        ex = {"messages": msgs, "tools": tools, "category": category, "thinking": bool(think)}
        if used_web and grade and not judge(teacher, ex, grade):
            return None, "research marked below the bar"
        return ex, None
    return None, "too many tool rounds"


def quick_example(teacher, request, rng, handoff):
    """The small model: answer small talk in a line or two, or say HANDOFF for anything else."""
    base, _ = system_for(rng, False)
    system = router.quick_prompt(base)
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": request}]
    if handoff:
        return {"messages": msgs + [{"role": "assistant", "content": "HANDOFF"}], "category": "handoff"}, None
    r = teacher.chat(msgs, None, temperature=0.8, max_tokens=80)
    text = clean(r.get("content"))
    if not text or text.upper().startswith("HANDOFF") or len(text) > 220 or bad_answer(text, "banter"):
        return None, "not a good quick reply"
    return {"messages": msgs + [{"role": "assistant", "content": text}], "category": "small_talk"}, None


def pick_teacher(cfg):
    """The teacher file that fits the memory that's free right now."""
    free, advice = C.ram_advice(12)
    C.log(advice)
    name, vram, vfree = C.gpu()
    cands = list(cfg["teacher"]["candidates"])
    if free < 12:
        # a smaller version of the same teacher that fits (almost) entirely in 16 GB of graphics memory
        cands = [(repo, pat.replace("Q4_K_M", "Q3_K_M").replace("UD-Q4_K_M", "UD-Q3_K_M")) for repo, pat in cands] + cands
        C.log("Not much free memory, so a slightly smaller version of the teacher is used (it fits on the graphics card).")
    if free < 8:
        raise SystemExit("There isn't enough free memory for the teacher right now (it needs about 8 GB even in its "
                         "smaller form). Close some of the programs listed above and run this step again.")
    repo, file = C.hf_pick(cands)
    return repo, file


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true", help="a few examples, to check everything works")
    ap.add_argument("--teacher-file", help="use this GGUF file as the teacher instead of downloading one")
    a = ap.parse_args()
    cfg = C.config()
    d = cfg["data"]
    C.keep_awake()
    C.free_gpu()
    rng = random.Random(d["seed"])
    n_main = 12 if a.smoke else d["main_examples"]
    n_quick = 12 if a.smoke else d["quick_examples"]
    out = C.sub("data")
    files = {k: out / f"{k}{'-smoke' if a.smoke else ''}.jsonl" for k in ("main", "quick")}

    if a.teacher_file:
        tfile = Path(a.teacher_file)
    else:
        repo, file = pick_teacher(cfg)
        C.log(f"Teacher: {repo} / {file}")
        tfile = C.hf_file(repo, file, C.sub("models", "teacher"))
    extra = []
    if cfg["teacher"].get("n_cpu_moe") is not None:
        extra += ["--n-cpu-moe", str(cfg["teacher"]["n_cpu_moe"])]
    par = 2 if a.smoke else int(cfg["teacher"].get("parallel", 4))
    C.log("Loading the teacher (a minute or two)...")
    teacher = C.Server(tfile, context=int(cfg["teacher"].get("context", 16384)), parallel=par, extra=extra, name="teacher").wait()
    real_web = None
    if d.get("real_web", True):
        try:
            real_web = FT.RealWeb(limit=6 if a.smoke else int(d.get("real_web_max", 800)))
        except Exception as e:
            C.log(f"Real web searches aren't available ({e}); web examples are skipped.")
    try:
        # ---------------------------------------------------------------- requests: templates + the teacher's own ideas
        reqs = PR.sample(n_main, rng)
        if not a.smoke:
            C.log("The teacher is writing extra requests for variety...")
            for cat in PR.IDEAS:
                for _ in range(max(1, n_main // 900)):
                    try:
                        r = teacher.chat([{"role": "user", "content": PR.idea_prompt(cat)}], temperature=1.0, max_tokens=1500)
                        lines = [l.strip(" -•\t\"'") for l in clean(r.get("content")).splitlines()]
                        reqs += [(cat, l) for l in lines if 3 <= len(l) <= 300 and not l[0].isdigit()]
                    except Exception as e:
                        C.log(f"   (skipped: {e})")
            rng.shuffle(reqs)
        have = sum(1 for _ in open(files["main"], encoding="utf-8")) if files["main"].exists() else 0
        todo = reqs[have:]
        C.log(f"Main model: {have} examples already made, {max(0, n_main - have)} to go.")
        stats, lock, t0, made = {}, threading.Lock(), time.time(), [have]

        def work(item):
            cat, req = item
            think = cat in PR.HARD and rng.random() < d.get("thinking_share", 0.3)
            try:
                ex, why = conversation(teacher, cat, req, random.Random(hash((req, time.time()))), real_web, think,
                                       int(d.get("research_min_score", 7)))
            except Exception as e:
                ex, why = None, f"error: {type(e).__name__}"
            with lock:
                if ex and made[0] < n_main:
                    with open(files["main"], "a", encoding="utf-8") as f:
                        f.write(json.dumps(ex, ensure_ascii=False) + "\n")
                    made[0] += 1
                else:
                    stats[why] = stats.get(why, 0) + 1
                done = made[0] - have
                if done and done % 25 == 0 and ex:
                    rate = done / max(1, time.time() - t0)
                    C.log(f"   {made[0]}/{n_main} made ({rate * 3600:.0f} an hour, about {C.hms((n_main - made[0]) / max(rate, 1e-6))} left)")

        with ThreadPoolExecutor(par) as pool:
            futures = []
            for item in todo:
                if made[0] >= n_main:
                    break
                futures.append(pool.submit(work, item))
                while len([f for f in futures if not f.done()]) > par * 2:
                    time.sleep(0.2)
                if made[0] >= n_main:
                    break
            for f in as_completed(futures):
                pass
        C.log(f"Main model: {made[0]} examples. Thrown away: {dict(sorted(stats.items(), key=lambda x: -x[1]))}")

        # ---------------------------------------------------------------- the small model
        have = sum(1 for _ in open(files["quick"], encoding="utf-8")) if files["quick"].exists() else 0
        C.log(f"Quick model: {have} examples already made, {max(0, n_quick - have)} to go.")
        qrng = random.Random(d["seed"] + 1)
        talk = PR.small_talk(n_quick, qrng)
        hard = [r for _, r in PR.sample(n_quick, qrng)]
        items = [(t, False) for t in talk[: n_quick // 2]] + [(h, True) for h in hard[: n_quick - n_quick // 2]]
        qrng.shuffle(items)
        made = [have]

        def qwork(item):
            req, handoff = item
            try:
                ex, why = quick_example(teacher, req, random.Random(hash((req, time.time()))), handoff)
            except Exception as e:
                ex, why = None, str(e)
            with lock:
                if ex and made[0] < n_quick:
                    with open(files["quick"], "a", encoding="utf-8") as f:
                        f.write(json.dumps(ex, ensure_ascii=False) + "\n")
                    made[0] += 1
        with ThreadPoolExecutor(par) as pool:
            list(pool.map(qwork, items[have:]))
        C.log(f"Quick model: {made[0]} examples.")
    finally:
        teacher.stop()

    # ---------------------------------------------------------------- hold some back for testing (never trained on)
    for k, f in files.items():
        if not f.exists():
            continue
        rows = [l for l in open(f, encoding="utf-8") if l.strip()]
        random.Random(d["seed"]).shuffle(rows)
        n = max(1 if a.smoke else 20, int(len(rows) * d.get("held_out", 0.04)))
        f.with_name(f.stem + "-test.jsonl").write_text("".join(rows[:n]), encoding="utf-8")
        f.with_name(f.stem + "-train.jsonl").write_text("".join(rows[n:]), encoding="utf-8")
        C.log(f"{k}: {len(rows) - n} to train on, {n} kept back for testing.")
    if not a.smoke:
        C.step_done("data", main=n_main, quick=n_quick)
    C.log("Done. Next: STEP 3 (train).")


if __name__ == "__main__":
    main()
