#!/usr/bin/env python3
"""Regenerate source.json (AltStore / 全能签 format) from GitHub Releases.

For each app in apps.json: find the newest non-prerelease release carrying a
matching .ipa asset. If the download URL is unchanged since the last run, the
existing entry is kept as-is; otherwise the IPA is downloaded once to read the
real bundle id / version / build / minimum iOS version from its Info.plist
and to extract its icon. Nothing is re-hosted: downloadURL points at the
upstream release asset.
"""
import hashlib
import json
import os
import plistlib
import re
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "apps.json").read_text())
RAW = f"https://raw.githubusercontent.com/{CONFIG['repo']}/{CONFIG['branch']}"
TOKEN = os.environ.get("GITHUB_TOKEN", "")


def fetch(url, binary=False, accept=None):
    headers = {"User-Agent": "ipa-source-updater"}
    if accept:
        headers["Accept"] = accept
    req = urllib.request.Request(url, headers=headers)
    if TOKEN and "api.github.com" in url:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = resp.read()
    return data if binary else json.loads(data)


def latest_ipa_asset(repo, pattern):
    releases = fetch(f"https://api.github.com/repos/{repo}/releases?per_page=15")
    rx = re.compile(pattern, re.IGNORECASE)
    for rel in releases:
        if rel.get("draft") or rel.get("prerelease"):
            continue
        for asset in rel["assets"]:
            if rx.search(asset["name"]):
                return rel, asset
    return None, None


def inspect_ipa(url, slug):
    """Download the IPA, return (plist dict, icon path or None)."""
    data = fetch(url, binary=True)
    sha256 = hashlib.sha256(data).hexdigest()
    with tempfile.NamedTemporaryFile(suffix=".ipa", delete=False) as tmp:
        tmp.write(data)
        tmp_path = tmp.name
    try:
        with zipfile.ZipFile(tmp_path) as zf:
            names = zf.namelist()
            plist_name = next(
                n for n in names
                if re.fullmatch(r"Payload/[^/]+\.app/Info\.plist", n)
            )
            plist = plistlib.loads(zf.read(plist_name))
            app_dir = plist_name.rsplit("/", 1)[0]
            icons = [
                n for n in names
                if n.startswith(app_dir + "/") and "/" not in n[len(app_dir) + 1:]
                and re.search(r"(AppIcon|Icon).*\.png$", n, re.IGNORECASE)
            ]
            icon_path = None
            if icons:
                best = max(icons, key=lambda n: zf.getinfo(n).file_size)
                data = zf.read(best)
                # iOS-crushed PNGs (CgBI chunk) don't render outside iOS.
                if b"CgBI" not in data[:64]:
                    icon_path = ROOT / "icons" / f"{slug}.png"
                    icon_path.write_bytes(data)
            return plist, icon_path, sha256
    finally:
        os.unlink(tmp_path)


AUTO_ASSET = r"(?<!TestFlight)\.ipa$"


def discover_new_stars():
    """Append apps.json entries for repos starred after the cutoff that
    publish an .ipa in a stable release. Existing stars are covered by the
    hand-written config; this only picks up future ones."""
    auto = CONFIG.get("autoDiscover")
    if not auto:
        return
    known = {a["repo"].lower() for a in CONFIG["apps"]}
    excluded = {r.lower() for r in auto.get("excludeRepos", [])}
    page = 1
    while True:
        items = fetch(
            f"https://api.github.com/users/{auto['user']}/starred"
            f"?per_page=100&page={page}&sort=created&direction=desc",
            accept="application/vnd.github.star+json",
        )
        if not items:
            break
        stop = False
        for item in items:
            if item["starred_at"] <= auto["starredAfter"]:
                stop = True
                break
            repo = item["repo"]["full_name"]
            if repo.lower() in known or repo.lower() in excluded:
                continue
            try:
                _, asset = latest_ipa_asset(repo, AUTO_ASSET)
            except Exception as exc:
                print(f"skip {repo}: {exc}")
                continue
            if asset is None:
                continue
            name = item["repo"]["name"]
            if any(a["name"].lower() == name.lower() for a in CONFIG["apps"]):
                name = f"{item['repo']['owner']['login']}-{name}"
            CONFIG["apps"].append({
                "name": name,
                "repo": repo,
                "assetPattern": AUTO_ASSET,
                "developerName": item["repo"]["owner"]["login"],
                "description": item["repo"].get("description") or name,
                "tintColor": "#2E7CF6",
                "autoDiscovered": item["starred_at"],
            })
            known.add(repo.lower())
            print(f"discovered new star with IPA: {repo}")
        if stop or len(items) < 100:
            break
        page += 1
    (ROOT / "apps.json").write_text(
        json.dumps(CONFIG, ensure_ascii=False, indent=2) + "\n")


def discover_own_repos():
    """Append apps.json entries for the owner's own repos that publish an
    .ipa in a stable release (e.g. self-built forks). The source repo
    itself is skipped."""
    auto = CONFIG.get("autoDiscover")
    if not auto or not auto.get("ownRepos"):
        return
    known = {a["repo"].lower() for a in CONFIG["apps"]}
    excluded = {r.lower() for r in auto.get("excludeRepos", [])}
    excluded.add(CONFIG["repo"].lower())
    page = 1
    while True:
        repos = fetch(
            f"https://api.github.com/users/{auto['user']}/repos"
            f"?per_page=100&page={page}&sort=pushed")
        if not repos:
            break
        for repo_info in repos:
            repo = repo_info["full_name"]
            if repo.lower() in known or repo.lower() in excluded:
                continue
            try:
                _, asset = latest_ipa_asset(repo, AUTO_ASSET)
            except Exception as exc:
                print(f"skip {repo}: {exc}")
                continue
            if asset is None:
                continue
            name = repo_info["name"]
            if any(a["name"].lower() == name.lower() for a in CONFIG["apps"]):
                name = f"{auto['user']}-{name}"
            CONFIG["apps"].append({
                "name": name,
                "repo": repo,
                "assetPattern": AUTO_ASSET,
                "developerName": auto["user"],
                "description": repo_info.get("description")
                               or f"{name}（{auto['user']} 仓库发布的 IPA）。",
                "tintColor": "#2E7CF6",
                "autoDiscovered": "own-repo",
            })
            known.add(repo.lower())
            print(f"discovered own repo with IPA: {repo}")
        if len(repos) < 100:
            break
        page += 1
    (ROOT / "apps.json").write_text(
        json.dumps(CONFIG, ensure_ascii=False, indent=2) + "\n")


def main():
    discover_new_stars()
    discover_own_repos()
    source_path = ROOT / "source.json"
    old = {}
    if source_path.exists():
        for app in json.loads(source_path.read_text()).get("apps", []):
            old[app["name"]] = app

    apps, failures = [], []
    for cfg in CONFIG["apps"]:
        name, slug = cfg["name"], cfg["name"].lower()
        try:
            rel, asset = latest_ipa_asset(cfg["repo"], cfg["assetPattern"])
            if asset is None:
                raise RuntimeError("no matching .ipa asset in recent releases")
            url = asset["browser_download_url"]
            if (name in old and old[name].get("downloadURL") == url
                    and isinstance(old[name].get("size"), str)
                    and "sha256" in old[name]):
                # Descriptions always come from the project intro in
                # apps.json, never from release notes.
                old[name]["localizedDescription"] = cfg["description"]
                old[name]["subtitle"] = cfg["description"]
                old[name]["versionDescription"] = cfg["description"]
                apps.append(old[name])
                print(f"{name}: unchanged {old[name]['version']}")
                continue
            plist, icon_path, sha256 = inspect_ipa(url, slug)
            version = str(plist.get("CFBundleShortVersionString", "")).strip()
            build = str(plist.get("CFBundleVersion", "")).strip()
            date = rel["published_at"]
            entry = {
                "name": name,
                "bundleIdentifier": plist["CFBundleIdentifier"],
                "developerName": cfg["developerName"],
                "localizedDescription": cfg["description"],
                "iconURL": cfg.get("iconURL") or (
                    f"{RAW}/icons/{slug}.png" if icon_path
                    else f"https://github.com/{cfg['repo'].split('/')[0]}.png"),
                "tintColor": cfg["tintColor"].lstrip("#"),
                "type": "1",
                "lock": "0",
                "isLanZouCloud": "0",
                "subtitle": cfg["description"],
                "versionDescription": cfg["description"],
                "build": build,
                "minimumOSVersion": str(plist.get("MinimumOSVersion", "")),
                "sha256": sha256,
                "version": version,
                "versionDate": date,
                "downloadURL": url,
                "size": str(asset["size"]),
            }
            apps.append(entry)
            print(f"{name}: {version} ({build}) {entry['bundleIdentifier']}")
        except Exception as exc:  # keep the old entry rather than dropping the app
            failures.append(f"{name}: {exc}")
            if name in old:
                old[name]["localizedDescription"] = cfg["description"]
                old[name]["subtitle"] = cfg["description"]
                old[name]["versionDescription"] = cfg["description"]
                apps.append(old[name])

    source = {
        "name": CONFIG["sourceName"],
        "identifier": CONFIG["identifier"],
        "sourceURL": f"{RAW}/source.json",
        "apps": apps,
        "news": [],
    }
    source_path.write_text(json.dumps(source, ensure_ascii=False, indent=2) + "\n")
    print(f"source.json: {len(apps)} apps")
    if failures:
        print("FAILURES:\n" + "\n".join(failures), file=sys.stderr)
        return 1 if len(apps) < len(CONFIG["apps"]) else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
