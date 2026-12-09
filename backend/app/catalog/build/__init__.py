"""Building a list from its recipe: gather answers (network), then in one transaction replace the list's
memberships, reapply the hand overrides and record what changed. Entities and aliases are only ever added,
so hand-typed aliases and other lists' answers are never lost."""
import re
from dataclasses import dataclass, field

import psycopg

from ...settings import CRICKET_DATABASE_URL, DATABASE_URL
from . import wikipedia as wiki
from .cricket import TEAM_COUNTRY, cricket_rows
from .recipe import Recipe
from .store import link, pool_pages, save_aliases, save_entity, save_pages


class BuildBusy(Exception):
    """This list is already being built."""


@dataclass
class Found:
    """Answers a source found, before anything is written."""
    countries: list[str]
    source: str
    pages: dict = field(default_factory=dict)  # pageid -> wiki.enrich() info
    aliases: dict = field(default_factory=dict)  # pageid -> extra names to keep as aliases
    names: set = field(default_factory=set)  # plain names without an article


def _people(linked, unlinked, countries, source, only_people=False) -> Found:
    """Linked names become their articles (the shown text kept as an alias); the rest stay plain names."""
    ids = wiki.resolve({t for t, _ in linked})
    if only_people:
        people = wiki.people_only(set(ids.values()))
        ids = {t: pid for t, pid in ids.items() if pid in people}
    found = Found(countries, source, names=set(unlinked))
    for title, text in linked:
        if title in ids:
            found.aliases.setdefault(ids[title], []).append(text)
        elif not only_people:
            found.names.add(text)  # red link: still a real name, just no article
    found.pages = wiki.enrich(set(ids.values()))
    return found


def gather(conn, recipe: Recipe) -> list[Found]:
    """Every answer the recipe's sources yield. Reads other lists from the database; writes nothing."""
    found = []
    pages = wiki.crawl(recipe.roots) if recipe.roots else {}
    if recipe.pages:
        pages.update({pid: t for t, pid in wiki.resolve(recipe.pages).items()})
    if recipe.links_to:
        within = pool_pages(conn, recipe.within)
        for data in wiki.api_all(list="backlinks", bltitle=recipe.links_to, blnamespace=0, bllimit="max"):
            pages.update({b["pageid"]: b["title"] for b in data["query"]["backlinks"] if b["pageid"] in within})
    if recipe.subset_of:
        within = pool_pages(conn, recipe.subset_of)
        pages.update({pid: within[pid] for pid, cats in wiki.page_categories(within).items()
                      if all(any(re.search(p, c) for c in cats) for p in recipe.in_categories)})
    info = wiki.enrich(pages)
    if recipe.keep:
        info = {pid: d for pid, d in info.items()
                if re.search(recipe.keep, f"{d['title']} {d['description'] or ''}", re.I)}
    found.append(Found(recipe.countries, "wikipedia", pages=info))

    if recipe.members_from:
        bands = pool_pages(conn, recipe.members_from)
        if recipe.bands_in:
            bands = {pid for pid, cats in wiki.page_categories(bands).items()
                     if any(re.search(recipe.bands_in, c, re.I) for c in cats)}
        linked, unlinked = [], set()
        for text in wiki.wikitexts(bands).values():
            l, u = wiki.parse_members(text)
            linked += l
            unlinked |= set(u)
        found.append(_people(linked, unlinked, recipe.countries, "wikipedia-infobox"))

    if recipe.cabinets:
        linked, unlinked = [], set()
        for text in wiki.wikitexts(wiki.resolve(recipe.cabinets).values()).values():
            l, u = wiki.parse_cabinet(text)
            linked += l
            unlinked |= set(u)
        found.append(_people(linked, unlinked, recipe.countries, "wikipedia-cabinet", only_people=True))

    if recipe.cricket:
        rows = cricket_rows(CRICKET_DATABASE_URL, recipe.cricket)
        titles = wiki.cricinfo_articles([r[0] for r in rows if r[0]])
        ids = wiki.resolve(set(titles.values()))
        for team in {r[2] for r in rows}:
            mine = [r for r in rows if r[2] == team]
            f = Found([TEAM_COUNTRY.get(team, team)], "cricket")
            f.aliases = {ids[titles[r[0]]]: [r[1]] for r in mine if titles.get(r[0]) in ids}
            f.pages = wiki.enrich(f.aliases)
            f.names = {r[1] for r in mine if titles.get(r[0]) not in ids}  # no article: the scorecard name
            found.append(f)
    return found


def _members(cur, category_id) -> dict[int, str]:
    cur.execute("""select e.id, e.name from category_entities ce join entities e on e.id = ce.entity_id
                   where ce.category_id = %s""", (category_id,))
    return dict(cur.fetchall())


def apply_overrides(cur, category_id):
    """Hand fixes win over every build: removed answers leave, added answers join."""
    cur.execute("""delete from category_entities ce using list_overrides o
                   where o.category_id = ce.category_id and o.entity_id = ce.entity_id
                     and o.action = 'remove' and ce.category_id = %s""", (category_id,))
    cur.execute("""insert into category_entities (category_id, entity_id, source)
                   select category_id, entity_id, 'manual' from list_overrides where category_id = %s and action = 'add'
                   on conflict do nothing""", (category_id,))


def build_list(slug: str, run_id: int | None = None, log=print) -> int:
    """Rebuild one list. Returns the build_runs id. Pass run_id when start_build() already recorded the run."""
    # autocommit: nothing stays open during the long crawl; the write is one explicit transaction below
    with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
        category_id, recipe = conn.execute("select id, recipe from categories where slug = %s", (slug,)).fetchone()
        if run_id is None:
            run_id = start_build(conn, category_id)
        try:
            log(f"== {slug}")
            found = gather(conn, Recipe.model_validate(recipe))
            with conn.transaction(), conn.cursor() as cur:
                before = _members(cur, category_id)
                cur.execute("delete from category_entities where category_id = %s", (category_id,))
                for f in found:
                    save_pages(cur, category_id, f.countries, f.pages, f.source, f.aliases)
                    for name in f.names:
                        eid = save_entity(cur, name, f.countries)
                        save_aliases(cur, eid, [name])
                        link(cur, category_id, eid, f.source)
                apply_overrides(cur, category_id)
                after = _members(cur, category_id)
                cur.execute("""update build_runs set status = 'done', finished_at = now(), added = %s, removed = %s,
                               total = %s where id = %s""",
                            (sorted(after[i] for i in after.keys() - before.keys()),
                             sorted(before[i] for i in before.keys() - after.keys()), len(after), run_id))
            log(f"   {len(after)} answers")
            wiki.fetch_pageviews(conn)  # fame for new articles; commits per batch
        except Exception as e:
            conn.execute("update build_runs set status = 'failed', finished_at = now(), error = %s where id = %s",
                         (f"{type(e).__name__}: {e}", run_id))
            raise
    return run_id


def start_build(conn, category_id: int) -> int:
    """Record a running build (needs an autocommit connection); refuses if this list already has one running."""
    try:
        return conn.execute("insert into build_runs (category_id) values (%s) returning id",
                            (category_id,)).fetchone()[0]
    except psycopg.errors.UniqueViolation:
        raise BuildBusy from None
