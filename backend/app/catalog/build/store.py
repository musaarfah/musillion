"""Writing what a build found: entities, their aliases and list memberships. Plain psycopg connection
(tuple rows); everything runs inside the build's one transaction."""
import re

from .wikipedia import strip_qualifier


def pool_pages(conn, slug):
    """{pageid: name} of the articles already saved in a category."""
    return dict(conn.execute("""select e.wiki_pageid, e.name from entities e
                                join category_entities ce on ce.entity_id = e.id
                                join categories c on c.id = ce.category_id
                                where c.slug = %s and e.wiki_pageid is not null""", (slug,)).fetchall())


MERGE_COUNTRIES = "countries = array(select distinct unnest(entities.countries || excluded.countries) order by 1)"


def save_entity(cur, name, countries, pageid=None, description=None):
    if pageid is None:
        cur.execute(f"""insert into entities (name, countries) values (%s, %s)
                        on conflict (lower(name)) where wiki_pageid is null
                        do update set name = excluded.name, {MERGE_COUNTRIES}
                        returning id""", (name, countries))
    else:
        cur.execute(f"""insert into entities (wiki_pageid, name, description, countries) values (%s, %s, %s, %s)
                        on conflict (wiki_pageid) do update
                        set name = excluded.name, description = excluded.description, {MERGE_COUNTRIES}
                        returning id""", (pageid, name, description, countries))
    return cur.fetchone()[0]


def save_aliases(cur, entity_id, names):
    for a in {a for n in names for a in (n, strip_qualifier(n))}:
        if re.search(r"[A-Za-z0-9]", a):  # Urdu-script redirects can't match a typed Roman answer
            # alias_norm is a generated column: Postgres' mus_norm() is the one matching rule
            cur.execute("insert into aliases (entity_id, alias) values (%s, %s) on conflict do nothing",
                        (entity_id, a))


def link(cur, category_id, entity_id, source):
    cur.execute("insert into category_entities values (%s, %s, %s) on conflict do nothing",
                (category_id, entity_id, source))


def save_pages(cur, category_id, countries, info, source="wikipedia", extra_aliases=None):
    for pid, d in info.items():
        if d["disambig"]:
            continue
        eid = save_entity(cur, strip_qualifier(d["title"]), countries, pid, d["description"])
        save_aliases(cur, eid, [d["title"], *d["redirects"], *(extra_aliases or {}).get(pid, [])])
        link(cur, category_id, eid, source)
