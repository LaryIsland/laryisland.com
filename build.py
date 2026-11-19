"""Builds the site into _site/: copies static/, then fills templates/ with data/.
In a template, ${name} is a placeholder; one alone on a line gets its content indented to match.

    python build.py          build once
    python build.py --serve  build, then preview at http://localhost:8080 (Ctrl+C to stop),
                             with an icon test page at /icons.html

Download counts come from stats.json (written by scripts/fetch_stats.py) when it exists,
otherwise from each mod's `downloads.fallback`. So do changelogs and versions, otherwise from the mod's own. Standard library only (Python 3.11+ for tomllib).
"""

import hashlib
import html
import json
import re
import shutil
import sys
import tomllib
from pathlib import Path
from string import Template

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "_site"
SITE_URL = "https://laryisland.com"
# Every mod's Details box shows these, so its data file must have them. An `in_development = true` mod
# gets version and released (and an "In development" tag) from build.py instead.
REQUIRED_DETAILS = ("version", "license", "released")
IN_DEVELOPMENT = {"version": "In development", "released": "Not yet"}

# The logo, with its Japanese text and its X on top as separate images so banner.js can move them; logo_html()
# places the X (the text, a character to each image so the landing page can light them one by one, is framed the
# same as the logo). All made by art/logo-svg/export_logo.py, and the skies behind them by
# art/banner-sky/make_sky.py. Behind each, copies of its silhouette make its 3D depth (side_layers()). They're all
# fetched before anything else on the page (fetchpriority), as the logo only shows once every one has arrived.
LOGO_IMG = (
    '<span class="bannerLogo" style="${geometry}">\n'
    '${logo_sides}\n'
    '\t<img class="bannerLogoImg" src="${logo}" fetchpriority="high" width="${logo_width}" height="${logo_height}" alt="${alt}" />\n'
    '\t<span class="bannerText">\n'
    '${text_sides}\n'
    '${glyphs}\n'
    '\t</span>\n'
    '\t<span class="bannerCross">\n'
    '${cross_sides}\n'
    '\t\t<img class="bannerCrossImg" src="${cross}" fetchpriority="high" width="${cross_width}" height="${cross_height}" alt="" />\n'
    '\t</span>\n'
    '</span>'
)
# The 3D depth: how many copies of the silhouettes are stacked behind the logo and the X (the text's are fewer, as
# it's only slightly raised), and how many darker shades of each silhouette its file holds (export_logo.py's SHADES)
DEPTH_LAYERS = 48
TEXT_DEPTH_LAYERS = 8
SHADES = 12
BANNER_SKY = (
    '<img class="bannerImg" src="images/banner-sky-3840.webp"\n'
    '\tsrcset="images/banner-sky-960.webp 960w, images/banner-sky-1920.webp 1920w, images/banner-sky-3840.webp 3840w"\n'
    '\tsizes="(max-width: 893px) 215vw, (max-width: 1920px) 1920px, 100vw" width="3840" height="500" alt="" />'
)
LANDING_BG = (
    '<img class="landingBg" src="images/landing-bg-1920.webp"\n'
    '\tsrcset="images/landing-bg-1280.webp 1280w, images/landing-bg-1920.webp 1920w, images/landing-bg-2560.webp 2560w, '
    'images/landing-bg-3840.webp 3840w"\n'
    '\tsizes="max(100vw, 177.7vh)" width="3840" height="2160" alt="" />'  # it covers the screen, so can be wider than it
)

COMPARISON_HEAD = (
    '<script defer src="https://unpkg.com/img-comparison-slider@7.8.2/dist/index.js"></script>\n'
    '<link rel="stylesheet" href="https://unpkg.com/img-comparison-slider@7.8.2/dist/styles.css" />'
)


def load_template(name):
    return (ROOT / "templates" / name).read_text(encoding="utf-8")


def render(text, **values):
    """Fills ${name} placeholders. One alone on a line has every line of its value indented to match.
    Each template line is filled once, so a "$" inside the inserted content is left alone."""
    lines = []
    for line in text.split("\n"):
        match = re.fullmatch(r"(\s*)\$\{(\w+)\}\s*", line)
        if match:
            indent, key = match.groups()
            value = str(values[key]).strip("\n")
            lines.extend(indent + part if part else part for part in value.split("\n"))
        else:
            lines.append(re.sub(r"\$\{(\w+)\}", lambda m: str(values[m.group(1)]), line))
    # Empty optional sections leave runs of blank lines behind
    return re.sub(r"\n[ \t]*(\n[ \t]*)+\n", "\n\n", "\n".join(lines))


def format_downloads(count):
    if count >= 100_000:
        return f"{count // 1000}k+ downloads"
    if count >= 1000:
        return f"{count // 100 / 10:g}k+ downloads"
    return f"{count} download" if count == 1 else f"{count} downloads"


def tags_html(mod, names, downloads):
    items = [f"\t<li>{name}</li>" for name in names]
    if mod["slug"] in downloads:
        items.append(f"\t<li>{format_downloads(downloads[mod['slug']])}</li>")
    return '<ul class="tags">\n' + "\n".join(items) + "\n</ul>"


def buttons_html(mod, page):
    links = [link for link in mod["links"] if page or not link.get("page_only")]
    if "source" in mod:
        links.append({"label": "Source", "url": mod["source"]})
    rows = []
    for index, link in enumerate(links):
        classes = "button buttonSmall" if index == 0 else "button buttonSmall buttonSecondary"
        rows.append(f'\t<a class="{classes}" href="{link["url"]}">{link["label"]}</a>')
    return '<div class="modLinks">\n' + "\n".join(rows) + "\n</div>"


def details_html(mod):
    rows = [["Version", mod["version"]], *mod.get("details", []), ["License", mod["license"]], ["Released", mod["released"]]]
    return "\n".join(f"<dt>{key}</dt>\n<dd>{value}</dd>" for key, value in rows)


def game_mark(game, name):
    """The game's icon as an inline SVG with the given class, for drawing large and faint behind something."""
    return load_template(f"icons/{game['icon']}").strip().replace("<svg ", f'<svg class="{name}" aria-hidden="true" ', 1)


def indent(text, depth):
    return "\n".join("\t" * depth + line if line else line for line in text.strip("\n").split("\n"))


def commands_body(mod):
    rows = "\n".join(f"\t<dt><code>{command}</code></dt>\n\t<dd>{text}</dd>" for command, text in mod["commands"])
    return f'<dl class="infoList">\n{rows}\n</dl>'


def comparisons_body(mod):
    figures = []
    for image, label in mod["comparisons"]["images"]:
        figures.append(
            "\t<figure>\n"
            f"\t\t<figcaption>{label}</figcaption>\n"
            "\t\t<img-comparison-slider>\n"
            f'\t\t\t<img slot="first" src="images/{mod["slug"]}/{image}_vanilla.webp" alt="{label} effect, vanilla" />\n'
            f'\t\t\t<img slot="second" src="images/{mod["slug"]}/{image}_modded.webp" alt="{label} effect, with {mod["name"]}" />\n'
            "\t\t</img-comparison-slider>\n"
            "\t</figure>"
        )
    return f'<p class="sectionNote">{mod["comparisons"]["note"]}</p>\n<div class="exampleGrid">\n' + "\n".join(figures) + "\n</div>"


def changelog_body(mod):
    if "changelog" not in mod:
        return "<p>Not released yet.</p>"
    entries = []
    for entry in mod["changelog"]:
        changes = "\n".join(f"\t<li>{change}</li>" for change in entry["changes"])
        entries.append(f"<h3>v{entry['version']}</h3>\n<ul>\n{changes}\n</ul>")
    return "\n".join(entries)


def youtube_id(video):
    """A YouTube video's ID, from the ID itself or any of its links (watch?v=, youtu.be/, embed/, shorts/)."""
    match = re.search(r"(?:v=|youtu\.be/|embed/|shorts/)([A-Za-z0-9_-]{11})", video)
    return match.group(1) if match else video.strip()


def gallery_body(mod):
    """The Gallery tab's slides (gallery.js scrolls between them): the [gallery]'s YouTube video first, then its
    images, in the order they're listed. Any listed image that isn't in the folder is left out (mod_warnings says
    so). None if there's nothing to show yet."""
    gallery = mod["gallery"]
    slides = []
    if gallery.get("youtube"):
        video = youtube_id(gallery["youtube"])
        # youtube-nocookie: no YouTube cookies until it's played. enablejsapi lets gallery.js pause it
        slides.append(f'\t\t<div class="gallerySlide"><iframe src="https://www.youtube-nocookie.com/embed/{video}?enablejsapi=1" '
                      f'title="{attr(gallery.get("youtube_title", mod["name"] + " video"))}" loading="lazy" allowfullscreen '
                      'allow="accelerometer; encrypted-media; gyroscope; picture-in-picture; web-share"></iframe></div>')
    for image in gallery.get("images", []):
        path = f"{gallery['folder']}/{image['file']}"
        if not (ROOT / "static" / path).is_file():
            continue
        src = versioned(path)
        alt = image["alt"]
        slides.append(f'\t\t<div class="gallerySlide"><img src="{src}" alt="{attr(alt)}" loading="lazy" draggable="false" /></div>')
    if not slides:
        return None
    slides[0] = slides[0].replace('class="gallerySlide"', 'class="gallerySlide current"', 1)
    return ('<div class="gallery">\n\t<div class="galleryTrack" tabindex="0" aria-label="Gallery">\n'
            + "\n".join(slides) + "\n\t</div>\n</div>")


def tabs_html(mod):
    """The tabs under About: a Gallery if the mod has one, the mod's own [[tabs]], then Commands, Examples and
    Changelog, which every page has. Each panel also has its own heading, which shows only without JavaScript, when
    the panels are stacked instead."""
    tabs = [(tab["title"], tab["body"]) for tab in mod.get("tabs", [])]
    if "gallery" in mod and gallery_body(mod):
        tabs.insert(0, ("Gallery", gallery_body(mod)))
    if "commands" in mod:
        tabs.append(("Commands", commands_body(mod)))
    if "comparisons" in mod:
        tabs.append(("Examples", comparisons_body(mod)))
    tabs.append(("Changelog", changelog_body(mod)))
    buttons, panels = [], []
    for title, body in tabs:
        anchor = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
        buttons.append(f'\t\t<button type="button" role="tab" id="tab-{anchor}" aria-controls="{anchor}">{title}</button>')
        panels.append(
            f'\t<div class="tabPanel" id="{anchor}" role="tabpanel" aria-labelledby="tab-{anchor}">\n'
            f'\t\t<h2 class="tabHeading">{title}</h2>\n{indent(body, 2)}\n\t</div>'
        )
    return (
        '<section class="section modTabs">\n'
        f'\t<div class="tabList" role="tablist" aria-label="{attr(mod["name"])}">\n' + "\n".join(buttons) + "\n\t</div>\n"
        + "\n".join(panels) + "\n</section>"
    )


def attr(text):
    """Escapes text for a double-quoted attribute, leaving apostrophes readable."""
    return html.escape(text, quote=False).replace('"', "&quot;")


def versioned(path):
    """Adds a hash of the file to its URL, so browsers fetch it again whenever it changes instead of using a stale copy."""
    digest = hashlib.sha256((ROOT / "static" / path).read_bytes()).hexdigest()[:8]
    return f"{path}?v={digest}"


def svg_frame(path):
    """An SVG's viewBox as (x, y, width, height)."""
    text = (ROOT / "static" / path).read_text(encoding="utf-8")
    return [float(v) for v in re.search(r'viewBox="([^"]+)"', text).group(1).split()]


def png_size(path):
    """A PNG's (width, height) in pixels, from its header."""
    header = (ROOT / "static" / path).read_bytes()[16:24]
    return int.from_bytes(header[:4], "big"), int.from_bytes(header[4:], "big")


def logo_html(alt):
    """The logo, with the X placed over it from the two SVGs' frames, which are both in the logo PSD's pixels:
    the CSS reads the logo's proportions and the X's centre and width as custom properties."""
    lx, ly, lw, lh = svg_frame("images/banner-logo.svg")
    cx, cy, cw, ch = svg_frame("images/banner-cross.svg")
    geometry = (f"--logo-aspect: {lw:g} / {lh:g}; --cross-x: {(cx + cw / 2 - lx) / lw * 100:.3f}%; "
                f"--cross-y: {(cy + ch / 2 - ly) / lh * 100:.3f}%; --cross-width: {cw / lw * 100:.3f}%")
    return Template(LOGO_IMG).substitute(
        alt=alt, geometry=geometry,
        logo=versioned("images/banner-logo.svg"), logo_width=f"{lw:g}", logo_height=f"{lh:g}",
        cross=versioned("images/banner-cross.svg"), cross_width=f"{cw:g}", cross_height=f"{ch:g}",
        glyphs="\n".join(
            f'\t\t<img class="bannerGlyph" src="{versioned(f"images/{path.name}")}" fetchpriority="high" width="{lw:g}" height="{lh:g}" alt="" />'
            for path in sorted((ROOT / "static" / "images").glob("banner-glyph-*.svg"), key=lambda p: int(p.stem.split("-")[-1]))),
        logo_sides=side_layers("logo", DEPTH_LAYERS, 1, lw, lh),
        text_sides=side_layers("text", TEXT_DEPTH_LAYERS, 2, lw, lh),
        cross_sides=side_layers("cross", DEPTH_LAYERS, 2, cw, ch),
    )


def side_layers(name, count, depth, width, height):
    """A part's 3D depth: count copies of its silhouette (images/banner-NAME-side.svg), front to back, which
    layout.css spreads back by --z (0 at the face, 1 at the back), each a little darker: the file holds SHADES
    copies, darkest last, picked with #shadeN. They're in the page itself, rather than added by banner.js, so the
    browser fetches them as soon as it reads the page."""
    src = versioned(f"images/banner-{name}-side.svg")
    tabs = "\t" * depth
    return "\n".join(f'{tabs}<img class="bannerSide" src="{src}#shade{round(i / count * (SHADES - 1))}" style="--z: {i / count:.4f}" '
                     f'fetchpriority="high" width="{width:g}" height="{height:g}" alt="" />' for i in range(count, 0, -1))


# Every banner's logo is 3D (layout.css): how far it tilts towards the pointer, in degrees (banner.js); data-depth
# marks it as 3D, for the CSS that keeps it hidden until it's all loaded
BANNER_3D = ' data-max-tilt="28" data-depth'


def landing_banner():
    """The landing page's banner: the island filling the screen with the 3D logo in front, locked until the X has
    been spun (banner.js), then shrinking into an ordinary banner (landing.css)."""
    return (f'<div class="banner landing"{BANNER_3D} data-unlock>\n'
            + LANDING_BG + '\n<h1 class="landingTitle">\n' + logo_html("LaryIsland") + '\n</h1>\n</div>')


def page(base, *, title, description, og_title, path, styles, main, mods_list, banner_alt="LaryIsland home",
         head_extra="", body_end="", banner=None):
    """banner is the banner's HTML; None for the usual strip with the 3D logo, or False for none, leaving the nav bar
    at the top with its small logo showing."""
    if banner is None:
        # The logo goes to the home page (the landing page, open already if it's been unlocked this visit)
        banner = f'<a class="banner" href="/"{BANNER_3D}>{BANNER_SKY}\n{logo_html(banner_alt)}</a>'
        if mods_list:
            banner = f'<h1 class="bannerHeading">{banner}</h1>'
    # Nothing's drawn until the page is read to its end, where it scrolls to a #section (base.html), so it isn't drawn
    # at the top first. Chrome and Edge only; elsewhere it's drawn as it loads, then jumps
    head_extra += '\n\t<link rel="expect" href="#pageEnd" blocking="render" />'
    return render(
        base,
        title=html.escape(title, quote=False),
        description=attr(description),
        og_title=attr(og_title),
        url=SITE_URL + path,
        head_extra=head_extra,
        body_end=body_end,
        stylesheets="\n".join(f'<link rel="stylesheet" href="{versioned(f"css/{name}.css")}" />' for name in styles),
        nav_js=versioned("javascript/nav.js"),
        banner_script=f'<script src="{versioned("javascript/banner.js")}" defer></script>' if banner else "",
        wordmark=versioned("images/wordmark.png"),
        wordmark_width=png_size("images/wordmark.png")[0],
        wordmark_height=png_size("images/wordmark.png")[1],
        # "Mods" in the nav bar shows as selected on the page that lists them all, not on each mod's own page
        mods_current=' class="navCurrent" aria-current="page"' if mods_list else "",
        header=f'<header id="top">\n\t\t{banner}\n\t</header>' if banner else "",
        # The nav bar's small logo goes to the home page, or back to its top when you're on it
        logo_href="#top" if path == "/" else "/",
        logo_label="Back to top" if path == "/" else "LaryIsland home",
        # With no banner to scroll past, the nav bar's small logo shows from the start (nav.js shows it otherwise)
        nav_class="" if banner else " scrolled",
        main=main,
    )


def any_of(rule):
    """A rule like ["Game", "Games"] is met by any one of its names; a plain string is a list of one."""
    return [rule] if isinstance(rule, str) else rule


def lead_text(about):
    """The text of About's opening paragraph, or None if it doesn't open with one."""
    match = re.match(r"\s*<p>(.*?)</p>", about, re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", match.group(1))).strip() if match else None


def mod_warnings(mod):
    """The looser rules every mod's page should follow. Breaking one only warns."""
    found = []
    summary = mod["summary"]
    if summary.endswith(".") or ". " in summary:
        found.append("summary should be one sentence with no full stop, since it's also the card text and page description")
    # About needn't open with an introduction (the summary is the one-liner), but one mustn't just repeat it
    lead = lead_text(mod["about"])
    if lead is not None and lead.rstrip(".").lower() == summary.lower():
        found.append("about's opening paragraph repeats the summary word for word")
    if not mod.get("in_development") and not any(key in mod for key in ("screenshot", "comparisons", "gallery")):
        found.append("has no screenshot, comparisons or gallery")
    if "gallery" in mod:
        gallery = mod["gallery"]
        for image in gallery.get("images", []):
            if not (ROOT / "static" / gallery["folder"] / image["file"]).is_file():
                found.append(f"lists {image['file']} in its gallery, but it isn't in static/{gallery['folder']}/")
        if not gallery_body(mod):
            found.append("has an empty [gallery], so no Gallery tab: list some images, or a youtube video")
    if any(change.endswith(".") for entry in mod.get("changelog", []) for change in entry["changes"]):
        found.append("has changelog lines ending in a full stop")
    if mod.get("screenshot", {}).get("alt") == mod["name"]:
        found.append("screenshot alt text only repeats the mod's name; say what the image shows")
    if not any("github.com" in url for url in [link["url"] for link in mod["links"]] + [mod.get("source", "")]):
        found.append("has no link to its source code")
    return found


def mod_errors(mod, game):
    """The stricter rules from the mod's game in games.toml. Breaking one stops the build."""
    found = []
    rows = dict(mod.get("details", []))
    for keys in map(any_of, game.get("required_details", [])):
        if not any(key in rows for key in keys):
            found.append(f"is missing {' or '.join(keys)} from details")
    for key, allowed in game.get("detail_values", {}).items():
        if key in rows and rows[key] not in allowed:
            found.append(f"has {key} \"{rows[key]}\" in details, but it must be one of: {', '.join(allowed)}")
    if "tags" in game:
        for tag in dict.fromkeys(mod["tags"] + mod.get("page_tags", [])):
            if tag not in game["tags"]:
                found.append(f"has the tag \"{tag}\", but it must be one of: {', '.join(game['tags'])}")
    if not mod.get("in_development"):
        for keys in map(any_of, game.get("required", [])):
            if not any(key in mod for key in keys):
                found.append(f"is missing {' or '.join(keys)}")
    return [f"{message} ({game['name']} mods)" for message in found]


def check(games, mods):
    """Prints every warning, then stops the build if anything broke a rule."""
    errors, warnings = [], []
    listed = [slug for game in games for slug in game["mods"]]
    for game in games:
        for slug in game["mods"]:
            if slug not in mods:
                errors.append(f"data/games.toml lists '{slug}', but there's no data/mods/{slug}.toml")
            else:
                errors += [f"data/mods/{slug}.toml {message}" for message in mod_errors(mods[slug], game)]
    for slug, mod in mods.items():
        if mod.get("in_development"):
            errors += [f"data/mods/{slug}.toml sets {key}, but in-development mods get it from build.py" for key in IN_DEVELOPMENT if key in mod]
            needed = [key for key in REQUIRED_DETAILS if key not in IN_DEVELOPMENT]
        else:
            # Every page has a Changelog tab, which only in-development mods may leave empty
            needed = (*REQUIRED_DETAILS, "changelog")
        missing = [key for key in needed if key not in mod]
        if missing:
            errors.append(f"data/mods/{slug}.toml is missing {', '.join(missing)}")
        if slug not in listed:
            warnings.append(f"data/mods/{slug}.toml isn't listed in data/games.toml, so it has no card or page")
        warnings += [f"data/mods/{slug}.toml {message}" for message in mod_warnings(mod)]
    for warning in warnings:
        print(f"warning: {warning}")
    if errors:
        sys.exit("\n".join(f"error: {error}" for error in errors))
    return listed


def load_stats():
    stats_file = ROOT / "stats.json"
    return json.loads(stats_file.read_text(encoding="utf-8")) if stats_file.exists() else {}


def load_changelogs(mods, stats):
    """Changelogs fetched into stats.json replace the mods' own, and their newest entry replaces the version."""
    live = stats.get("changelogs", {})
    for slug, entries in live.items():
        if slug in mods:
            mods[slug]["changelog"] = entries
            mods[slug]["version"] = entries[0]["version"]
    print(f"changelogs from stats.json for {', '.join(live) or 'no mods'}; the rest from data/mods/")


def load_downloads(mods, stats):
    live = stats.get("downloads", {})
    downloads = {}
    for slug, mod in mods.items():
        if slug in live:
            downloads[slug] = live[slug]
        elif "fallback" in mod.get("downloads", {}):
            downloads[slug] = mod["downloads"]["fallback"]
    source = "stats.json" if live else "fallbacks (no stats.json)"
    print(f"download counts from {source}")
    return downloads


def build():
    games = tomllib.loads((ROOT / "data" / "games.toml").read_text(encoding="utf-8"))["game"]
    mods = {}
    for file in sorted((ROOT / "data" / "mods").glob("*.toml")):
        mod = tomllib.loads(file.read_text(encoding="utf-8"))
        mod["slug"] = file.stem
        mods[file.stem] = mod
    listed = check(games, mods)
    for mod in mods.values():
        if mod.get("in_development"):
            mod.update(IN_DEVELOPMENT)
            for key in ("tags", "page_tags"):
                if key in mod:
                    mod[key] = [*mod[key], "In development"]
    stats = load_stats()
    load_changelogs(mods, stats)
    downloads = load_downloads(mods, stats)

    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(ROOT / "static", OUT)

    base = load_template("base.html")
    sections = []
    for game in games:
        cards = []
        for slug in game["mods"]:
            mod = mods[slug]
            mod["game"] = game
            cards.append(render(
                load_template("card.html"),
                slug=slug,
                name=mod["name"],
                summary=mod["summary"],
                tags=tags_html(mod, mod["tags"], downloads),
                buttons=buttons_html(mod, page=False),
            ))
        # The game's icon sits faintly behind the section, centred on the first card's top-left corner
        sections.append(render(load_template("section.html"), mark=game_mark(game, "sectionMark"), cards="\n".join(cards), **{k: game[k] for k in ("id", "name", "note")}))

    # The home page: every mod, locked behind the landing page's full-screen banner until the X has been spun
    description = "LaryIsland's mods and addons for Minecraft, Borderlands and World of Warcraft"
    mods_main = render(load_template("index.html"), sections="\n".join(sections))
    (OUT / "index.html").write_text(page(
        base,
        title="LaryIsland",
        description=description,
        og_title="LaryIsland",
        path="/",
        styles=["base", "layout", "index", "landing"],
        main=mods_main,
        banner_alt="LaryIsland",
        mods_list=True,
        banner=landing_banner(),
    ), encoding="utf-8", newline="\n")

    # And the same list with an ordinary banner, at /mods: where the site's own links go (the nav bar's "Mods", the
    # links back from each mod's page), so they never land on the locked landing page
    (OUT / "mods.html").write_text(page(
        base,
        title="Mods - LaryIsland",
        description=description,
        og_title="LaryIsland's mods",
        path="/mods",
        styles=["base", "layout", "index"],
        main=mods_main,
        mods_list=True,
    ), encoding="utf-8", newline="\n")

    for slug in listed:
        mod = mods[slug]
        about = mod["about"].strip("\n")
        if "screenshot" in mod:
            # Below the About text unless `top = true`; `border = false` drops its card border
            shot = mod["screenshot"]
            classes = "screenshot" if shot.get("border", True) else "screenshot borderless"
            img = f'<img class="{classes}" src="{shot["src"]}" width="{shot["width"]}" height="{shot["height"]}" alt="{attr(shot["alt"])}" />'
            about = f"{img}\n{about}" if shot.get("top") else f"{about}\n{img}"
        icon = f'<img class="modIcon" src="{mod["icon"]}" width="256" height="256" alt="" />' if "icon" in mod else ""
        main = render(
            load_template("mod.html"),
            game_id=mod["game"]["id"],
            game_name=mod["game"]["name"],
            # Like the home page, the game's icon sits faintly behind the title
            mark=game_mark(mod["game"], "pageMark"),
            icon=icon,
            name=mod["name"],
            summary=mod["summary"],
            tags=tags_html(mod, mod.get("page_tags", mod["tags"]), downloads),
            buttons=buttons_html(mod, page=True),
            about=about,
            details=details_html(mod),
            tabs=tabs_html(mod),
        )
        head_extra = COMPARISON_HEAD if "comparisons" in mod else ""
        if "gallery" in mod and gallery_body(mod):
            head_extra += f'\n\t<script src="{versioned("javascript/gallery.js")}" defer></script>'
        # Run as the page is read, at its end, rather than deferred: the tabs are set up (hiding all but one panel)
        # before it's first drawn, not a moment after, which would shorten the page under you
        body_end = f'<script src="{versioned("javascript/tabs.js")}"></script>'
        (OUT / f"{slug}.html").write_text(page(
            base,
            title=f"{mod['name']} - LaryIsland",
            description=mod.get("description", f"{mod['name']}, by LaryIsland. {mod['summary']}."),
            og_title=mod["name"],
            path=f"/{slug}.html",
            styles=["base", "layout", "mod"],
            main=main,
            mods_list=False,
            head_extra=head_extra,
            body_end=body_end,
            banner=False,
        ), encoding="utf-8", newline="\n")

    print(f"built {len(listed) + 2} pages into {OUT.relative_to(ROOT)}/")
    return games


def build_icon_test(games):
    """Preview-only page (icons.html) showing each game icon very large, its box outlined, and all of them overlaid."""
    icons = {game["name"]: load_template(f"icons/{game['icon']}").strip() for game in games}
    cells = "\n".join(f"<figure><div class=\"box\">{svg}</div><figcaption>{name}</figcaption></figure>" for name, svg in icons.items())
    colours = ["#de4500", "#3fa7ff", "#5fd35f"]
    overlay = "\n".join(f'<div class="layer" style="color: {colours[i % 3]}">{svg}</div>' for i, svg in enumerate(icons.values()))
    key = ", ".join(f'<span style="color: {colours[i % 3]}">{name}</span>' for i, name in enumerate(icons))
    (OUT / "icons.html").write_text(f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Icon test</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Cabin:wght@400;600;700&amp;display=swap" />
<link rel="stylesheet" href="css/base.css" />
<link rel="stylesheet" href="css/layout.css" />
<style>
	body {{ padding: 2rem; }}
	.grid {{ display: flex; flex-wrap: wrap; gap: 2rem; }}
	figure {{ margin: 0; }}
	figcaption {{ margin-top: 2.5rem; text-align: center; }}
	.box {{ position: relative; width: 480px; height: 480px; outline: 1px dashed var(--color-border-strong); color: var(--color-text-bright); }}
	.box svg {{ width: 100%; height: 100%; display: block; }}
	.layer {{ position: absolute; inset: 0; opacity: 0.5; }}
</style>
</head>
<body>
<p>Preview only: build.py writes this page when serving, never for the live site. The dashed square is each icon's box.</p>
<div class="grid">
{cells}
<figure><div class="box">
{overlay}
</div><figcaption>Overlaid: {key}</figcaption></figure>
</div>
</body>
</html>
""", encoding="utf-8", newline="\n")
    print("icon test page at /icons.html")


def serve(port=8080):
    import functools
    import http.server

    class Handler(http.server.SimpleHTTPRequestHandler):
        # Keeps connections open for more requests, as real servers do, rather than a new one for every file: a page
        # loads a dozen-odd at once, and Windows turns away connections beyond the server's queue, which showed as a
        # broken image now and then
        protocol_version = "HTTP/1.1"

        # Like GitHub Pages, /screenfx serves screenfx.html
        def translate_path(self, path):
            local = super().translate_path(path)
            if not Path(local).exists() and Path(local + ".html").is_file():
                return local + ".html"
            return local

        # Never cache, so a rebuild shows up on a normal refresh
        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

    class Server(http.server.ThreadingHTTPServer):
        request_queue_size = 64  # connections waiting to be picked up (Python's default is 5)

    handler = functools.partial(Handler, directory=str(OUT))
    with Server(("", port), handler) as server:
        print(f"previewing at http://localhost:{port} (Ctrl+C to stop)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    games = build()
    if "--serve" in sys.argv:
        build_icon_test(games)
        serve()
