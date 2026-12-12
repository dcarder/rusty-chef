#!/usr/bin/env python3
"""SEO pass for The Rusty Chef.

Run from the repo root after build.py:  python3 tools/seo.py

Safe to run more than once. It:
  1. Renders each recipe's Rusty illustration (assets/rusty-<slug>.svg) to a
     1200x900 PNG in assets/share/, so Google and social sites get an image
     for recipes that have no photo.
  2. Recipe pages: adds that image to the Recipe structured data and og:image,
     adds keywords, and marks the page og:type "article".
  3. Adds ItemList structured data to recipe list pages (all recipes,
     cuisines, Skip the Restaurant) and WebSite/Organization data to the home page.
  4. Builds "What to make with ..." pages for common ingredients under
     /ingredients/, plus a hub page, and links them from the recipes page
     and the footer.
  5. Rewrites sitemap.xml so it lists every page.
"""
import datetime
import glob
import html
import json
import os
import re
import shutil
import subprocess

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs")
SITE = "https://therustychef.com"
TODAY = datetime.date.today().isoformat()
LD_RE = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)


def p(*parts):
    return os.path.join(ROOT, *parts)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def load_recipes():
    s = read(p("assets", "recipes-data.js"))
    start = s.index("window.RC_RECIPES")
    start = s.index("[", start)
    data, _ = json.JSONDecoder().raw_decode(s[start:])
    return data


def ld(obj):
    return '<script type="application/ld+json">%s</script>' % json.dumps(obj, ensure_ascii=False)


def set_meta(s, prop, value, attr="property"):
    tag = '<meta %s="%s" content="%s">' % (attr, prop, html.escape(value, quote=True))
    pat = re.compile(r'<meta %s="%s" content="[^"]*">' % (attr, re.escape(prop)))
    if pat.search(s):
        return pat.sub(lambda m: tag, s, count=1)
    return s.replace("</head>", "  %s\n</head>" % tag, 1)


def replace_ld(s, marker, obj):
    """Put one JSON-LD block of the given @type in the head, replacing an older one."""
    blocks = [b for b in LD_RE.finditer(s) if '"@type": "%s"' % marker in b.group(1)
              or '"@type":"%s"' % marker in b.group(1)]
    new = ld(obj)
    if blocks:
        b = blocks[0]
        return s[:b.start()] + new + s[b.end():]
    return s.replace("</head>", "  %s\n</head>" % new, 1)


# ---------------------------------------------------------------- images
def share_images(recipes):
    out = {}
    tool = shutil.which("rsvg-convert")
    for r in recipes:
        svg = p("assets", "rusty-%s.svg" % r["s"])
        png = p("assets", "share", "%s.png" % r["s"])
        if not os.path.exists(svg):
            continue
        if tool and (not os.path.exists(png) or os.path.getmtime(png) < os.path.getmtime(svg)):
            os.makedirs(os.path.dirname(png), exist_ok=True)
            subprocess.run([tool, "-w", "1200", "-h", "900", "-o", png, svg], check=True)
        if os.path.exists(png):
            out[r["s"]] = "%s/assets/share/%s.png" % (SITE, r["s"])
    return out


# ---------------------------------------------------------------- recipe pages
CUISINE_WORDS = {
    "american": "American", "bar-food": "bar food", "chinese": "Chinese",
    "japanese-asian": "Asian", "mexican": "Mexican", "italian": "Italian",
    "mediterranean": "Mediterranean", "indian": "Indian", "irish": "Irish",
    "swedish": "Swedish", "european": "European",
}


def keywords(r, recipe_ld):
    words = ["pantry recipe", "easy %s" % r["c"].lower()]
    if r.get("m") and r["m"] <= 30:
        words.append("%d-minute %s" % (r["m"], r["c"].lower()))
    cu = CUISINE_WORDS.get(r.get("u"))
    if cu:
        words.append("%s recipe" % cu)
    if r.get("v"):
        words.append("vegetarian")
    if r.get("sk") or "restaurant" in recipe_ld.get("name", "").lower() \
            or "takeout" in recipe_ld.get("name", "").lower():
        words.append("copycat recipe")
    mains = [i["k"].replace("-", " ") for i in r["i"] if not i["o"] and i["k"] in INGREDIENTS]
    words += ["%s recipe" % m for m in mains[:3]]
    seen, out = set(), []
    for w in words:
        if w not in seen:
            seen.add(w)
            out.append(w)
    return ", ".join(out)


def fix_recipe_pages(recipes, images):
    by_slug = {r["s"]: r for r in recipes}
    no_image = []
    for path in sorted(glob.glob(p("recipes", "*.html"))):
        slug = os.path.basename(path)[:-5]
        if slug not in by_slug:
            continue
        r = by_slug[slug]
        s = read(path)
        recipe_ld = None
        for b in LD_RE.finditer(s):
            obj = json.loads(b.group(1))
            if obj.get("@type") == "Recipe":
                recipe_ld = obj
                break
        if recipe_ld is None:
            continue
        if not recipe_ld.get("image") and slug in images:
            recipe_ld["image"] = images[slug]
        if images.get(slug) and recipe_ld.get("image") == images[slug]:
            s = set_meta(s, "og:image", images[slug])
            s = set_meta(s, "twitter:image", images[slug], attr="name")
        if not recipe_ld.get("image"):
            no_image.append(slug)
        recipe_ld["keywords"] = keywords(r, recipe_ld)
        # Keep a stable key order: image right after name.
        ordered = {}
        for k in ("@context", "@type", "name", "image"):
            if k in recipe_ld:
                ordered[k] = recipe_ld[k]
        ordered.update(recipe_ld)
        s = replace_ld(s, "Recipe", ordered)
        s = set_meta(s, "og:type", "article")
        write(path, s)
    return no_image


# ---------------------------------------------------------------- list pages
def item_list(slugs, name):
    return {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": name,
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "url": "%s/recipes/%s.html" % (SITE, s)}
            for i, s in enumerate(slugs)
        ],
    }


def card_slugs(s):
    return re.findall(r'<li class="card"><a href="/recipes/([^"/]+)\.html"', s)


def fix_list_pages():
    pages = [p("recipes", "index.html"), p("skip-the-restaurant.html")] + sorted(glob.glob(p("cuisines", "*.html")))
    for path in pages:
        s = read(path)
        slugs = list(dict.fromkeys(card_slugs(s)))
        if not slugs:
            continue
        title = re.search(r"<title>(.*?)</title>", s).group(1).split(" | ")[0]
        s = replace_ld(s, "ItemList", item_list(slugs, html.unescape(title)))
        write(path, s)


def fix_home():
    path = p("index.html")
    s = read(path)
    s = replace_ld(s, "WebSite", {
        "@context": "https://schema.org", "@type": "WebSite",
        "name": "The Rusty Chef", "url": SITE + "/",
        "description": "Pantry recipes you can make tonight from what's already in your kitchen.",
    })
    s = replace_ld(s, "Organization", {
        "@context": "https://schema.org", "@type": "Organization",
        "name": "The Rusty Chef", "url": SITE + "/",
        "logo": SITE + "/icons/icon-512.png",
        "founder": {"@type": "Person", "name": "Daniel Carder"},
    })
    write(path, s)


# ---------------------------------------------------------------- ingredient pages
# key: (display name, page intro). Only main ingredients people search for.
INGREDIENTS = {
    "eggs": ("Eggs", "A carton of eggs is half a dinner already. Scrambled, poached in sauce, folded into fried rice or baked into muffin cups, these recipes all start with eggs you probably have right now."),
    "potatoes": ("Potatoes", "Cheap, filling and almost always in the bag by the door. Smash them, mash them, simmer them into soup or crisp them into pancakes."),
    "chicken": ("Chicken", "Weeknight chicken without a special trip: honey garlic, teriyaki, orange chicken and more, mostly with sauces made from pantry bottles."),
    "ground-beef": ("Ground Beef", "One pound of ground beef, a few cans and some spices. Tacos, skillets and noodle dinners that come together fast."),
    "pasta": ("Pasta", "A box of pasta and whatever else is in the cupboard. Garlic and oil, canned tomatoes, tuna, cheese: dinner in about 20 minutes."),
    "rice": ("Rice", "Leftover rice or a fresh pot, turned into fried rice, bowls, congee and one-pan dinners."),
    "canned-tomatoes": ("Canned Tomatoes", "The most useful can in the pantry. Soups, sauces, chili, shakshuka and curries that all start with a can of tomatoes."),
    "black-beans": ("Black Beans", "Canned black beans become tacos, soup, burgers, bowls and hash. Cheap protein, no soaking."),
    "chickpeas": ("Chickpeas", "Canned chickpeas make curry, salads and sandwich fillings with barely any cooking."),
    "white-beans": ("White Beans", "Creamy canned white beans for soups, salads and quick pantry dinners."),
    "tortillas": ("Tortillas", "A pack of tortillas is a fast lunch or dinner: quesadillas, burritos, tacos and pinwheels."),
    "bread": ("Bread", "Use up the loaf: grilled cheese, melts, French toast, pizza toast and more."),
    "ham": ("Ham", "Leftover or deli ham folded into breakfasts, soups, pinwheels and sandwiches."),
    "sausage": ("Sausage", "Sausage brings big flavor with little work. Soups, skillets and comfort food."),
    "frozen-veg": ("Frozen Vegetables", "A bag of frozen mixed vegetables turns into fried rice, soups and stir-fries with no chopping."),
    "cheese": ("Cheese", "Melty, gooey, crispy: recipes where cheese does the heavy lifting."),
    "oats": ("Oats", "Rolled oats for overnight oats, baked oatmeal and easy breakfasts."),
    "ramen": ("Ramen Noodles", "Instant ramen packs upgraded into real meals: creamy garlic ramen, stir-fries and noodle soups."),
    "canned-tuna": ("Canned Tuna", "A can of tuna makes melts, pasta and bean salads in minutes."),
    "cream-cheese": ("Cream Cheese", "Cream cheese for cheesecake, dips and creamy sauces."),
    "lentils": ("Lentils", "Dried lentils cook fast and make hearty, cheap dal and sloppy joes."),
}
MIN_RECIPES = 3


def ingredient_slug(key):
    return key


def build_ingredient_pages(recipes):
    template = read(p("cuisines", "irish.html"))
    all_cards = read(p("recipes", "index.html"))
    cards = {}
    for m in re.finditer(r'<li class="card"><a href="/recipes/([^"/]+)\.html">.*?</li>', all_cards, re.S):
        cards.setdefault(m.group(1), m.group(0))

    groups = {}
    for key in INGREDIENTS:
        slugs = [r["s"] for r in recipes if any(i["k"] == key and not i["o"] for i in r["i"])]
        if len(slugs) >= MIN_RECIPES:
            groups[key] = slugs

    head_end = template.index("</head>")
    main_start = template.index('<main class="wide">')
    main_end = template.index("</main>") + len("</main>")

    def page(title, desc, url, crumbs, h1, lede, chips, body, ld_blocks):
        head = template[:head_end]
        head = re.sub(r"<title>.*?</title>", "<title>%s</title>" % html.escape(title), head)
        head = set_meta(head + "</head>", "description", desc, attr="name")[:-len("</head>")]
        head = re.sub(r'<link rel="canonical" href="[^"]*">', '<link rel="canonical" href="%s">' % url, head)
        for prop, val in (("og:title", title), ("og:description", desc), ("og:url", url)):
            head = set_meta(head + "</head>", prop, val)[:-len("</head>")]
        head = LD_RE.sub("", head)
        head = head.rstrip() + "\n" + "".join("  %s\n" % ld(b) for b in ld_blocks)
        main = ('<main class="wide">\n    <nav class="crumbs" aria-label="Breadcrumb">%s</nav>\n'
                '    <h1>%s</h1>\n    <p class="lede">%s</p>\n    %s\n    %s\n'
                '    <p>Missing something? Tick off what you have in the <a href="/pantry.html">Pantry Tool</a> '
                'and it shows what you can make right now, or browse <a href="/recipes/">all recipes</a>.</p>\n  </main>'
                % (crumbs, h1, lede, chips, body))
        return head + template[head_end:main_start] + main + template[main_end:]

    def chip_nav(current=None):
        links = []
        for key in groups:
            name = INGREDIENTS[key][0]
            if key == current:
                links.append('<a class="chip active" aria-current="page" href="/ingredients/%s.html">%s</a>' % (key, name))
            else:
                links.append('<a class="chip" href="/ingredients/%s.html">%s</a>' % (key, name))
        return '<nav class="filter-chips ingredient-chips" aria-label="Browse by ingredient">%s</nav>' % "".join(links)

    urls = []
    for key, slugs in groups.items():
        name, intro = INGREDIENTS[key]
        lower = name.lower()
        n = len(slugs)
        url = "%s/ingredients/%s.html" % (SITE, key)
        title = "What to Make With %s: %d Easy Recipes | The Rusty Chef" % (name, n)
        desc = "%d easy recipes with %s, made from pantry staples. %s" % (n, lower, intro.split(". ")[0].rstrip(".") + ".")
        crumbs = '<a href="/">Home</a> &rsaquo; <a href="/ingredients/">Ingredients</a> &rsaquo; %s' % html.escape(name)
        body = '<ul class="cards">%s</ul>' % "".join(cards[s] for s in slugs if s in cards)
        blocks = [
            item_list(slugs, "Recipes with %s" % lower),
            {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Home", "item": SITE + "/"},
                {"@type": "ListItem", "position": 2, "name": "Ingredients", "item": SITE + "/ingredients/"},
                {"@type": "ListItem", "position": 3, "name": name, "item": url}]},
        ]
        out = page(title, desc, url, crumbs, "What to make with %s" % lower,
                   '%s <span class="count">(%d recipes)</span>' % (html.escape(intro), n),
                   chip_nav(key), body, blocks)
        write(p("ingredients", "%s.html" % key), out)
        urls.append(url)

    # Hub page
    hub_url = SITE + "/ingredients/"
    items = "".join(
        '<li><a href="/ingredients/%s.html"><strong>%s</strong></a> &middot; %d recipes</li>'
        % (k, INGREDIENTS[k][0], len(v)) for k, v in groups.items())
    hub = page("Recipes by Ingredient: What Can I Make With...? | The Rusty Chef",
               "Pick an ingredient you already have (eggs, potatoes, chicken, pasta, canned beans and more) and see every easy pantry recipe that uses it.",
               hub_url, '<a href="/">Home</a> &rsaquo; Ingredients', "Cook by ingredient",
               "Got eggs? A can of black beans? Leftover rice? Pick what you have and see what you can make with it.",
               "", '<ul class="ingredient-list">%s</ul>' % items,
               [{"@context": "https://schema.org", "@type": "CollectionPage",
                 "name": "Recipes by ingredient", "url": hub_url}])
    write(p("ingredients", "index.html"), hub)
    for old in glob.glob(p("ingredients", "*.html")):
        key = os.path.basename(old)[:-5]
        if key != "index" and key not in groups:
            os.remove(old)
    urls.insert(0, hub_url)
    return urls


def link_ingredients():
    # Chip row on the all-recipes page, under the cuisine chips.
    path = p("recipes", "index.html")
    s = read(path)
    marker = '<p class="cuisine-label"><strong>Browse by ingredient:</strong>'
    if marker not in s:
        s = s.replace('<p class="cuisine-label"><strong>Browse by cuisine:</strong>',
                      marker + ' <a href="/ingredients/">see what you can make with eggs, potatoes, pasta, beans and more</a></p>\n    '
                      '<p class="cuisine-label"><strong>Browse by cuisine:</strong>', 1)
        write(path, s)
    # Footer link on every page.
    for path in glob.glob(p("**", "*.html"), recursive=True):
        s = read(path)
        if '<footer class="site-footer">' in s and 'href="/ingredients/"' not in s.split('<footer class="site-footer">')[1]:
            s = s.replace('<li><a href="/recipes/">All Recipes</a></li>',
                          '<li><a href="/recipes/">All Recipes</a></li>\n      <li><a href="/ingredients/">Recipes by Ingredient</a></li>', 1)
            write(path, s)


# ---------------------------------------------------------------- sitemap
def rebuild_sitemap(extra_urls):
    old = read(p("sitemap.xml"))
    lastmod = dict(re.findall(r"<loc>(.*?)</loc><lastmod>(.*?)</lastmod>", old))
    skip = {"404.html", "offline.html", "saved.html"}
    urls = []
    for path in sorted(glob.glob(p("**", "*.html"), recursive=True)):
        rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
        if rel in skip:
            continue
        s = read(path)
        if re.search(r'<meta name="robots" content="[^"]*noindex', s):
            continue
        m = re.search(r'<link rel="canonical" href="([^"]+)"', s)
        url = m.group(1) if m else SITE + "/" + (rel[:-len("index.html")] if rel.endswith("index.html") else rel)
        urls.append(url)
    for u in extra_urls:
        if u not in urls:
            urls.append(u)
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u in urls:
        lines.append("  <url><loc>%s</loc><lastmod>%s</lastmod></url>" % (u, lastmod.get(u, TODAY)))
    lines.append("</urlset>\n")
    write(p("sitemap.xml"), "\n".join(lines))
    return len(urls)


# ---------------------------------------------------------------- hide photo-less recipes
def has_picture(r):
    return bool(r.get("ph")) or os.path.exists(p("assets", "rusty-%s.svg" % r["s"]))


def hide_unpictured(recipes):
    """Hide recipes with no photo and no Rusty illustration.

    Their pages stay (old links keep working) but get noindex; they are taken
    out of the recipe data (Pantry Tool, My Kitchen, search), every card list,
    every in-text link and the sitemap. Add a photo id or an
    assets/rusty-<slug>.svg and the recipe comes back on the next run.
    """
    hidden = [r["s"] for r in recipes if not has_picture(r)]
    shown = [r for r in recipes if has_picture(r)]
    old_total, new_total = len(recipes), len(shown)
    if not hidden:
        return shown, hidden

    # Recipe data used by the Pantry Tool and other scripts.
    path = p("assets", "recipes-data.js")
    s = read(path)
    start = s.index("[", s.index("window.RC_RECIPES"))
    _, end = json.JSONDecoder().raw_decode(s[start:])
    s = s[:start] + json.dumps(shown, ensure_ascii="\\u" in s[start:start + end]) + s[start + end:]
    write(path, s)

    alt = "|".join(re.escape(h) for h in hidden)
    card_re = re.compile(r'<li class="card"><a href="/recipes/(?:%s)\.html">.*?</li>' % alt, re.S)
    link_re = re.compile(r'<a href="/recipes/(?:%s)\.html"[^>]*>(.*?)</a>' % alt, re.S)
    count_re = re.compile(r"\b%d(?=\s+(?:tested\s+|easy\s+)?(?:pantry\s+)?recipes)|(?<=Recipes</a>: )%d\b"
                          % (old_total, old_total))
    empty_re = re.compile(r'\s*<aside>\s*<h2>[^<]*</h2>\s*<ul class="cards"></ul>\s*</aside>')

    for path in glob.glob(p("**", "*.html"), recursive=True):
        s = orig = read(path)
        own = os.path.basename(path)[:-5] in hidden and os.sep + "recipes" + os.sep in path
        s = card_re.sub("", s)
        s = empty_re.sub("", s)
        if not own:
            s = link_re.sub(r"\1", s)
        if old_total != new_total:
            s = count_re.sub(str(new_total), s)
        if own and 'name="robots"' not in s:
            s = s.replace("</head>", '  <meta name="robots" content="noindex, follow">\n</head>', 1)
        if s != orig:
            write(path, s)

    # Copycat count on the home page ("14 restaurant favorites").
    n_skip = len(set(card_slugs(read(p("skip-the-restaurant.html")))))
    s = read(p("index.html"))
    write(p("index.html"), re.sub(r"\b\d+(?= restaurant favorites)", str(n_skip), s))

    # Per-page counts on cuisine pages ("(5 recipes)", "5 easy Irish recipes").
    for path in sorted(glob.glob(p("cuisines", "*.html"))):
        s = read(path)
        n = len(set(card_slugs(s)))
        s = re.sub(r'<span class="count">\(\d+ recipes?\)</span>',
                   '<span class="count">(%d recipe%s)</span>' % (n, "" if n == 1 else "s"), s)
        s = re.sub(r'(<meta (?:name="description"|property="og:description") content=")\d+(?= easy)',
                   lambda m: m.group(1) + str(n), s)
        write(path, s)
    return shown, hidden


# ---------------------------------------------------------------- Daniel's notes
def add_notes():
    """Add a 'From Daniel's kitchen' note from tools/notes.json to recipes that lack one."""
    notes_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "notes.json")
    if not os.path.exists(notes_path):
        return 0
    with open(notes_path, encoding="utf-8") as f:
        notes = json.load(f)
    added = 0
    for slug, text in notes.items():
        path = p("recipes", "%s.html" % slug)
        if not os.path.exists(path):
            continue
        s = read(path)
        if "daniel-note" in s:
            continue
        aside = ('<aside class="daniel-note">\n'
                 '        <p class="daniel-note-title">From Daniel\'s kitchen &#9829;</p>\n'
                 '        <p>%s<span class="sig">&ndash; Daniel</span></p>\n'
                 '      </aside>\n      ' % html.escape(text, quote=False))
        art = s.find("<article>")
        h2 = s.find("<h2>", art)
        if art < 0 or h2 < 0:
            continue
        s = s[:h2] + aside + s[h2:]
        write(path, s)
        added += 1
    return added


def main():
    print("notes added: %d" % add_notes())
    recipes, hidden = hide_unpictured(load_recipes())
    images = share_images(recipes)
    no_image = fix_recipe_pages(recipes, images)
    fix_list_pages()
    fix_home()
    ing_urls = build_ingredient_pages(recipes)
    link_ingredients()
    # Ingredient pages carry list data already; recipes index gets a fresh ItemList.
    fix_list_pages()
    n = rebuild_sitemap(ing_urls)
    print("hidden (no picture): %d" % len(hidden))
    print("share images: %d" % len(images))
    print("ingredient pages: %d" % (len(ing_urls) - 1))
    print("sitemap urls: %d" % n)
    print("recipes still without a photo (%d): %s" % (len(no_image), ", ".join(no_image)))


if __name__ == "__main__":
    main()
