"""Reading Wikipedia (MediaWiki API) and Wikidata: crawling categories, page details, infobox and cabinet
parsing, pageviews. Network only; nothing here writes to the database except fetch_pageviews."""
import re
import time

import mwparserfromhell
import requests

# Subcategories never followed: duplicates of other branches, or not answers (posters, lists, diaspora).
SKIP_SUBCAT = re.compile(
    r"Lists? of|Wikipedia categories|posters|title cards|video covers|descent|"
    r"by populated place|by administrative unit|awards|Works by", re.I)
SKIP_PAGE = re.compile(r"^(Lists? of|Timeline of|Outline of|Index of|Discography of)\b|discography$|"
                       r"^(President|Prime Minister) of Pakistan$", re.I)
ROLE_WORDS = re.compile(
    r"\b(vocals?|guitars?|bass|drums?|keyboards?|percussion|singer|producer|tabla|flute|"
    r"violin|sitar|rhythm|lead|backing|programming|songwriter|composer)\b", re.I)
MEMBER_FIELDS = ("members", "current_members", "past_members", "former_members")
MAX_PAGES_PER_CATEGORY = 8000  # stops a runaway crawl if a subcategory branches into everything

API = "https://en.wikipedia.org/w/api.php"
DELAY = 1.0  # seconds between requests; Wikipedia rate-limits anonymous clients hard
S = requests.Session()
S.headers["User-Agent"] = "musillion-catalog-builder/0.2 (local research script)"


def api(**params):
    params.update(action="query", format="json", formatversion=2, maxlag=5)
    for attempt in range(8):
        try:
            r = S.get(API, params=params, timeout=60)
        except requests.ConnectionError as e:  # network dropped or switched: wait and retry
            print(f"    connection error ({e.__class__.__name__}), retrying in 15s", flush=True)
            time.sleep(15)
            continue
        if r.status_code == 429 or (r.ok and r.json().get("error", {}).get("code") == "maxlag"):
            wait = int(r.headers.get("Retry-After", 30))
            print(f"    rate-limited, waiting {wait}s", flush=True)
            time.sleep(wait)
            continue
        r.raise_for_status()
        time.sleep(DELAY)
        data = r.json()
        if "error" in data:
            raise RuntimeError(data["error"])
        return data
    raise RuntimeError("Wikipedia kept rate-limiting; try again later")


def api_all(**params):
    """Yield every response of a query, following 'continue'."""
    while True:
        data = api(**params)
        yield data
        if "continue" not in data:
            return
        params.update(data["continue"])


def batches(items, n=50):
    items = list(items)
    for i in range(0, len(items), n):
        yield items[i:i + n]


def strip_qualifier(title):
    """'Strings (band)' -> 'Strings'"""
    return re.sub(r"\s*\([^)]*\)$", "", title).strip()


def crawl(roots):
    """Return {pageid: title} for every article under the roots, down to each root's depth."""
    pages, seen = {}, set()
    for root, depth in roots.items():
        frontier = [("Category:" + root, 0)]
        while frontier:
            cat, d = frontier.pop()
            if cat in seen:
                continue
            seen.add(cat)
            for data in api_all(list="categorymembers", cmtitle=cat, cmnamespace="0|14",
                                cmtype="page|subcat", cmlimit=500):
                for m in data["query"]["categorymembers"]:
                    if m["ns"] == 14:
                        if d < depth and not SKIP_SUBCAT.search(m["title"]):
                            frontier.append((m["title"], d + 1))
                    elif not SKIP_PAGE.search(m["title"]):
                        pages[m["pageid"]] = m["title"]
            if len(pages) > MAX_PAGES_PER_CATEGORY:
                print(f"    stopped at {len(pages)} pages: lower a depth in CATEGORIES", flush=True)
                return pages
        print(f"    {root}: {len(pages)} pages so far ({len(seen)} categories read)", flush=True)
    return pages


def enrich(pageids):
    """{pageid: {title, description, redirects, disambig}} for each existing article."""
    out = {}
    for batch in batches(pageids):
        for data in api_all(pageids="|".join(map(str, batch)), prop="redirects|description|pageprops",
                            rdprop="title|fragment", rdnamespace=0, rdlimit="max", ppprop="disambiguation"):
            for p in data["query"]["pages"]:
                if p.get("missing") or p.get("ns") != 0:
                    continue
                d = out.setdefault(p["pageid"], dict(title=p["title"], description=None,
                                                     redirects=[], disambig=False))
                d["description"] = p.get("description") or d["description"]
                # a redirect to a section ("Strings (band)#Members") is not another name for the page
                d["redirects"] += [r["title"] for r in p.get("redirects", []) if not r.get("fragment")]
                d["disambig"] |= "pageprops" in p
    return out


def wikitexts(pageids):
    out = {}
    for batch in batches(pageids):
        for data in api_all(pageids="|".join(map(str, batch)), prop="revisions",
                            rvprop="content", rvslots="main"):
            for p in data["query"]["pages"]:
                if p.get("revisions"):
                    out[p["pageid"]] = p["revisions"][0]["slots"]["main"]["content"]
    return out


def resolve(titles):
    """{link title: pageid} for links that point at an existing article (following redirects)."""
    out = {}
    for batch in batches(titles):
        q = api(titles="|".join(batch), redirects=1)["query"]
        normalized = {n["from"]: n["to"] for n in q.get("normalized", [])}
        redirected = {r["from"]: r["to"] for r in q.get("redirects", [])}
        ids = {p["title"]: p["pageid"] for p in q["pages"] if "pageid" in p and p.get("ns") == 0}
        for t in batch:
            final = normalized.get(t, t)
            final = redirected.get(final, final)
            if final in ids:
                out[t] = ids[final]
    return out


def parse_members(wikitext):
    """Band members listed in an infobox: (linked [(title, shown text)], unlinked [names])."""
    linked, unlinked = [], []
    for tpl in mwparserfromhell.parse(wikitext).filter_templates(recursive=False):
        name = str(tpl.name).strip().lower()
        if not name.startswith(("infobox musical artist", "infobox band")):
            continue
        for field in MEMBER_FIELDS:
            if not tpl.has(field):
                continue
            value = str(tpl.get(field).value)
            value = re.sub(r"<ref[^>]*/>|<ref.*?</ref>|<!--.*?-->", "", value, flags=re.S)
            value = re.sub(r"\{\{\s*(efn|refn|sfn|cn|citation needed)[^{}]*\}\}", "", value, flags=re.I)
            for link in mwparserfromhell.parse(value).filter_wikilinks():
                title = str(link.title).split("#")[0].strip()
                if title and ":" not in title and not ROLE_WORDS.search(title):
                    linked.append((title, str(link.text).strip() if link.text else title))
            text = re.sub(r"\[\[[^\]]*\]\]", "\n", value)
            text = re.sub(r"<br\s*/?>|\{\{[^|}]*\|?|\}\}|\||\*|,|;|•|\n", "\n", text)
            for token in text.split("\n"):
                token = re.sub(r"\([^)]*\)|[–—-]\s*$", "", token).strip(" -–—:")
                if (3 <= len(token) <= 40 and "=" not in token and re.search(r"[A-Za-z]", token)
                        and token[0].isupper() and not ROLE_WORDS.search(token)):
                    unlinked.append(token)
        break
    return linked, unlinked


def page_categories(pageids):
    """{pageid: [category titles]} (visible categories only)."""
    out = {}
    for batch in batches(pageids):
        for data in api_all(pageids="|".join(map(str, batch)), prop="categories", cllimit="max", clshow="!hidden"):
            for p in data["query"]["pages"]:
                out.setdefault(p["pageid"], []).extend(c["title"] for c in p.get("categories", []))
    return out


# Plain-text cells that are portfolios, not people ("Foreign Affairs", "Railways and Communications").
PORTFOLIO_WORDS = re.compile(
    r"Affairs|Minist|Prime|Advis|Assistant|Division|Development|Resources|Finance|Defen[cs]e|Interior|Commerce|"
    r"Health|Education|Railways|Communications|Planning|Information|Broadcasting|Law|Justice|Trade|Industr|"
    r"Production|Housing|Works|Culture|Sports|Tourism|Religio|Labour|Power|Water|Petroleum|Science|Technology|"
    r"Environment|Food|Agricultur|Narcotics|Kashmir|Privati|Statistics|Textile|Aviation|Maritime|Ports|Postal|"
    r"Telecom|Rights|Minorit|Overseas|Population|Welfare|Women|Youth|Government|Rural|Revenue|Economic|Portfolio",
    re.I)


def parse_cabinet(wikitext):
    """People in a cabinet page's tables: (linked [(title, shown text)], unlinked [names]).
    Rows naming the President are skipped; links that aren't people are dropped later (people_only)."""
    linked, unlinked = [], []
    for table in re.findall(r"\{\|\s*class=\"(?:wikitable|toccolours).*?\n\|\}", wikitext, re.S):
        for row in re.split(r"\n\|-[^\n]*", table):
            if re.search(r"\[\[President of Pakistan", row):
                continue
            for cell in re.split(r"\n\||\|\|", row):
                if cell.lstrip().startswith("!"):
                    continue  # header cell
                cell = re.sub(r"<ref[^>]*/>|<ref.*?</ref>|^\s*(rowspan|colspan|style)=[^|]*\|", "", cell, flags=re.S).strip()
                links = mwparserfromhell.parse(cell).filter_wikilinks()
                for w in links:
                    title = str(w.title).split("#")[0].strip()
                    if title and ":" not in title:
                        linked.append((title, str(w.text).strip() if w.text else title))
                if (not links and re.fullmatch(r"(?:[A-Z][a-z]+\.?\s?){2,4}", cell)
                        and not PORTFOLIO_WORDS.search(cell)):
                    unlinked.append(cell)  # a plain name: "Sami Saeed"
    return linked, unlinked


def people_only(pageids):
    """The pageids whose articles are about people, judged by their categories (births, politicians...)."""
    return {pid for pid, cats in page_categories(pageids).items()
            if any(re.search(r"births$|deaths$|Living people|Year of birth|politicians|civil servants|people from",
                             c, re.I) for c in cats)}


def cricinfo_articles(cricinfo_ids):
    """{cricinfo id: English Wikipedia title}, via Wikidata (P2697 = ESPNcricinfo player id)."""
    out = {}
    for batch in batches(cricinfo_ids, 200):
        values = " ".join(f'"{i}"' for i in batch)
        query = f"""select ?id ?article where {{ values ?id {{ {values} }} ?p wdt:P2697 ?id .
                    ?article schema:about ?p ; schema:isPartOf <https://en.wikipedia.org/> . }}"""
        for attempt in range(5):
            r = S.get("https://query.wikidata.org/sparql", params={"query": query, "format": "json"}, timeout=120)
            if r.status_code != 429:
                break
            time.sleep(int(r.headers.get("Retry-After", 30)))
        r.raise_for_status()
        for b in r.json()["results"]["bindings"]:
            out[int(b["id"]["value"])] = requests.utils.unquote(b["article"]["value"].rsplit("/", 1)[1]).replace("_", " ")
        time.sleep(DELAY)
    return out


def fetch_pageviews(conn):
    """Fill pageviews for articles that have none yet. Commits per batch, so an interrupted run resumes."""
    pids = [r[0] for r in conn.execute(
        "select wiki_pageid from entities where wiki_pageid is not null and pageviews is null")]
    conn.commit()  # don't hold a transaction open (and lock entities) while waiting on Wikipedia
    print(f"== pageviews for {len(pids)} articles", flush=True)
    for n, batch in enumerate(batches(pids), 1):
        views = {}
        for data in api_all(pageids="|".join(map(str, batch)), prop="pageviews", pvipdays=60):
            for p in data["query"]["pages"]:
                if "pageviews" in p:
                    views[p["pageid"]] = views.get(p["pageid"], 0) + sum(v or 0 for v in p["pageviews"].values())
        with conn.cursor() as cur:
            cur.executemany("update entities set pageviews = %s where wiki_pageid = %s",
                            [(v, pid) for pid, v in views.items()])
        conn.commit()
        print(f"    batch {n}: {len(views)} saved", flush=True)
