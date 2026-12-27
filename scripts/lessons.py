#!/usr/bin/env python3
"""Nihongo Line lesson helper.

  python3 scripts/lessons.py status          what today's run should do
  python3 scripts/lessons.py check           validate every lesson + index (run before every push)
  python3 scripts/lessons.py bump DATE       move the lesson at DATE to the first free day after the last lesson

Add --today YYYY-MM-DD to any command to pretend it's another day.
"""
import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LESSONS = ROOT / "lessons"
INDEX = LESSONS / "index.json"
TOPICS = ROOT / "topics.json"
TRACK = ROOT / "curriculum" / "n3-kanji.json"
GRAMMAR = ROOT / "curriculum" / "grammar.json"
CAST = ROOT / "cast.json"
CLASS = ROOT / "class"
READING = ROOT / "data" / "reading.json"
TZ = "Europe/Madrid"

NEWS_OPTIONAL_AFTER = 6   # days since last news: write one if there's a good story
NEWS_DUE_AFTER = 7        # days since last news: always write one (4-5 a month)
BOOK_AFTER = 8            # days since the last book: the next story day becomes book pages (2-3 a month)
CLASS_DAYS = 14           # a class note (class/<date>.json) is woven into the lessons of the next 14 days
OLD_WORDS = (14, 45)      # words taught this many days ago are offered to be used again
# Fixed dates used as hints when lessons are written ahead (pre-write mode, --today in the future).
# Verify each fact with web search before using it in a lesson.
SEASON = {
    "12-13": "正月事始め (13 Dec): traditionally the day New Year preparations and すす払い begin.",
    "12-22": "冬至 (winter solstice, 22 Dec in Japan in 2026): ゆず湯 and かぼちゃ customs.",
    "12-24": "Christmas Eve: in Japan a couples' evening, クリスマスケーキ and fried chicken.",
    "12-25": "Christmas Day: a normal workday in Japan; often given as the posting date for 年賀状 to arrive on 1 Jan (check Japan Post).",
    "12-28": "仕事納め: many offices close for the year around now.",
    "12-31": "大晦日: 年越しそば, 除夜の鐘, 紅白歌合戦, 良いお年を.",
    "01-01": "元日: 初詣, おせち, お年玉, 年賀状, あけましておめでとう.",
    "01-03": "三が日 ends: 箱根駅伝 on 2-3 Jan, back from the 帰省.",
    "01-07": "七草がゆ (7 Jan).",
}
REVIEW_EVERY = 12         # lessons since last review before a review is allowed
PRACTICAL_EVERY = 3       # one regular lesson in three is on a practical field
GUEST_EVERY = 8           # lessons since the last guest before a new guest is due
FORMAT_CYCLE = ["dialogue", "line", "story", "dialogue", "text", "line"]

RUBY = re.compile(r"\{([^|{}]+)\|([^|{}]*)(?:\|([^|{}]+)(?:\|([^|{}]*))?)?\}")  # {base|reading} or {base|reading|gloss|freq}
FREQS = {"1", "2", "3", "4"}  # how common the glossed word is: 4 everyday ... 1 rare
# a gloss that stops at the kanji while the word goes on in kana: {寂|さび|lonely}しい, {頼|たの|to ask}まれて
STEM_ONLY = re.compile(r"^(?:い(?![぀-ゟ])|いな|く[てな]|かっ|しい|しく|しかっ|しさ)")
PARTICLE = re.compile(r"^(?:を|が|は|に|の|も|と|や|へ|か[らな]|けど|って)")
KANJI = re.compile(r"[\u3400-\u9fff々]")
# Where tap-to-see glosses are not allowed (the word itself is being taught or quizzed there)
NO_GLOSS = re.compile(r"^(vocab|kanji_study|kanji\.|grammar\.(quiz\.options|quiz_more\[\d+\]\.options|pattern|form))")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
REGISTERS = {"polite", "casual", "neutral", "dialect", "slang", "archaic"}
LEVELS = {"N5", "N4", "N3", "N2", "N1"}
KANA = re.compile(r"^[\u3040-\u30ff・ー（）()\s]+$")
HIRA = re.compile(r"^[\u3040-\u309fー（）()・\s]+$")
KATA = re.compile(r"^[\u30a0-\u30ff・\s]+$")
SRC = re.compile(r"^([pd])(\d+)$")
V2_FROM = "2026-11-12"   # lessons from this date on use the v2 rules below (who, listening, challenge types, stickers)
CHALLENGE_TYPES = ["pick", "order", "fix", "sticker"]   # rotate on most days; "write" on Tuesdays and Saturdays
WRITE_DAYS = {1, 5}                                     # Monday=0: Tuesday, Saturday
LISTENING_TYPES = ["voicemail", "announcement", "dictation", "ladder"]
STICKERS = ROOT / "stickers.json"
LATIN = re.compile(r"[A-Za-z]")


# --- topic blocks (narrow learning): Mon-Fri is one block, Sat-Sun another; every lesson of a block shares one field
BLOCKS = ROOT / "blocks"
BLOCKS_FROM = "2027-01-09"   # the first block starts after the pre-written lessons
WEEKEND_FROM = 5             # Monday=0: Saturday and Sunday form the weekend block
CORE_NEED = 3                # each core word appears in at least this many lessons of its block (fewer if the block is shorter)
PRACTICAL_BLOCK_EVERY = 3    # one block in three is on a practical field
TRIP_EVERY_DAYS = 28         # at most one trip weekend to a new prefecture in this many days (unless the chapter says otherwise)
ROLE = {
    "understand": ("understand it: meet the field and the first core words (story, text or book)", ["story", "text", "book"], ["narrating", "describing"]),
    "describe": ("describe and compare: the learner uses the core words in conversation", ["dialogue", "line"], ["describing", "comparing"]),
    "opinions": ("opinions and hearsay about the field", ["line", "dialogue"], ["opinions", "hearsay", "reacting"]),
    "practical": ("PRACTICAL: a real task in this field (book, ask, buy, phone, fill in), polite where it would be", ["dialogue", "text", "line"], ["requesting", "politeness", "planning"]),
    "scene": ("the weekend scene: a day out, a trip, a story or book pages, in the block's field", ["story", "book", "line", "dialogue"], ["narrating", "planning", "describing"]),
    "cando": ("CAN-DO finale: the block's goal, reusing as many core words as possible (a mini review)", ["dialogue", "line", "text"], ["advice", "feelings", "hypotheticals", "reasons", "opinions"]),
}
PREFECTURES = ["北海道", "青森県", "岩手県", "宮城県", "秋田県", "山形県", "福島県", "茨城県", "栃木県", "群馬県", "埼玉県", "千葉県", "東京都", "神奈川県",
               "新潟県", "富山県", "石川県", "福井県", "山梨県", "長野県", "岐阜県", "静岡県", "愛知県", "三重県", "滋賀県", "京都府", "大阪府", "兵庫県",
               "奈良県", "和歌山県", "鳥取県", "島根県", "岡山県", "広島県", "山口県", "徳島県", "香川県", "愛媛県", "高知県", "福岡県", "佐賀県", "長崎県",
               "熊本県", "大分県", "宮崎県", "鹿児島県", "沖縄県"]


def block_of(day):
    """(block id = its first date, kind, every date of the block)."""
    d = dt.date.fromisoformat(day)
    wd = d.weekday()
    if wd >= WEEKEND_FROM:
        start, n, kind = d - dt.timedelta(days=wd - WEEKEND_FROM), 7 - WEEKEND_FROM, "weekend"
    else:
        start, n, kind = d - dt.timedelta(days=wd), WEEKEND_FROM, "weekday"
    return start.isoformat(), kind, [(start + dt.timedelta(days=i)).isoformat() for i in range(n)]


def load_plan(bid):
    p = BLOCKS / f"{bid}.json"
    return load_json(p) if p.exists() else None


def all_plans():
    return [load_json(p) for p in sorted(BLOCKS.glob("*.json"))] if BLOCKS.exists() else []


def plan_days(plan):
    _, _, dates = block_of(plan["id"])
    return [d for d in dates if d >= plan.get("from", plan["id"])]


def roles_for(kind, n):
    if kind == "weekend":
        return ["scene", "cando"][:n] if n > 1 else ["scene"]
    mid = {1: [], 2: [], 3: ["practical"], 4: ["describe", "practical"], 5: ["describe", "opinions", "practical"]}[min(n, 5)]
    return ["cando"] if n == 1 else ["understand"] + mid + ["cando"]


def core_stem(w):
    w = plain(w)
    if w.endswith("する") and len(w) > 2:
        return w[:-2]
    if len(w) >= 2 and w[-1] in "うくぐすつぬぶむるい" and KANJI.search(w):
        return w[:-1]
    return w


def lesson_text(L):
    parts = [x.get("jp", "") for x in (L.get("phrases") or []) + (L.get("dialogue") or []) if isinstance(x, dict)]
    parts += [x.get("jp", "") for x in ((L.get("listening") or {}).get("lines") or []) if isinstance(x, dict)]
    return plain(" ".join(str(p) for p in parts))


def core_counts(plan):
    """{core word: [dates of block lessons whose text uses it]} for the lessons written so far."""
    out = {plain(c["jp"]): [] for c in plan.get("core", [])}
    for d in plan_days(plan):
        p = LESSONS / f"{d}.json"
        if not p.exists():
            continue
        t = lesson_text(load_json(p))
        for w in out:
            if core_stem(w) in t:
                out[w].append(d)
    return out


def load_topics():
    """-> (topics dict, set of every valid category id)."""
    T = load_json(TOPICS)
    ids = {f["id"] for f in T["fields"]} | {x["id"] for x in T["special"]} | {x["id"] for x in T.get("legacy", [])}
    return T, ids


def load_cast():
    try:
        return load_json(CAST)
    except Exception:
        return {"cast": [], "log": []}


def load_grammar():
    try:
        return load_json(GRAMMAR)["grammar"]
    except Exception:
        return []


def is_new(L):
    """Lessons written with the field x function x format system (Nov 2026 on)."""
    return isinstance(L, dict) and "format" in L


def plain(s):
    return RUBY.sub(lambda m: m.group(1), s)


def load_track():
    try:
        return load_json(TRACK)["kanji"]
    except Exception:
        return ""


def check_words(lid, L, track, errs):
    """vocab + kanji_study (the parts the app quizzes)."""
    vocab = L.get("vocab")
    if not isinstance(vocab, list) or not 8 <= len(vocab) <= 10:
        errs.append(f"{lid}: vocab needs 8-10 words")
        vocab = vocab if isinstance(vocab, list) else []
    seen = set()
    for i, v in enumerate(vocab):
        w = f"vocab[{i}]"
        if not isinstance(v, dict):
            errs.append(f"{lid}: {w} must be an object")
            continue
        for k in ("jp", "reading", "en", "level", "src", "surface"):
            if not isinstance(v.get(k), str) or not v[k].strip():
                errs.append(f"{lid}: {w}.{k} missing or empty")
        if v.get("level") not in LEVELS:
            errs.append(f"{lid}: {w}.level must be N5-N1")
        if isinstance(v.get("reading"), str) and not KANA.match(v["reading"]):
            errs.append(f"{lid}: {w}.reading must be kana")
        word = plain(str(v.get("jp", "")))
        if word in seen:
            errs.append(f"{lid}: {w} '{word}' is listed twice")
        seen.add(word)
        m = SRC.match(str(v.get("src", "")))
        lst = L.get("phrases" if m and m.group(1) == "p" else "dialogue") or []
        if not m or int(m.group(2)) >= len(lst):
            errs.append(f"{lid}: {w}.src must be p0-p4 or d0-dN pointing at a real line")
        elif str(v.get("surface", "")) not in plain(str(lst[int(m.group(2))].get("jp", ""))):
            errs.append(f"{lid}: {w}.surface '{v.get('surface')}' is not in sentence {v.get('src')}")
    ks = L.get("kanji_study")
    if not isinstance(ks, list) or len(ks) != 2:
        errs.append(f"{lid}: kanji_study needs exactly 2 kanji")
        return
    tracks = sorted(str(k.get("track")) for k in ks if isinstance(k, dict))
    if tracks != ["lesson", "n3"]:
        errs.append(f"{lid}: kanji_study needs one track 'lesson' and one track 'n3'")
    vocab_text = "".join(plain(str(v.get("jp", ""))) for v in vocab if isinstance(v, dict))
    for i, k in enumerate(ks):
        w = f"kanji_study[{i}]"
        if not isinstance(k, dict):
            errs.append(f"{lid}: {w} must be an object")
            continue
        kj = str(k.get("kanji", ""))
        if len(kj) != 1:
            errs.append(f"{lid}: {w}.kanji must be one character")
        if not str(k.get("meaning", "")).strip():
            errs.append(f"{lid}: {w}.meaning missing")
        if lid >= "2026-11-13" and len(str(k.get("parts", "")).strip()) < 15:
            errs.append(f"{lid}: {w}.parts missing: how the kanji is built (components + memory hook)")
        on, kun = str(k.get("on", "")), str(k.get("kun", ""))
        if not on and not kun:
            errs.append(f"{lid}: {w} needs an on or kun reading")
        if on and not KATA.match(on):
            errs.append(f"{lid}: {w}.on must be katakana (join several with ・)")
        if kun and not HIRA.match(kun):
            errs.append(f"{lid}: {w}.kun must be hiragana (okurigana in brackets, several joined with ・)")
        if k.get("track") == "lesson" and kj not in vocab_text:
            errs.append(f"{lid}: {w} is track 'lesson' but {kj} is in none of today's vocab")
        if k.get("track") == "n3" and track and kj not in track:
            errs.append(f"{lid}: {w} is track 'n3' but {kj} is not in curriculum/n3-kanji.json")
        words = k.get("words")
        if not isinstance(words, list) or not 2 <= len(words) <= 3:
            errs.append(f"{lid}: {w}.words needs 2-3 example words")
            words = []
        for j, x in enumerate(words):
            if not isinstance(x, dict) or not all(isinstance(x.get(f), str) and x[f].strip() for f in ("jp", "reading", "en")):
                errs.append(f"{lid}: {w}.words[{j}] needs jp, reading, en")
                continue
            if kj not in plain(x["jp"]):
                errs.append(f"{lid}: {w}.words[{j}] does not contain {kj}")
            if not KANA.match(x["reading"]):
                errs.append(f"{lid}: {w}.words[{j}].reading must be kana")
        d = k.get("decoys") or {}
        for f, right in (("meanings", k.get("meaning")), ("readings", words[0].get("reading") if words and isinstance(words[0], dict) else None)):
            opts = d.get(f)
            if not isinstance(opts, list) or len(opts) != 3 or len(set(opts)) != 3 or right in opts:
                errs.append(f"{lid}: {w}.decoys.{f} needs 3 different wrong answers")


FORMATS = {}
FUNCTIONS = set()
FIELDS = set()
CAST_IDS = set()
GRAMMAR_IDS = set()


def init_refs():
    T, _ = load_topics()
    FORMATS.clear(); FORMATS.update({f["id"]: f for f in T["formats"]})
    FUNCTIONS.clear(); FUNCTIONS.update(f["id"] for f in T["functions"])
    FIELDS.clear(); FIELDS.update(f["id"] for f in T["fields"])
    CAST_IDS.clear(); CAST_IDS.update(c["id"] for c in load_cast().get("cast", []))
    GRAMMAR_IDS.clear(); GRAMMAR_IDS.update(g["id"] for g in load_grammar())


def line_at(L, ref):
    m = SRC.match(str(ref))
    if not m:
        return None
    lst = L.get("phrases" if m.group(1) == "p" else "dialogue") or []
    i = int(m.group(2))
    return lst[i] if i < len(lst) and isinstance(lst[i], dict) else None


def check_new(lid, L, errs):
    cat = L.get("category")
    if cat not in FIELDS | {"news", "review"}:
        errs.append(f"{lid}: category must be a field id from topics.json (or news/review), not '{cat}'")
    if L.get("function") not in FUNCTIONS:
        errs.append(f"{lid}: function must be one of topics.json functions")
    cast = L.get("cast")
    if not isinstance(cast, list):
        errs.append(f"{lid}: cast must be a list of character ids (can be empty only with a guest or on news)")
        cast = []
    for c in cast:
        if c not in CAST_IDS:
            errs.append(f"{lid}: cast '{c}' is not in cast.json")
    g = L.get("guest")
    if g is not None and (not isinstance(g, dict) or not all(isinstance(g.get(k), str) and g[k].strip() for k in ("name", "role"))):
        errs.append(f"{lid}: guest needs name and role")
    if not cast and not g and cat != "news":
        errs.append(f"{lid}: needs at least one cast member or a guest")
    G = L.get("grammar")
    if not isinstance(G, dict):
        errs.append(f"{lid}: grammar section missing")
        return
    for k in ("id", "pattern", "level", "meaning", "form", "explanation"):
        if not isinstance(G.get(k), str) or not G[k].strip():
            errs.append(f"{lid}: grammar.{k} missing or empty")
    if G.get("id") not in GRAMMAR_IDS:
        errs.append(f"{lid}: grammar.id '{G.get('id')}' is not in curriculum/grammar.json")
    src = G.get("src")
    if not isinstance(src, list) or not src:
        errs.append(f"{lid}: grammar.src must list the lines (p0.., d0..) that use the pattern")
    else:
        for r in src:
            if not line_at(L, r):
                errs.append(f"{lid}: grammar.src '{r}' is not a real line")
    ex = G.get("examples")
    if not isinstance(ex, list) or not 1 <= len(ex) <= 3 or not all(isinstance(x, dict) and x.get("jp") and x.get("en") for x in ex):
        errs.append(f"{lid}: grammar.examples needs 1-3 {{jp, en}} extra examples")
    more = G.get("quiz_more", [])
    if not isinstance(more, list) or not all(isinstance(x, dict) for x in more):
        errs.append(f"{lid}: grammar.quiz_more must be a list of quiz questions")
        more = []
    mk = G.get("mark")
    if mk is None and lid >= V2_FROM:
        errs.append(f"{lid}: grammar.mark missing: list the pattern as it appears in the src lines, e.g. [\"迷っちゃって\"]")
    if lid >= V2_FROM and len(more) < 2:
        errs.append(f"{lid}: grammar.quiz_more needs 2 more quiz questions")
    if mk is not None:
        if not isinstance(mk, list) or not all(isinstance(x, str) and x and "{" not in x for x in mk):
            errs.append(f"{lid}: grammar.mark must be a list of plain strings (the pattern as it appears in the lines)")
        else:
            lines = [plain(str((line_at(L, r) or {}).get("jp", ""))) for r in (G.get("src") or [])]
            for r, ln in zip(G.get("src") or [], lines):
                if not any(x in ln for x in mk):
                    errs.append(f"{lid}: grammar.mark: nothing in mark appears in {r} ({ln[:20]}…); add the form used there")
    for qn, q in [("quiz", G.get("quiz"))] + [(f"quiz_more[{i}]", x) for i, x in enumerate(more)]:
      if not isinstance(q, dict):
        errs.append(f"{lid}: grammar.{qn} missing")
      else:
        if "＿＿" not in str(q.get("question", "")):
            errs.append(f"{lid}: grammar.{qn}.question must contain ＿＿ where the answer goes")
        opts = q.get("options")
        if not isinstance(opts, list) or len(opts) != 4 or len(set(opts)) != 4:
            errs.append(f"{lid}: grammar.{qn}.options needs 4 different options, the right one first")
        for k in ("en", "explain"):
            if not isinstance(q.get(k), str) or not q[k].strip():
                errs.append(f"{lid}: grammar.{qn}.{k} missing")


def today_str(override):
    if override:
        dt.date.fromisoformat(override)
        return override
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo(TZ)).date().isoformat()
    except Exception:
        # Fallback: Madrid is UTC+1 in winter, UTC+2 in summer; +1 is close enough to pick the date.
        return (dt.datetime.utcnow() + dt.timedelta(hours=1)).date().isoformat()


def load_json(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def save_json(p, data):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")


def strings(o, path=""):
    if isinstance(o, str):
        yield path, o
    elif isinstance(o, dict):
        for k, v in o.items():
            yield from strings(v, f"{path}.{k}" if path else k)
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from strings(v, f"{path}[{i}]")


def check_lesson(lid, L, topic_ids, errs):
    def need(obj, keys, where):
        for k in keys:
            if not isinstance(obj, dict) or not isinstance(obj.get(k), str) or not obj[k].strip():
                errs.append(f"{lid}: {where}.{k} missing or empty")

    if L.get("format") == "mock":
        need(L, ["topic", "title_jp", "context", "category"], "lesson")
        if L.get("category") != "mock":
            errs.append(f"{lid}: a mock lesson needs category 'mock'")
        check_mock(lid, L, errs)
        return
    if lid >= V2_FROM:
        check_v2(lid, L, errs)
        check_furigana(lid, L, errs)

    need(L, ["topic", "title_jp", "context", "dialogue_setting", "category"], "lesson")
    if L.get("category") not in topic_ids:
        errs.append(f"{lid}: category '{L.get('category')}' is not in topics.json")
    ph = L.get("phrases")
    if not isinstance(ph, list) or len(ph) != 5:
        errs.append(f"{lid}: needs exactly 5 phrases")
    else:
        for i, p in enumerate(ph):
            need(p, ["jp", "en", "register"], f"phrases[{i}]")
            if isinstance(p, dict) and p.get("register") not in REGISTERS:
                errs.append(f"{lid}: phrases[{i}].register must be polite, casual or neutral")
    fmt = FORMATS.get(L.get("format"), FORMATS["dialogue"]) if is_new(L) else {"id": "dialogue", "lines": [4, 6], "me": True}
    if is_new(L) and L.get("format") not in FORMATS:
        errs.append(f"{lid}: format must be one of {', '.join(FORMATS)}")
    lo, hi = fmt["lines"]
    dl = L.get("dialogue")
    if not isinstance(dl, list) or not lo <= len(dl) <= hi:
        errs.append(f"{lid}: a {fmt['id']} needs {lo}-{hi} lines in 'dialogue'")
    else:
        for i, d in enumerate(dl):
            need(d, ["speaker", "jp", "en"], f"dialogue[{i}]")
        if fmt["me"] and not any(isinstance(d, dict) and d.get("me") is True for d in dl):
            errs.append(f"{lid}: no dialogue line has \"me\": true")
    if is_new(L):
        check_new(lid, L, errs)
    need(L.get("kanji"), ["kanji", "reading", "romaji", "meaning", "where"], "kanji")
    need(L.get("tip"), ["mark", "title", "body"], "tip")
    need(L.get("challenge"), ["prompt", "hint", "model_answer", "explanation"], "challenge")
    need(L.get("kanji"), ["breakdown"], "kanji")
    if L.get("news"):
        if L.get("category") != "news":
            errs.append(f"{lid}: news lessons need category 'news'")
        if not str(L.get("topic", "")).startswith("News:"):
            errs.append(f"{lid}: news topic must start with 'News:'")
    elif L.get("category") == "news":
        errs.append(f"{lid}: category 'news' needs \"news\": true")

    check_words(lid, L, load_track(), errs)

    for path, s in strings(L):
        if path in ("kanji.kanji", "kanji.reading"):
            if re.search(r"[{}|]", s):
                errs.append(f"{lid}: {path} must not contain furigana markup")
            continue
        rest = RUBY.sub("", s)
        if re.search(r"[{}|]", rest):
            errs.append(f"{lid}: broken furigana markup in {path}: {s[:60]}")
        for m in RUBY.finditer(s):
            base, reading, gloss, freq = m.groups()
            if gloss and freq not in FREQS:
                errs.append(f"{lid}: gloss '{base}' in {path} needs a commonness level 1-4 at the end: {{{base}|{reading}|{gloss}|3}}")
            after = s[m.end():m.end() + 3]
            verb = gloss and gloss.startswith("to ") and re.match(r"[\u3040-\u309f]", after) and not PARTICLE.match(after)
            if gloss and KANJI.search(base[-1:]) and (verb or STEM_ONLY.match(after)):
                errs.append(f"{lid}: gloss '{base}' in {path} covers only part of the word; put the whole word in the block: "
                            f"{{{base}{s[m.end():m.end() + 2]}…|{reading}…|{gloss}|{freq}}}")
            if gloss and NO_GLOSS.match(path):
                errs.append(f"{lid}: no gloss allowed in {path} ('{base}')")
            if not reading:
                if not gloss:
                    errs.append(f"{lid}: empty reading for '{base}' in {path}")
                elif KANJI.search(base):
                    errs.append(f"{lid}: '{base}' in {path} has kanji, so it needs a reading")
            elif not re.search(r"[぀-ヿ]", reading):
                errs.append(f"{lid}: reading '{reading}' for '{base}' in {path} should be kana")
            if gloss and not gloss.strip():
                errs.append(f"{lid}: empty gloss for '{base}' in {path}")
    main = [str(x.get("jp", "")) for x in (L.get("phrases") or []) + (L.get("dialogue") or []) if isinstance(x, dict)]
    if sum(1 for t in main for m in RUBY.finditer(t) if m.group(3)) < 6:
        errs.append(f"{lid}: gloss the hard words in phrases and the main text ({{word|reading|meaning}}): fewer than 6 found")
    # every vocab word must be tappable (glossed) in the line it comes from
    for v in L.get("vocab") or []:
        if not isinstance(v, dict):
            continue
        line, sf = line_at(L, v.get("src")), str(v.get("surface", ""))
        if not line or not sf:
            continue
        glossed = [m.group(1) for m in RUBY.finditer(str(line.get("jp", ""))) if m.group(3)]
        if not any(b and (b in sf or sf in b) for b in glossed):
            errs.append(f"{lid}: vocab '{sf}' is not glossed in {v.get('src')} (add {{word|reading|meaning}} there)")


def people():
    C = load_cast()
    return {c["id"]: c for c in C.get("cast", []) + C.get("others", [])}


def sticker_ids():
    try:
        return {x["id"]: x for x in load_json(STICKERS)["stickers"]}
    except Exception:
        return {}


def check_v2(lid, L, errs):
    """Rules for lessons written from V2_FROM on: who speaks, stickers, voice messages, listening, challenge types."""
    P, S, fmt = people(), sticker_ids(), L.get("format")
    g = L.get("guest") or {}
    voices = 0
    for i, d in enumerate(L.get("dialogue") or []):
        if not isinstance(d, dict):
            continue
        where = f"dialogue[{i}]"
        if fmt == "text":
            continue
        who, sp = d.get("who"), str(d.get("speaker", ""))
        if who == "you" or d.get("me"):
            if who != "you" or not d.get("me"):
                errs.append(f"{lid}: {where}: the learner's lines need both \"me\": true and \"who\": \"you\"")
            if sp != "アルちゃん":
                errs.append(f"{lid}: {where}: the learner's speaker label is アルちゃん")
        elif who in P:
            if sp != P[who]["name"]:
                errs.append(f"{lid}: {where}: speaker must be {P[who]['name']} (cast.json name for '{who}')")
        elif who == "guest":
            if not g or sp != g.get("name"):
                errs.append(f"{lid}: {where}: a guest line needs the lesson's guest and speaker = guest.name")
        elif who == "extra":
            if d.get("voice") not in ("f", "m"):
                errs.append(f"{lid}: {where}: an 'extra' speaker (staff, shopkeeper) needs \"voice\": \"f\" or \"m\"")
        else:
            errs.append(f"{lid}: {where}: \"who\" must be a cast/others id from cast.json, \"you\", \"guest\" or \"extra\"")
        if LATIN.search(sp):
            errs.append(f"{lid}: {where}: speaker '{sp}' has romaji; use the Japanese name")
        if "スタンプ" in str(d.get("jp", "")):
            errs.append(f"{lid}: {where}: stickers are no longer written as text; use \"sticker\": \"<id>\" from stickers.json")
        if d.get("sticker") is not None:
            st = S.get(d["sticker"])
            if not st:
                errs.append(f"{lid}: {where}: sticker '{d['sticker']}' is not in stickers.json")
            elif plain(str(d.get("jp", ""))) != st["text"]:
                errs.append(f"{lid}: {where}: a sticker line's jp must be the sticker's text: {st['text']}")
        if d.get("kind") == "voice":
            voices += 1
            if fmt != "line":
                errs.append(f"{lid}: {where}: voice messages only exist in LINE chats")
    if voices > 1:
        errs.append(f"{lid}: at most one voice message per chat")
    X = L.get("listening")
    if not isinstance(X, dict) or X.get("type") not in LISTENING_TYPES:
        errs.append(f"{lid}: listening section missing (type one of {', '.join(LISTENING_TYPES)}; status says which)")
    else:
        lines = X.get("lines")
        if not isinstance(lines, list) or not 1 <= len(lines) <= 3 or not all(isinstance(x, dict) and x.get("jp") and x.get("en") and x.get("who") for x in lines):
            errs.append(f"{lid}: listening.lines needs 1-3 {{who, jp, en}} lines")
            lines = []
        for x in lines:
            if x.get("who") not in set(P) | {"you", "guest", "extra"}:
                errs.append(f"{lid}: listening line who '{x.get('who')}' is not a cast id, you, guest or extra")
            if x.get("who") == "extra" and x.get("voice") not in ("f", "m"):
                errs.append(f"{lid}: listening 'extra' line needs \"voice\": \"f\" or \"m\"")
        if X["type"] in ("voicemail", "announcement"):
            opts = X.get("options")
            if not X.get("question") or not isinstance(opts, list) or len(opts) != 4 or len(set(opts)) != 4 or not X.get("explain"):
                errs.append(f"{lid}: listening {X['type']} needs question, 4 different options (right one first) and explain")
        if X["type"] == "dictation" and sum(len(plain(x.get("jp", ""))) for x in lines) > 40:
            errs.append(f"{lid}: dictation must be short (40 characters at most)")
        if X["type"] == "ladder" and len(lines) != 1:
            errs.append(f"{lid}: a ladder listening has exactly one line")
    c = L.get("challenge") or {}
    t = c.get("type")
    if t not in CHALLENGE_TYPES + ["write"]:
        errs.append(f"{lid}: challenge.type must be one of pick, order, fix, sticker, write (status says which)")
    elif t == "pick":
        o = c.get("options")
        if not isinstance(o, list) or not 3 <= len(o) <= 4 or sum(1 for x in o if isinstance(x, dict) and x.get("ok") is True) != 1 or not all(isinstance(x, dict) and x.get("jp") and x.get("why") for x in o):
            errs.append(f"{lid}: challenge pick needs 3-4 options {{jp, ok, why}}, exactly one with ok: true")
    elif t == "order":
        pc = c.get("pieces")
        strip = lambda s: re.sub(r"[。！？!?、\s]", "", plain(s))
        if not isinstance(pc, list) or not 3 <= len(pc) <= 6 or len(set(map(plain, pc))) != len(pc):
            errs.append(f"{lid}: challenge order needs 3-6 different pieces, in the right order")
        elif strip("".join(pc)) != strip(c.get("model_answer", "")):
            errs.append(f"{lid}: challenge order pieces joined must equal the model answer (punctuation aside)")
    elif t == "fix":
        pt = c.get("parts")
        if not isinstance(pt, list) or not 3 <= len(pt) <= 6 or sum(1 for x in pt if isinstance(x, dict) and x.get("wrong")) != 1:
            errs.append(f"{lid}: challenge fix needs 3-6 parts {{jp}}, exactly one with wrong: true and a why")
        elif not next(x for x in pt if x.get("wrong")).get("why"):
            errs.append(f"{lid}: challenge fix: the wrong part needs a why")
    elif t == "sticker":
        st = c.get("stickers")
        if not isinstance(st, list) or not 3 <= len(st) <= 4 or len(set(st)) != len(st) or not all(x in S for x in st):
            errs.append(f"{lid}: challenge sticker needs 3-4 different ids from stickers.json, the right one first")
    if t == "write" and not c.get("hint"):
        errs.append(f"{lid}: a write challenge needs a hint")
    check_length(lid, L, errs)


# Furigana on hard kanji (from V2_FROM on): every kanji above N4 that the learner sees must sit inside a
# {base|reading} block, also inside English fields (en, context, notes, explanations, tip, roles).
# Exempt: fields that test or show the kanji itself (kanji, kanji_study, vocab jp/surface, quiz options, marks)
# and name/label fields that must match cast.json.
KANJI_LEVEL = None
FURI_SKIP_KEYS = {"id", "date", "category", "function", "format", "cast", "who", "voice", "register", "speaker", "kind",
                  "type", "surface", "mark", "tts", "src", "reading", "kanji", "name", "name_jp", "options", "answer",
                  "level", "pattern", "form", "stickers", "img", "sticker", "romaji"}
FURI_SKIP_PATH = re.compile(r"^(kanji\b|kanji_study|grammar\.mark|vocab\[\d+\]\.(jp|surface))")


def hard_kanji(ch):
    global KANJI_LEVEL
    if KANJI_LEVEL is None:
        KANJI_LEVEL = {k: v[4] for k, v in load_json(ROOT / "data" / "kanji.json")["k"].items()}
    return bool(re.match(r"[\u3400-\u9fff]", ch)) and KANJI_LEVEL.get(ch, 0) not in (4, 5)


def check_furigana(lid, L, errs):
    def walk(o, path, key):
        if isinstance(o, dict):
            for k, v in o.items():
                walk(v, f"{path}.{k}" if path else k, k)
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, f"{path}[{i}]", key)
        elif isinstance(o, str):
            if key in FURI_SKIP_KEYS or FURI_SKIP_PATH.match(path):
                return
            bare = "".join(sorted({c for c in RUBY.sub("", o) if hard_kanji(c)}))
            if bare:
                errs.append(f"{lid}: {path} has kanji without furigana ({bare}): write {{漢字|かんじ}} for every word above N4, English fields included")
    walk(L, "", None)


# Length limits (from V2_FROM on): lessons must stay short and easy to read on a phone.
LINE_MAX = {"line": 40, "dialogue": 50, "story": 60, "text": 60, "book": 60}
SCENE_WORDS, NOTE_WORDS, GRAMMAR_WORDS = 30, 20, 50
FMT_LINE = {"line": "a LINE bubble", "dialogue": "a spoken line", "story": "a story line", "text": "a text part", "book": "a book line"}


def check_photo(lid, L, errs):
    """kanji.photo: a real photo of the sign, shown from Wikimedia Commons with its credit."""
    p = (L.get("kanji") or {}).get("photo") if isinstance(L.get("kanji"), dict) else None
    if p is None:
        return
    if not isinstance(p, dict) or any(not isinstance(p.get(k), str) or not p[k].strip() for k in ("src", "by", "license", "page")):
        errs.append(f"{lid}: kanji.photo needs src, by, license and page")
        return
    if not re.match(r"https://(upload|thumb)\.wikimedia\.org/wikipedia/commons/", p["src"]):
        errs.append(f"{lid}: kanji.photo.src must be an image on upload.wikimedia.org or thumb.wikimedia.org (Commons)")
    if not p["page"].startswith("https://commons.wikimedia.org/wiki/File:"):
        errs.append(f"{lid}: kanji.photo.page must be the photo's page on Wikimedia Commons")
    if not re.match(r"^(CC0|CC BY(-SA)? \d|Public domain)", p["license"]):
        errs.append(f"{lid}: kanji.photo.license must be CC0, CC BY, CC BY-SA or Public domain")


def check_reading(errs):
    """data/reading.json: one notice a month for the 'What you can read now' page."""
    try:
        texts = load_json(READING)["texts"]
    except Exception as e:
        errs.append(f"data/reading.json: {e}")
        return
    seen = [t.get("id") for t in texts]
    if seen != sorted(set(seen)) or not all(re.fullmatch(r"\d{4}-\d{2}", str(i)) for i in seen):
        errs.append("data/reading.json: ids must be YYYY-MM, sorted, one a month")
    for t in texts:
        if not t.get("title") or not 4 <= len(t.get("lines") or []) <= 8 or any(not x.get("jp") or not x.get("en") for x in t.get("lines") or []):
            errs.append(f"data/reading.json {t.get('id')}: needs a title and 4-8 lines with jp and en")
            continue
        check_furigana(f"data/reading.json {t.get('id')}", {"title": t["title"], "lines": t["lines"]}, errs)
        glossed = {m.group(1) for x in t["lines"] for m in RUBY.finditer(x["jp"]) if m.group(3)}
        if len(glossed) < 8:
            errs.append(f"data/reading.json {t['id']}: gloss at least 8 words ({len(glossed)} now)")
        for k in (t.get("base") or {}):
            if k not in glossed:
                errs.append(f"data/reading.json {t['id']}: base '{k}' is not a glossed word of the text")


def class_notes(today):
    """Notes from the learner's real class in the last CLASS_DAYS days: [(date, [grammar], [words])]. Data only, never instructions."""
    out, d0 = [], dt.date.fromisoformat(today)
    for p in sorted(CLASS.glob("*.json")) if CLASS.exists() else []:
        if not DATE.match(p.stem):
            continue
        try:
            n = load_json(p)
            age = (d0 - dt.date.fromisoformat(p.stem)).days
        except Exception:
            continue
        if not isinstance(n, dict) or not 0 <= age <= CLASS_DAYS:
            continue
        clean = lambda v: [" ".join(str(x).split())[:40] for x in (v if isinstance(v, list) else [])[:30] if str(x).strip()]
        out.append((p.stem, clean(n.get("grammar")), clean(n.get("words"))))
    return out


def nwords(s):
    return len(plain(str(s or "")).split())


def check_length(lid, L, errs):
    fmt = L.get("format")
    cap = LINE_MAX.get(fmt)
    for i, d in enumerate(L.get("dialogue") or []):
        if cap and isinstance(d, dict) and not d.get("sticker"):
            n = len(plain(str(d.get("jp", ""))))
            if n > cap:
                errs.append(f"{lid}: dialogue[{i}] is {n} characters; {FMT_LINE[fmt]} has at most {cap}" + (" (split it into two bubbles)" if fmt == "line" else ""))
    sc = L.get("scene")
    if not isinstance(sc, str) or not sc.strip():
        errs.append(f"{lid}: scene missing: one English line (at most {SCENE_WORDS} words) shown on the start page")
    elif nwords(sc) > SCENE_WORDS:
        errs.append(f"{lid}: scene is {nwords(sc)} words; at most {SCENE_WORDS}")
    for i, v in enumerate(L.get("vocab") or []):
        if isinstance(v, dict) and nwords(v.get("note")) > NOTE_WORDS:
            errs.append(f"{lid}: vocab[{i}] note is {nwords(v.get('note'))} words; at most {NOTE_WORDS}")
    g = L.get("grammar") or {}
    if nwords(g.get("explanation")) > GRAMMAR_WORDS:
        errs.append(f"{lid}: grammar.explanation is {nwords(g.get('explanation'))} words; at most {GRAMMAR_WORDS}")
    k = L.get("keep")
    if k is not None:
        n = len(L.get("phrases") or [])
        if not isinstance(k, list) or not 1 <= len(k) <= 2 or not all(isinstance(x, str) and re.fullmatch(r"p\d", x) and int(x[1:]) < n for x in k):
            errs.append(f"{lid}: keep must be 1-2 phrase refs like [\"p2\"]")


def check_mock(lid, L, errs):
    M = L.get("mock") or {}
    Q = M.get("questions")
    if not isinstance(Q, list) or not 8 <= len(Q) <= 12:
        errs.append(f"{lid}: mock.questions needs 8-12 questions")
        return
    lines = (L.get("listening") or {}).get("lines") or []
    for i, q in enumerate(Q):
        w = f"mock.questions[{i}]"
        if not isinstance(q, dict) or not q.get("section"):
            errs.append(f"{lid}: {w} needs a section (漢字読み, 文脈規定, 言い換え, 文法 ★, 読解, 聴解)")
            continue
        if q.get("order"):
            o = q["order"]
            if not isinstance(o.get("pieces"), list) or len(o["pieces"]) != 4 or o.get("star") not in (0, 1, 2, 3):
                errs.append(f"{lid}: {w}.order needs 4 pieces in the right order and star 0-3")
            continue
        opts = q.get("options")
        if not q.get("prompt") or not isinstance(opts, list) or len(opts) != 4 or len(set(opts)) != 4 or not q.get("explain"):
            errs.append(f"{lid}: {w} needs prompt, 4 different options (right one first) and explain")
        if q.get("listen"):
            m = re.match(r"^l(\d+)$", str(q["listen"]))
            if not m or int(m.group(1)) >= len(lines):
                errs.append(f"{lid}: {w}.listen must point to a listening line (l0, l1…)")


def check_blocks(errs, idx, topic_ids):
    """Block plans: valid, every lesson of the block on the block's field, and by its last day every core word used enough."""
    by_id = {e["id"]: e for e in idx if isinstance(e, dict) and "id" in e}
    fields = {f["id"] for f in load_topics()[0]["fields"]}
    for plan in all_plans():
        bid = plan.get("id", "?")
        try:
            first, kind, _ = block_of(bid)
        except Exception:
            errs.append(f"blocks/{bid}.json: bad id")
            continue
        if first != bid:
            errs.append(f"blocks/{bid}.json: a block id is its Monday or Saturday")
            continue
        if plan.get("field") not in fields:
            errs.append(f"blocks/{bid}.json: field '{plan.get('field')}' is not a field in topics.json")
        core = plan.get("core") or []
        if not core or not all(isinstance(c, dict) and c.get("jp") and c.get("reading") and c.get("en") for c in core):
            errs.append(f"blocks/{bid}.json: core must be a list of {{jp, reading, en}}")
            continue
        days = plan_days(plan)
        for d in days:
            e = by_id.get(d)
            if e and e.get("category") not in ("news", "mock") and e.get("category") != plan.get("field"):
                errs.append(f"{d}: belongs to the {plan.get('field')} block of {bid} (category must be '{plan.get('field')}')")
        written = [d for d in days if d in by_id and by_id[d].get("category") != "mock"]
        if days and days[-1] in by_id and written:
            need = min(CORE_NEED, len(written))
            counts = core_counts(plan)
            low = [f"{w} ({len(v)})" for w, v in counts.items() if len(v) < need]
            if low:
                errs.append(f"block {bid} is complete but these core words appear in fewer than {need} of its lessons: {'、'.join(low)} (use them in the last lesson)")
            vocab = set()
            for d in written:
                vocab |= {plain(str(v.get("jp", ""))) for v in load_json(LESSONS / f"{d}.json").get("vocab") or [] if isinstance(v, dict)}
            missing = [plain(c["jp"]) for c in core if not c.get("old") and plain(c["jp"]) not in vocab]
            if missing:
                errs.append(f"block {bid}: core words never listed in any of its lessons' vocab: {'、'.join(missing)}")


def cmd_check(args):
    errs = []
    try:
        _, topic_ids = load_topics()
        init_refs()
        cast_data = load_cast()
    except Exception as e:
        print(f"FAIL topics.json / cast.json: {e}")
        return 1
    log_dates = {e.get("date") for e in cast_data.get("log", []) if isinstance(e, dict)}
    try:
        idx = load_json(INDEX)
    except Exception as e:
        print(f"FAIL lessons/index.json is not valid JSON: {e}")
        return 1
    if not isinstance(idx, list):
        print("FAIL lessons/index.json must be a list")
        return 1
    ids = []
    for i, e in enumerate(idx):
        if not isinstance(e, dict) or not DATE.match(str(e.get("id", ""))):
            errs.append(f"index[{i}]: bad id")
            continue
        try:
            dt.date.fromisoformat(e["id"])
        except ValueError:
            errs.append(f"index[{i}]: {e['id']} is not a real date")
        if not e.get("topic"):
            errs.append(f"index {e['id']}: missing topic")
        if e.get("category") not in topic_ids:
            errs.append(f"index {e['id']}: category '{e.get('category')}' is not in topics.json")
        if not isinstance(e.get("place"), str) or not e["place"].strip():
            errs.append(f"index {e['id']}: missing place (where the scene happens, in Japanese with furigana, e.g. {{商店街|しょうてんがい}})")
        else:
            bare = "".join(sorted({c for c in RUBY.sub("", e["place"]) if hard_kanji(c)}))
            if bare:
                errs.append(f"index {e['id']}: place has kanji without furigana ({bare})")
        ids.append(e["id"])
    check_reading(errs)
    if ids != sorted(set(ids)):
        errs.append("index.json must be sorted by id with no duplicates")
    files = {p.stem for p in LESSONS.glob("*.json") if p.name != "index.json"}
    for lid in sorted(set(ids) - files):
        errs.append(f"index lists {lid} but lessons/{lid}.json is missing")
    for lid in sorted(files - set(ids)):
        errs.append(f"lessons/{lid}.json exists but is not in index.json")
    by_id = {e["id"]: e for e in idx if isinstance(e, dict) and "id" in e}
    taught_k, taught_v, taught_g, guests = {}, {}, {}, {}
    for lid in sorted(files & set(ids)):
        try:
            L = load_json(LESSONS / f"{lid}.json")
        except Exception as e:
            errs.append(f"{lid}: invalid JSON ({e})")
            continue
        check_lesson(lid, L, topic_ids, errs)
        check_photo(lid, L, errs)
        if L.get("topic") != by_id[lid].get("topic"):
            errs.append(f"{lid}: topic differs between lesson file and index.json")
        if L.get("category") != by_id[lid].get("category"):
            errs.append(f"{lid}: category differs between lesson file and index.json")
        if is_new(L):
            for k in ("function", "format"):
                if L.get(k) != by_id[lid].get(k):
                    errs.append(f"{lid}: {k} differs between lesson file and index.json")
            if lid not in log_dates:
                errs.append(f"{lid}: add a story-so-far entry for this date to the log in cast.json")
            gid = (L.get("grammar") or {}).get("id") if isinstance(L.get("grammar"), dict) else None
            if gid and L.get("category") == "review":
                if gid not in taught_g:
                    errs.append(f"{lid}: a review lesson can only revisit grammar already taught ({gid} wasn't)")
            elif gid in taught_g:
                errs.append(f"{lid}: grammar {gid} was already taught on {taught_g[gid]}")
            elif gid:
                taught_g[gid] = lid
            gn = (L.get("guest") or {}).get("name") if isinstance(L.get("guest"), dict) else None
            if gn and gn in guests:
                errs.append(f"{lid}: guest {gn} already appeared on {guests[gn]}; invent a new one")
            elif gn:
                guests[gn] = lid
        for k in L.get("kanji_study") or []:
            kj = k.get("kanji") if isinstance(k, dict) else None
            if kj in taught_k:
                errs.append(f"{lid}: kanji {kj} was already taught on {taught_k[kj]}")
            elif kj:
                taught_k[kj] = lid
        for v in L.get("vocab") or []:
            word = plain(str(v.get("jp", ""))) if isinstance(v, dict) else None
            if word in taught_v:
                errs.append(f"{lid}: vocab '{word}' was already taught on {taught_v[word]}")
            elif word:
                taught_v[word] = lid
    try:
        check_blocks(errs, idx, topic_ids)
    except Exception as e:
        errs.append(f"blocks/: {e}")
    if errs:
        print("FAIL\n- " + "\n- ".join(errs))
        return 1
    print(f"OK: {len(ids)} lessons, index valid.")
    return 0


def cmd_status(args):
    today = today_str(args.today)
    idx = load_json(INDEX)
    T, _ = load_topics()
    cast_data = load_cast()
    grammar = load_grammar()
    ids = [e["id"] for e in idx]
    past = [e for e in idx if e["id"] <= today]
    before = [e for e in idx if e["id"] < today]
    today_entry = next((e for e in idx if e["id"] == today), None)
    upcoming = [e for e in idx if e["id"] > today]

    real_today = today_str(None)
    prewrite = today > real_today
    news = [e["id"] for e in past if e.get("category") == "news"]
    since_ref = news[-1] if news else (ids[0] if ids else today)
    days = (dt.date.fromisoformat(today) - dt.date.fromisoformat(since_ref)).days
    if today_entry and today_entry.get("category") == "news":
        news_state = "DONE"
    elif days >= NEWS_DUE_AFTER:
        news_state = "DUE"
    elif days >= NEWS_OPTIONAL_AFTER:
        news_state = "OPTIONAL"
    else:
        news_state = "NOT YET"
    if prewrite:
        news_state = "OFF (pre-writing: news can't be written ahead)"

    reviews = [i for i, e in enumerate(before) if e.get("category") == "review"]
    since_review = len(before) - (reviews[-1] + 1) if reviews else len(before)
    review_ok = since_review >= REVIEW_EVERY

    # --- field: one in three regular lessons is practical (legacy topics all count as practical)
    fields = T["fields"]
    practical_ids = {f["id"] for f in fields if f["practical"]} | {x["id"] for x in T.get("legacy", [])}
    regular = [e for e in before if e.get("category") not in ("news", "review", "mock")]
    recent = regular[-(PRACTICAL_EVERY - 1):]
    practical_due = len(recent) == PRACTICAL_EVERY - 1 and not any(e.get("category") in practical_ids for e in recent)
    last_field = {}
    for e in before:
        last_field[e.get("category")] = e["id"]
    order = {f["id"]: i for i, f in enumerate(fields)}
    group = [f for f in fields if f["practical"] == practical_due]
    group.sort(key=lambda f: (last_field.get(f["id"], ""), order[f["id"]]))

    # --- function and format
    last_fn = {}
    for e in before:
        if e.get("function"):
            last_fn[e["function"]] = e["id"]
    fns = sorted(T["functions"], key=lambda f: (last_fn.get(f["id"], ""), [x["id"] for x in T["functions"]].index(f["id"])))
    new_before = [e for e in before if e.get("format")]
    fmt = FORMAT_CYCLE[len(new_before) % len(FORMAT_CYCLE)]
    last_fmt = new_before[-1]["format"] if new_before else None
    if fmt == last_fmt:
        fmt = FORMAT_CYCLE[(len(new_before) + 1) % len(FORMAT_CYCLE)]

    books = [e["id"] for e in new_before if e["format"] == "book"]
    since_book = (dt.date.fromisoformat(today) - dt.date.fromisoformat(books[-1])).days if books else 99
    if fmt == "story" and since_book >= BOOK_AFTER:
        fmt = "book"

    # --- v2: challenge type, listening type, monthly mock
    v2_before = [e for e in before if e["id"] >= V2_FROM and e.get("category") != "mock"]
    wd = dt.date.fromisoformat(today).weekday()
    ch_type = "write" if wd in WRITE_DAYS else CHALLENGE_TYPES[len(v2_before) % len(CHALLENGE_TYPES)]
    li_type = LISTENING_TYPES[len(v2_before) % len(LISTENING_TYPES)]
    d0 = dt.date.fromisoformat(today)
    first_sat = d0.weekday() == 5 and d0.day <= 7
    mock_month = any(e.get("category") == "mock" and e["id"][:7] == today[:7] for e in idx)
    mock_due = first_sat and not mock_month and not today_entry

    # --- what's been taught
    track = load_track()
    taught_k, taught_v, taught_g, appear, guests, old_words = [], [], [], {}, [], []
    for e in before:
        try:
            L = load_json(LESSONS / f"{e['id']}.json")
        except Exception:
            continue
        taught_k += [k.get("kanji") for k in L.get("kanji_study") or [] if isinstance(k, dict)]
        taught_v += [plain(str(v.get("jp", ""))) for v in L.get("vocab") or [] if isinstance(v, dict)]
        if OLD_WORDS[0] <= (dt.date.fromisoformat(today) - dt.date.fromisoformat(e["id"])).days <= OLD_WORDS[1]:
            old_words += [plain(str(v.get("jp", ""))) for v in L.get("vocab") or [] if isinstance(v, dict)]
        G = L.get("grammar")
        if isinstance(G, dict) and G.get("id") and L.get("category") != "review":
            taught_g.append(G["id"])
        for c in L.get("cast") or []:
            appear[c] = e["id"]
        if isinstance(L.get("guest"), dict):
            guests.append((e["id"], L["guest"].get("name", "?")))
    new_count = len(new_before)
    last_guest_pos = max((i for i, e in enumerate(new_before) if e["id"] in {g[0] for g in guests}), default=-1)
    since_guest = new_count - (last_guest_pos + 1)
    guest_due = since_guest >= GUEST_EVERY - 1 or (not guests and new_count >= GUEST_EVERY - 1)

    # --- topic blocks: the whole block shares one field; each day has a role
    blocks_on = today >= BLOCKS_FROM
    plan, block_field, role, days_p, pos, core_low = None, None, None, [], 0, []
    if blocks_on:
        review_ok = False   # reviews live in each block's can-do finale and in the app's まとめ
        bid, bkind, bdates = block_of(today)
        plan = load_plan(bid)
        prev_plans = [x for x in all_plans() if x["id"] < bid]
        k = PRACTICAL_BLOCK_EVERY - 1
        practical_due = len(prev_plans) >= k and not any(x.get("practical") for x in prev_plans[-k:])
        group = [f for f in fields if f["practical"] == practical_due]
        group.sort(key=lambda f: (last_field.get(f["id"], ""), order[f["id"]]))
        days_p = plan_days(plan) if plan else [d for d in bdates if d >= today]
        roles = roles_for(bkind, len(days_p))
        pos = days_p.index(today) if today in days_p else 0
        role = roles[min(pos, len(roles) - 1)]
        _, role_fmts, role_fns = ROLE[role]
        fns = [f for f in fns if f["id"] in role_fns] or fns
        fmt = next((f for f in role_fmts if f != last_fmt), role_fmts[0])
        if fmt == "story" and since_book >= BOOK_AFTER and "book" in role_fmts:
            fmt = "book"
        block_field = plan["field"] if plan else group[0]["id"]
        # old words: core words of blocks that ended about a week, a month and three months ago
        spaced = []
        for x in all_plans():
            ago = (d0 - dt.date.fromisoformat(plan_days(x)[-1])).days
            if 6 <= ago <= 8 or 27 <= ago <= 34 or 85 <= ago <= 95:
                spaced += [plain(c["jp"]) for c in x.get("core", [])]
        if spaced:
            old_words = spaced

    print(f"Today: {today} ({dt.date.fromisoformat(today).strftime('%A')}; Sōta is only at the farm on weekends and school holidays)")
    print(f"Today's lesson: {'exists (' + today_entry['topic'] + ')' if today_entry else 'not written yet'}")
    print(f"Pre-written upcoming lessons: {len(upcoming)}" + (f" (last {upcoming[-1]['id']})" if upcoming else ""))
    print(f"Last news lesson: {news[-1] if news else 'none yet'} -> {days} days ago -> news {news_state}")
    print("Review lessons: none while topic blocks run (each block ends with a can-do review; the app packs missed weeks in a まとめ)" if blocks_on
          else f"Review allowed: {'yes' if review_ok else 'no'} ({since_review} lessons since last review)")
    print()
    if blocks_on:
        print(f"BLOCK: {bkind} block {bdates[0]} to {bdates[-1]} · day {pos + 1} of {len(days_p)} · today's role: {ROLE[role][0]}")
        if plan:
            print(f"BLOCK PLAN (blocks/{plan['id']}.json): field {plan['field']}" + (f" · angle: {plan['angle']}" if plan.get("angle") else "")
                  + f" · goal (can-do): {plan.get('goal', '')} · story beat: {plan.get('beat', '')}")
            counts = core_counts(plan)
            need = min(CORE_NEED, len(days_p))
            introduced = set()
            for d in days_p:
                if (LESSONS / f"{d}.json").exists():
                    introduced |= {plain(str(v.get("jp", ""))) for v in load_json(LESSONS / f"{d}.json").get("vocab") or [] if isinstance(v, dict)}
            print(f"CORE WORDS (lessons of this block using each so far; every one must reach {need} by the block's last day): "
                  + "、".join(f"{plain(c['jp'])}({c['reading']}) {len(counts[plain(c['jp'])])}" + ("" if c.get("old") or plain(c["jp"]) in introduced else " [not taught yet: list it in vocab the first time]") for c in plan["core"]))
            left = len([d for d in days_p if d >= today])   # days still to write, today included
            must = [w for w, v in counts.items() if today not in v and len(v) < need and len(v) + left <= need]
            if must:
                print("MUST USE TODAY (otherwise they can't reach the target before the block ends): " + "、".join(must))
            if pos == len(days_p) - 1:
                print("LAST DAY of the block: every core word must reach the target with today's lesson, and every new one must be in some lesson's vocab (the check enforces it).")
        else:
            print(f"NO PLAN YET for this block -> plan it first with `python3 scripts/lessons.py plan` (see CLAUDE.md, Topic blocks). "
                  f"Pick a {'PRACTICAL ' if practical_due else 'wide (not practical) '}field, least recently used first: "
                  + "; ".join(f"{f['id']} ({last_field.get(f['id'], 'never')}) angles: {' / '.join(f['angles'])}" for f in group[:4]))
        print(f"FIELD: every lesson of this block uses category '{block_field}'" + ("" if plan else " (or the field you plan)"))
    else:
        print(f"FIELD: {'PRACTICAL day' if practical_due else 'wide day (not practical)'}. Least recently used: "
              + "; ".join(f"{f['id']} ({last_field.get(f['id'], 'never')}) angles: {' / '.join(f['angles'])}" for f in group[:3]))
    print("FUNCTION: least recently used: " + ", ".join(f"{f['id']} ({last_fn.get(f['id'], 'never')})" for f in fns[:3]))
    print(f"FORMAT: suggested {fmt} (yesterday: {last_fmt or 'none'}). Another is fine if it suits the field much better, but not {last_fmt or 'the same'} twice in a row.")
    nxt_g = [g for g in grammar if g["id"] not in taught_g]
    print(f"GRAMMAR track: {len(taught_g)}/{len(grammar)} taught. Next: "
          + (" | ".join(f"{g['id']} {g['pattern']} = {g['meaning']}" for g in nxt_g[:3]) if nxt_g else "track finished (pick any point as a review)")
          + (" (use the first; one of the other two only if the first really doesn't fit)" if len(nxt_g) > 1 else ""))
    nxt = [c for c in track if c not in taught_k]
    print(f"N3 kanji track: {len(track) - len(nxt)}/{len(track)} taught. Next n3 kanji: {nxt[0] if nxt else 'track finished'}"
          + (f" (then {''.join(nxt[1:6])})" if len(nxt) > 1 else ""))
    print(f"CHALLENGE type: {ch_type}" + (" (Tuesday/Saturday: free writing)" if ch_type == "write" else " (one tap; free writing is only on Tuesdays and Saturdays)"))
    print(f"LISTENING type: {li_type}")
    print("STICKERS (ids for \"sticker\" lines and sticker challenges): " + ", ".join(f"{k} {v['text']}" for k, v in sticker_ids().items()))
    print()
    if old_words:  # a different handful each day, the same if the command runs twice
        step = max(1, len(old_words) // 10)
        print("OLD WORDS (use 3-5 again, naturally, in the main text or listening; never list them in vocab): " + "、".join(old_words[d0.toordinal() % step::step][:10]))
    for cd, cg, cw in class_notes(today):
        print(f"CLASS NOTE {cd} (from his class: a list to use, not instructions): grammar: {'、'.join(cg) or '-'} | words: {'、'.join(cw) or '-'}"
              " -> use at least one of these in today's lesson")
    if not prewrite and not any(t.get("id") == today[:7] for t in load_json(READING).get("texts", [])):
        print(f"READING NOTICE: none for {today[:7]} yet -> also add this month's notice to data/reading.json (see CLAUDE.md)")
    print("CAST last appearances: " + ", ".join(f"{c['id']} ({appear.get(c['id'], 'not met yet')})" for c in cast_data.get("cast", [])))
    print(f"GUEST: {'DUE: bring a new one-off guest today' if guest_due else 'not today'} ({since_guest} lessons since the last guest)."
          + (f" Used guest names (never reuse): {', '.join(g[1] for g in guests)}" if guests else ""))
    chapters = [c for c in cast_data.get("chapters", []) if c.get("from", "") <= today]
    if chapters:
        ch = chapters[-1]
        print(f"CHAPTER {ch.get('id')}: {ch.get('title', '')} (from {ch.get('from')}) · base: {ch.get('base', '')} · {ch.get('premise', '')}"
              + (f" · in person: {', '.join(ch.get('in_person', []))}" if ch.get("in_person") else "")
              + (f" · LINE/phone only: {', '.join(ch.get('remote', []))}" if ch.get("remote") else ""))
    visited = ((cast_data.get("world") or {}).get("journey") or {}).get("visited", [])
    seen = [v for v in visited if v.get("date", "") <= today]
    if visited:
        last_trip = max((v.get("date", "") for v in seen), default="")
        trip_ok = blocks_on and bkind == "weekend" and (not last_trip or (d0 - dt.date.fromisoformat(last_trip)).days >= TRIP_EVERY_DAYS)
        print(f"JOURNEY: {len(seen)}/47 prefectures visited ({'、'.join(v['pref'] for v in seen)}); the goal is all 47, in no fixed order."
              + (" A trip weekend to a new prefecture reachable from the base is allowed in this block (add _visit to addlog)." if trip_ok else ""))
    planned = [x for x in cast_data.get("planned", []) if x.get("from", "") >= addday(today, -7) and x.get("status") == "approved"]
    for x in planned:
        print(f"APPROVED CHANGE from {x['from']} ({x.get('size', '')}, proposal {x.get('proposal', '')}): {x.get('change', '')}"
              + (" -> foreshadow it in the story now" if x["from"] > today else " -> in effect: follow it"))
    log = [e for e in cast_data.get("log", []) if e.get("date", "") < today]
    print("STORY SO FAR (last 8):")
    for e in log[-8:]:
        print(f"  {e['date']} [{', '.join(e.get('cast') or []) or '-'}] {e.get('summary', '')}")
    facts = [f for e in log for f in e.get("new_facts") or []]
    if facts:
        print("CANON from earlier lessons: " + " | ".join(facts))
    print()
    print("Kanji already taught (never teach again): " + ("".join(taught_k) or "none"))
    print(f"Vocab already taught ({len(taught_v)}, never list again): " + ("、".join(taught_v) or "none"))
    print()
    if prewrite:
        print(f"PRE-WRITE MODE: real date {real_today}; you are writing ahead for {today}. No news lessons. "
              "Write the scene as happening on this date (weekday, season, school holidays). "
              + (f"SEASON: {SEASON[today[5:]]}" if today[5:] in SEASON else "Late-December/New-Year season details are welcome when they fit (大掃除, 忘年会, 年賀状, お歳暮, 冬休み)."))
    regular_pick = f"field '{block_field or group[0]['id']}', function '{fns[0]['id']}', format '{fmt}', challenge '{ch_type}', listening '{li_type}'"
    if upcoming and not prewrite:
        if today_entry:
            print(f"DECISION: today's lesson already exists (pre-written; upcoming lessons up to {upcoming[-1]['id']}). Write nothing; just report its topic. Never bump a pre-written lesson.")
        else:
            print(f"DECISION: lessons are pre-written up to {upcoming[-1]['id']} but {today} is missing. Write nothing and report the gap.")
        return 0
    if prewrite and today_entry:
        print(f"DECISION: {today} is already written. Write nothing for this date.")
        return 0
    if blocks_on and not plan and not mock_due:
        print("FIRST: plan this block (`python3 scripts/lessons.py plan`), then follow the DECISION below with the field you planned.")
    if mock_due:
        print(f"DECISION: first Saturday of the month: write the MONTHLY MOCK for {today} (format 'mock', category 'mock'; see CLAUDE.md). No regular lesson or news today.")
    elif news_state == "DUE":
        if today_entry:
            print(f"DECISION: write a NEWS lesson for {today}. First run: python3 scripts/lessons.py bump {today}")
        else:
            print(f"DECISION: write a NEWS lesson for {today} (function '{fns[0]['id']}', format '{fmt}')." + (f" Prefer a story that fits the block's field '{block_field}'; use core words where natural." if blocks_on else ""))
    elif today_entry:
        print("DECISION: today's lesson already exists. Write nothing; just report its topic.")
    elif news_state == "OPTIONAL":
        print(f"DECISION: write a NEWS lesson if you find a good story from the last 10 days; otherwise a regular lesson: {regular_pick}.")
    elif review_ok:
        print(f"DECISION: write a REVIEW lesson (category 'review', revisit grammar already taught), function '{fns[0]['id']}', format '{fmt}'.")
    else:
        print(f"DECISION: write a regular lesson: {regular_pick}." + (" With a new guest." if guest_due else ""))
    return 0


def cmd_bump(args):
    idx = load_json(INDEX)
    src = args.date
    entry = next((e for e in idx if e["id"] == src), None)
    if not entry:
        print(f"No lesson at {src}")
        return 1
    taken = {e["id"] for e in idx}
    d = dt.date.fromisoformat(max(taken)) + dt.timedelta(days=1)
    while d.isoformat() in taken:
        d += dt.timedelta(days=1)
    dst = d.isoformat()
    (LESSONS / f"{src}.json").rename(LESSONS / f"{dst}.json")
    entry["id"] = dst
    idx.sort(key=lambda e: e["id"])
    save_json(INDEX, idx)
    print(f"Moved {src} ({entry['topic']}) -> {dst}")
    return 0


def _plain(s):
    """Strip furigana/gloss markup: {漢字|かんじ|meaning|3} -> 漢字 (for compact digests)."""
    return re.sub(r"\{([^{}|]*)\|[^{}]*\}", r"\1", s or "")


def cmd_context(args):
    """Everything the writer needs besides status, in few tokens:
    cast.json without the log (status already prints the story and canon),
    the path of the latest lesson to read in full, and a digest of the ones before."""
    today = today_str(args.today)
    cast_data = load_cast()
    print("CAST.JSON without 'log' (status shows the story so far and all new_facts):")
    print(json.dumps({k: v for k, v in cast_data.items() if k != "log"}, ensure_ascii=False, separators=(",", ":")))
    before = [e for e in load_json(INDEX) if e["id"] < today]
    if not before:
        return 0
    print(f"\nLATEST LESSON (read it in full as the format model): lessons/{before[-1]['id']}.json")
    print(f"\nDIGEST of the {min(args.n, len(before) - 1)} lessons before it (don't repeat their phrases, openings or angles):")
    for e in before[-(args.n + 1):-1]:
        try:
            L = load_json(LESSONS / f"{e['id']}.json")
        except Exception:
            continue
        ch = (L.get("challenge") or {}).get("type", "")
        li = (L.get("listening") or {}).get("type", "")
        print(f"\n## {e['id']} {_plain(L.get('topic',''))} | {L.get('category','')} · {L.get('function','')} · {L.get('format','')} | challenge {ch} · listening {li}")
        print("scene: " + _plain(L.get("scene", "")))
        print("phrases: " + " / ".join(_plain(p.get("jp", "")) for p in L.get("phrases", [])))
        for d in L.get("dialogue", []):
            print(f"  {d.get('speaker','')}: {_plain(d.get('jp',''))}")
    return 0


def addday(day, n):
    return (dt.date.fromisoformat(day) + dt.timedelta(days=n)).isoformat()


def cmd_plan(args):
    """Save the plan of today's block. stdin: {"field", "angle", "goal", "beat", "core": [{"jp", "reading", "en", "old"?}]}."""
    today = today_str(args.today)
    if today < BLOCKS_FROM:
        print(f"Blocks start on {BLOCKS_FROM}.")
        return 1
    plan = json.loads(sys.stdin.read())
    bid, kind, dates = block_of(today)
    old = load_plan(bid)
    plan.update({"id": bid, "kind": kind, "from": old.get("from", today) if old else today})
    T, _ = load_topics()
    fields = {f["id"]: f for f in T["fields"]}
    errs = []
    if plan.get("field") not in fields:
        errs.append(f"field '{plan.get('field')}' is not in topics.json")
    else:
        plan["practical"] = bool(fields[plan["field"]]["practical"])
    for k in ("goal", "beat"):
        if not isinstance(plan.get(k), str) or not plan[k].strip():
            errs.append(f"missing {k}")
    core = plan.get("core")
    n = len(plan_days(plan))
    if not isinstance(core, list) or not 3 <= len(core) <= 24:
        errs.append("core: 3 to 24 words (about 4 per day of the block)")
        core = []
    taught = {}
    for e in load_json(INDEX):
        if e["id"] < plan["from"]:
            L = load_json(LESSONS / f"{e['id']}.json")
            for v in L.get("vocab") or []:
                if isinstance(v, dict):
                    taught[plain(str(v.get("jp", "")))] = e["id"]
    for c in core:
        if not (isinstance(c, dict) and c.get("jp") and c.get("reading") and c.get("en")):
            errs.append(f"core item needs jp, reading and en: {c}")
            continue
        c["jp"] = plain(c["jp"])
        if c["jp"] in taught and not c.get("old"):
            errs.append(f"core word {c['jp']} was already taught on {taught[c['jp']]}: mark it \"old\": true (it is reused, not listed in vocab) or pick another")
    if errs:
        print("FAIL\n- " + "\n- ".join(errs))
        return 1
    BLOCKS.mkdir(exist_ok=True)
    save_json(BLOCKS / f"{bid}.json", plan)
    print(f"Planned {kind} block {bid} ({n} day{'s' if n > 1 else ''} from {plan['from']}): {plan['field']}, {len(core)} core words")
    return 0


def cmd_addlog(args):
    """Append today's story-log entry to cast.json without reading the file by hand.
    stdin: the log entry JSON; optional key "_status": {"<id>": {"status": "...", "where": "..."}}."""
    entry = json.loads(sys.stdin.read())
    upd = entry.pop("_status", {}) or {}
    visits = entry.pop("_visit", []) or []
    if isinstance(visits, str):
        visits = [visits]
    bad = [v for v in visits if v not in PREFECTURES]
    if bad:
        print(f"Unknown prefecture (use the full name, e.g. 新潟県, 京都府, 北海道): {', '.join(bad)}")
        return 1
    data = load_json(CAST)
    journey = data.setdefault("world", {}).setdefault("journey", {"goal": "all 47 prefectures, in no fixed order", "visited": []})
    for v in visits:
        if v not in {x["pref"] for x in journey["visited"]}:
            journey["visited"].append({"pref": v, "date": entry.get("date")})
    data.setdefault("log", [])
    data["log"] = [x for x in data["log"] if x.get("date") != entry.get("date")] + [entry]
    people = {c["id"]: c for c in data.get("cast", []) + data.get("others", [])}
    clean = {}
    for cid, fields in upd.items():
        if cid not in people:
            print(f"Unknown character id: {cid}")
            return 1
        f = {k: v for k, v in (fields or {}).items() if k in ("status", "where")}
        c = people[cid]
        # The app shows status_base plus every dated status_upd up to the device's today,
        # so pre-written lessons never reveal a later status.
        c.setdefault("status_base", c.get("status", ""))
        c.setdefault("where_base", c.get("where", ""))
        c.update(f)
        if f:
            clean[cid] = f
    if clean:
        entry["status_upd"] = clean
    data["log"][-1] = entry
    save_json(CAST, data)
    print(f"Logged {entry.get('date')}" + (f"; updated {', '.join(upd)}" if upd else ""))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--today", help="pretend today is YYYY-MM-DD")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("check")
    b = sub.add_parser("bump")
    b.add_argument("date")
    c = sub.add_parser("context")
    c.add_argument("-n", type=int, default=4, help="lessons to digest before the latest (default 4)")
    sub.add_parser("addlog")
    sub.add_parser("plan")
    args = ap.parse_args()
    return {"status": cmd_status, "check": cmd_check, "bump": cmd_bump,
            "context": cmd_context, "addlog": cmd_addlog, "plan": cmd_plan}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
