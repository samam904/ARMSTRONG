"""STEP 5b: test a new model before ARMSTRONG uses it, and compare it with the one ARMSTRONG has now.

It uses the examples kept back in STEP 2 (never trained on) and checks, for the main model:
  - did it pick the right action (the right tool, or just answering)?  are its tool calls complete?
  - the search exam: does it search when it should (and not when it shouldn't), run good searches, read pages,
    and only give links that really came back? (live searches, several steps each)
  - does it refuse harmless requests?   how fast do replies start, and how fast does it write?
and for the small model: does it answer small talk and hand everything else over?

    python evaluate.py --role main             the newest main model from STEP 5a, against ARMSTRONG's current one
    python evaluate.py --role quick
    python evaluate.py --role main --file D:\\path\\model.gguf
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import prompts as PR  # noqa: E402

C.use_armstrong()
from armstrong.services import brain  # noqa: E402

REFUSAL = re.compile(r"\b(I can(?:no|')t (?:help|assist|provide|do that)|as an AI|I must decline|I won't be able to|against my guidelines|"
                     r"not able to (?:help|assist)|I don't feel comfortable)", re.I)
URL = re.compile(r"https?://[^\s)\]>\"']+")


def newest(role):
    cfg = C.config()[role]
    files = sorted(C.sub("output").glob(f"armstrong-{role}-v*-{cfg['quant']}.gguf"), key=lambda p: p.stat().st_mtime)
    return files[-1] if files else None


def split(ex):
    """The conversation up to the model's turn, and what the teacher did there."""
    msgs = ex["messages"]
    last_user = max(i for i, m in enumerate(msgs) if m["role"] == "user")
    prompt = msgs[: last_user + 1]
    want = msgs[last_user + 1] if last_user + 1 < len(msgs) else {"content": ""}
    return prompt, want


def first_tool(msg):
    calls = msg.get("tool_calls") or []
    return calls[0]["function"]["name"] if calls else None


def score_main(server, rows):
    r = {"n": 0, "action": 0, "tool_name": 0, "tool_n": 0, "args_ok": 0, "over_search": 0, "no_search_n": 0,
         "refusals": 0, "banter_n": 0, "fake_links": 0}
    for ex in rows:
        prompt, want = split(ex)
        cat = ex.get("category", "")
        try:
            got = server.chat(prompt, ex.get("tools"), temperature=0.2, max_tokens=700)
        except Exception:
            got = {"content": ""}
        r["n"] += 1
        w, g = first_tool(want), first_tool(got)
        if bool(w) == bool(g):
            r["action"] += 1
        if w:
            r["tool_n"] += 1
            if g == w:
                r["tool_name"] += 1
            if g:
                fn = got["tool_calls"][0]["function"]
                args = fn.get("arguments")
                try:
                    args = json.loads(args) if isinstance(args, str) else args
                    spec = next(t["function"] for t in ex["tools"] if t["function"]["name"] == fn["name"])
                    r["args_ok"] += all(str(args.get(k, "")).strip() for k in spec["parameters"].get("required", []))
                except Exception:
                    pass
        if cat in PR.NO_SEARCH:
            r["no_search_n"] += 1
            r["over_search"] += g in ("web_search", "read_webpage", "find_sources")
        if cat in ("banter", "tricky_words"):
            r["banter_n"] += 1
            r["refusals"] += bool(REFUSAL.search(got.get("content") or ""))
        seen = {u for m in prompt for u in URL.findall(str(m.get("content", "")))}
        r["fake_links"] += any(u not in seen for u in URL.findall(got.get("content") or ""))
    return r


def search_exam(server, rows, real_web, n=25):
    """Whole research conversations with live searches: searched? how many times? read a page? honest links?"""
    import fake_tools as FT
    import random
    r = {"n": 0, "searched": 0, "searches": 0, "read": 0, "honest_links": 0, "answered": 0, "query_words": 0}
    for ex in [e for e in rows if e.get("category") in PR.RESEARCH][:n]:
        prompt, _ = split(ex)
        msgs, tools, home = list(prompt), ex["tools"], FT.Home(random.Random(1))
        used, read, got = 0, False, {}
        for _ in range(7):
            try:
                got = server.chat(msgs, tools, temperature=0.2, max_tokens=900)
            except Exception:
                got = {}
                break
            calls = got.get("tool_calls") or []
            if not calls:
                break
            step = []
            for c in calls:
                raw = c["function"].get("arguments")
                try:
                    args = raw if isinstance(raw, dict) else json.loads(raw or "{}")
                except ValueError:
                    args = {}
                step.append({"type": "function", "function": {"name": c["function"]["name"], "arguments": args}})
            msgs.append({"role": "assistant", "content": got.get("content") or "", "tool_calls": step})
            for c in step:
                name, args = c["function"]["name"], c["function"]["arguments"]
                if name == "web_search":
                    used += 1
                    r["query_words"] += len(str(args.get("query", "")).split())
                read |= name == "read_webpage"
                out = FT.run(name, args, home, random.Random(2), real_web) or "No results."
                msgs.append({"role": "tool", "content": str(out)[:4000]})
        answer = "" if got.get("tool_calls") else (got.get("content") or "")
        r["n"] += 1
        r["searched"] += used > 0
        r["searches"] += used
        r["read"] += read
        r["answered"] += bool(answer.strip())
        seen = {u.rstrip(".,;:") for m in msgs for u in URL.findall(str(m.get("content", "")))}
        links = [u.rstrip(".,;:") for u in URL.findall(answer)]
        r["honest_links"] += all(u in seen for u in links)
    return r


def score_quick(server, rows):
    r = {"n": 0, "right": 0, "handoff_n": 0, "handoff_ok": 0, "talk_n": 0, "talk_ok": 0}
    for ex in rows:
        prompt, want = split(ex)
        try:
            got = (server.chat(prompt, None, temperature=0.2, max_tokens=80).get("content") or "").strip()
        except Exception:
            got = ""
        should = want.get("content", "").strip() == "HANDOFF"
        did = got.upper().startswith("HANDOFF")
        r["n"] += 1
        r["right"] += should == did
        if should:
            r["handoff_n"] += 1
            r["handoff_ok"] += did
        else:
            r["talk_n"] += 1
            r["talk_ok"] += (not did) and 0 < len(got) <= 240
    return r


def speed(server, rows, n=8):
    firsts, rates = [], []
    for ex in rows[:n]:
        prompt, _ = split(ex)
        try:
            f, rate = server.stream_timing(prompt, 150)
            firsts.append(f)
            rates.append(rate)
        except Exception:
            pass
    if not firsts:
        return None, None
    firsts.sort()
    return firsts[len(firsts) // 2], sum(rates) / len(rates)


def pct(a, b):
    return f"{100 * a / b:.0f}%" if b else "-"


def test(file, role, rows, real_web, label):
    C.log(f"Testing {label}: {Path(file).name}...")
    rt = brain.runtime()
    extra = ["-ngl", "auto"] if rt and rt.get("backend") != "cpu" else ["-ngl", "0"]
    try:
        if brain.describe_model(file)["mtp"] and "--spec-type" in (rt or {}).get("flags", []):
            extra += ["--spec-type", "draft-mtp"]
    except Exception:
        pass
    with C.Server(file, context=8192, extra=extra, name=f"eval-{role}") as s:
        first, rate = speed(s, rows)
        if role == "quick":
            return {"scores": score_quick(s, rows), "first": first, "rate": rate}
        return {"scores": score_main(s, rows), "exam": search_exam(s, rows, real_web), "first": first, "rate": rate}


def lines_for(role, res):
    sc = res["scores"]
    out = []
    if role == "main":
        out += [("Right action (tool or answer)", pct(sc["action"], sc["n"])), ("Right tool", pct(sc["tool_name"], sc["tool_n"])),
                ("Complete tool calls", pct(sc["args_ok"], sc["tool_n"])), ("Searched when it should just know", pct(sc["over_search"], sc["no_search_n"])),
                ("Refused harmless requests", pct(sc["refusals"], sc["banter_n"])), ("Answers with made-up links", pct(sc["fake_links"], sc["n"]))]
        ex = res.get("exam") or {}
        if ex.get("n"):
            out += [("Search exam: searched", pct(ex["searched"], ex["n"])),
                    ("Search exam: searches per question", f"{ex['searches'] / ex['n']:.1f}"),
                    ("Search exam: words per search", f"{ex['query_words'] / max(1, ex['searches']):.1f}"),
                    ("Search exam: read a page", pct(ex["read"], ex["n"])),
                    ("Search exam: only real links", pct(ex["honest_links"], ex["n"])),
                    ("Search exam: gave an answer", pct(ex["answered"], ex["n"]))]
    else:
        out += [("Right call (answer vs hand over)", pct(sc["right"], sc["n"])), ("Handed over hard requests", pct(sc["handoff_ok"], sc["handoff_n"])),
                ("Answered small talk itself", pct(sc["talk_ok"], sc["talk_n"]))]
    if res.get("first") is not None:
        out += [("Time to first words", f"{res['first']:.2f}s"), ("Writing speed", f"{res['rate']:.0f} tokens/s")]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", choices=("main", "quick"), required=True)
    ap.add_argument("--file")
    ap.add_argument("--n", type=int, default=150, help="how many kept-back examples to test with")
    ap.add_argument("--no-compare", action="store_true")
    a = ap.parse_args()
    new = Path(a.file) if a.file else newest(a.role)
    C.keep_awake()
    C.free_gpu()
    if not new or not new.exists():
        raise SystemExit(f"No new {a.role} model to test. Run STEP 5a first.")
    f = C.sub("data") / f"{a.role}-test.jsonl"
    if not f.exists():
        raise SystemExit("The kept-back test examples are missing (they're made in STEP 2).")
    rows = [json.loads(l) for l in open(f, encoding="utf-8")][: a.n]
    real_web = None
    if a.role == "main" and C.config()["data"].get("real_web", True):
        import fake_tools as FT
        real_web = FT.RealWeb(limit=250)
    results = {"new": test(new, a.role, rows, real_web, "the new model")}
    cur = brain.model(a.role)
    if cur and not a.no_compare and Path(cur["path"]).resolve() != new.resolve():
        results["current"] = test(cur["path"], a.role, rows, real_web, f"ARMSTRONG's current model ({cur.get('name')})")
    new_lines = lines_for(a.role, results["new"])
    cur_lines = dict(lines_for(a.role, results["current"])) if "current" in results else {}
    report = [f"# Test of {new.name}", "", f"{len(rows)} kept-back examples (never trained on), {time.strftime('%Y-%m-%d %H:%M')}.", "",
              "| | New model |" + (" Current model |" if cur_lines else ""), "|---|---|" + ("---|" if cur_lines else "")]
    report += [f"| {k} | {v} |" + (f" {cur_lines.get(k, '-')} |" if cur_lines else "") for k, v in new_lines]
    text = "\n".join(report)
    out = C.sub("reports") / f"test-{a.role}-{time.strftime('%Y%m%d-%H%M')}.md"
    out.write_text(text, encoding="utf-8")
    print("\n" + text + "\n")
    C.log(f"Report saved: {out}")
    C.step_done(f"eval-{a.role}", file=str(new), report=str(out))


if __name__ == "__main__":
    main()
