"""Writes stats.json with each mod's total downloads across every site it's published on, and each
released mod's changelog (whose newest entry is its version) from where its game's changelog_from says.

Run by the deploy workflow before build.py, which bakes them into the pages, so visitors make no
requests for them at all. Each mod's download sources are its [downloads] table in data/mods/.
Standard library only (Python 3.11+ for tomllib). Set GITHUB_TOKEN to raise GitHub's rate limit.

If any download source for a mod fails, that mod is left out of stats.json and the build uses its
`fallback` instead, rather than showing a partial (lower) total. A failed changelog likewise leaves
the build using the mod's own [[changelog]] and version.
"""

import html
import json
import os
import re
import sys
import tomllib
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "stats.json"
NEXUS_UPLOADER = "LaryIsland"
USER_AGENT = "laryisland.com stats (https://github.com/LaryIsland)"


def fetch(url, body=None):
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if url.startswith("https://api.github.com/") and os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read().decode("utf-8")


def get_json(url, body=None):
    return json.loads(fetch(url, body))


def modrinth_downloads(slugs):
    projects = get_json("https://api.modrinth.com/v2/projects?ids=" + urllib.parse.quote(json.dumps(slugs)))
    return {project["slug"]: project["downloads"] for project in projects}


def nexus_downloads():
    # One query covers every mod, since they're all uploaded by the same account
    query = (
        'query { mods(filter: { uploader: [{ value: "%s", op: EQUALS }] }, count: 50) '
        "{ nodes { modId downloads game { domainName } } } }" % NEXUS_UPLOADER
    )
    result = get_json("https://api.nexusmods.com/v2/graphql", {"query": query})
    return {f"{mod['game']['domainName']}/{mod['modId']}": mod["downloads"] for mod in result["data"]["mods"]["nodes"]}


def curseforge_downloads(project_id):
    # CurseForge's own API needs a private key, so this goes through the public cfwidget.com mirror
    return get_json(f"https://api.cfwidget.com/{project_id}")["downloads"]["total"]


def clean(line):
    """One changelog line from Markdown into the site's style: no list marker, bold or full stop at the end, links kept."""
    line = html.escape(re.sub(r"^\s*[-*]\s+", "", line).strip(), quote=False)
    line = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', line)
    line = re.sub(r"\.\s+\(", " (", line)  # "Fixed a bug. (Thanks …)" has its full stop mid-line
    return re.sub(r"\*\*(.+?)\*\*", r"\1", line).rstrip(".").strip()


def modrinth_changelog(slug):
    # One version can have several files (one per Minecraft version); the first one uploaded has its real notes
    versions = sorted(get_json(f"https://api.modrinth.com/v2/project/{slug}/version"), key=lambda version: version["date_published"])
    entries = {}
    for version in versions:
        number = re.split(r"[+-]", version["version_number"].lstrip("v"))[0]
        if number not in entries:
            lines = (version["changelog"] or "").splitlines()
            entries[number] = [clean(line) for line in lines if line.strip() and not line.lstrip().startswith("#")]
    return [{"version": number, "changes": changes} for number, changes in reversed(entries.items())]


def readme_changelog(source):
    # source is the mod's folder, https://github.com/<owner>/<repo>/tree/<branch>/<folder>
    owner_repo, branch, folder = re.fullmatch(r"https://github\.com/([^/]+/[^/]+)/tree/([^/]+)/(.+)", source).groups()
    readme = fetch(f"https://raw.githubusercontent.com/{owner_repo}/{branch}/{folder}/README.md")
    entries = []
    for line in readme.splitlines():
        heading = re.match(r"#{2,}\s.*\bv(\d[\w.]*)\s*$", line)
        if heading:
            entries.append({"version": heading[1], "changes": []})
        elif entries and re.match(r"\s*[-*]\s", line):
            entries[-1]["changes"].append(clean(line))
    return entries


def release_changes(body, version):
    """The change lines from one release's notes. Notes come in two styles: CurseForge's packager writes "- " bullets
    under a "## [1.3.1](…)" heading, and hand-written notes have plain lines under "## v1.1.3", followed by the
    previous versions' sections too. Only the section headed with this release's own version is used, when there is
    one. Lines made only of links ("[Full changelog](…)") are skipped."""
    lines = body.splitlines()
    own_heading = re.compile(r"#+\s.*(?<![\w.])v?" + re.escape(version) + r"(?![\w.]*\d)")
    start = next((i + 1 for i, line in enumerate(lines) if own_heading.match(line.strip())), None)
    if start is not None:
        end = next((i for i in range(start, len(lines)) if lines[i].lstrip().startswith("#")), len(lines))
        lines = lines[start:end]
    only_links = re.compile(r"(\s*\[[^\]]*\]\([^)]*\))+\s*")
    return [clean(line) for line in lines if line.strip() and not line.lstrip().startswith("#") and not only_links.fullmatch(line)]


def github_changelog(source):
    owner_repo = re.match(r"https://github\.com/([^/]+/[^/]+)", source)[1]
    entries = []
    for release in get_json(f"https://api.github.com/repos/{owner_repo}/releases?per_page=100"):
        if not release["draft"] and not release["prerelease"]:
            version = release["tag_name"].lstrip("v")
            entries.append({"version": version, "changes": release_changes(release["body"] or "", version)})
    # The first release's notes list every commit before it, from "Initial commit" on
    if entries:
        entries[-1]["changes"] = ["Initial release"]
    return entries


def changelog(mod, source_type):
    if source_type == "modrinth":
        return modrinth_changelog(mod["downloads"]["modrinth"])
    if source_type == "readme":
        return readme_changelog(mod["source"])
    if source_type == "github releases":
        return github_changelog(mod["source"])
    raise ValueError(f"unknown changelog_from '{source_type}'")


def safely(label, fetch):
    try:
        return fetch()
    except Exception as error:  # a failed source just means its mods fall back
        print(f"warning: {label} failed: {error}", file=sys.stderr)
        return None


def main():
    sources = {}
    mods = {}
    for file in sorted((ROOT / "data" / "mods").glob("*.toml")):
        mods[file.stem] = tomllib.loads(file.read_text(encoding="utf-8"))
        table = mods[file.stem].get("downloads", {})
        wanted = {key: table[key] for key in ("modrinth", "nexus", "curseforge") if key in table}
        if wanted:
            sources[file.stem] = wanted

    modrinth_slugs = [s["modrinth"] for s in sources.values() if "modrinth" in s]
    modrinth = safely("Modrinth", lambda: modrinth_downloads(modrinth_slugs)) if modrinth_slugs else {}
    nexus = safely("Nexus", nexus_downloads) if any("nexus" in s for s in sources.values()) else {}

    downloads = {}
    for mod, mod_sources in sources.items():
        counts = []
        if "modrinth" in mod_sources:
            counts.append((modrinth or {}).get(mod_sources["modrinth"]))
        if "nexus" in mod_sources:
            counts.append((nexus or {}).get(mod_sources["nexus"]))
        if "curseforge" in mod_sources:
            counts.append(safely(f"CurseForge {mod_sources['curseforge']}", lambda: curseforge_downloads(mod_sources["curseforge"])))
        if all(isinstance(count, int) for count in counts):
            downloads[mod] = sum(counts)
        else:
            print(f"warning: leaving out {mod}, a source was missing", file=sys.stderr)

    changelogs = {}
    games = tomllib.loads((ROOT / "data" / "games.toml").read_text(encoding="utf-8"))["game"]
    for game in games:
        for slug in game["mods"]:
            if "changelog_from" in game and not mods[slug].get("in_development"):
                entries = safely(f"{slug} changelog", lambda: changelog(mods[slug], game["changelog_from"]))
                if entries:
                    changelogs[slug] = entries
                else:
                    print(f"warning: leaving out {slug}'s changelog, so its own is used", file=sys.stderr)

    stats = {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "downloads": downloads, "changelogs": changelogs}
    OUTPUT.write_text(json.dumps(stats, indent="\t") + "\n", encoding="utf-8")
    print(json.dumps(stats, indent="\t"))


if __name__ == "__main__":
    main()
