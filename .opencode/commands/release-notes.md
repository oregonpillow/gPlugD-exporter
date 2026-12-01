---
description: Turn CHANGELOG.md's Unreleased section into the next release's notes, e.g. /release-notes v0.2.0
---

Prepare the release notes for gplugd-exporter $ARGUMENTS in CHANGELOG.md. The release workflow publishes the version's section as the GitHub Release's notes, so they're the first thing users read about the release.

Changes are noted under `## [Unreleased]` at the top of CHANGELOG.md while they're made. That section becomes the release's: check it against the changes, complete it and give it the version.

## The changes

The last release: !`git describe --tags --abbrev=0 --match 'v*.*.*' 2>/dev/null || echo "none, this is the first release"`

Commits since then:

!`git log --format='%h %ad %s' --date=short $(git describe --tags --abbrev=0 --match 'v*.*.*' 2>/dev/null | sed 's/$/..HEAD/')`

Files changed since then, including changes not committed yet:

!`git diff --stat=120 $(git describe --tags --abbrev=0 --match 'v*.*.*' 2>/dev/null || git hash-object -t tree /dev/null)`

New files and changes not committed yet:

!`git status --short --untracked-files=all`

The commit messages are short, so read the changes themselves: `git diff <last release> -- <path>` for the exporter (`src/gplugd_exporter/`, with the metrics in `metrics.py` and `collector.py` and the CLI options in `cli.py`), `pyproject.toml`, `Dockerfile`, `docker-compose.yml`, `README.md` and `METRICS.md`, and the new files. For the first release, read the files themselves. Leave out tests, CI and refactoring unless users notice them.

Look for changes that could break someone's dashboards, alerts, scripts or setup: metrics or labels that were removed or renamed, label values or units that changed (e.g. kW instead of W), metrics that changed type, CLI options or environment variables that were removed or renamed, changed defaults (port, device IP, interval), changes to the Docker image (user, port, entrypoint), the minimum Python version and dependencies. To compare the metric names, list them at the last release and now:

- `git grep -ho '"gplugd_[a-z0-9_]*"' <last release> -- src/ | sort -u`
- `git grep -ho '"gplugd_[a-z0-9_]*"' -- src/ | sort -u`

Info metrics get `_info` added to their name when exposed, e.g. `"gplugd_device"` is `gplugd_device_info`.

## The version

The version is $ARGUMENTS. If it's empty, propose one following "Choosing the version" in README.md and ask before writing anything. If there are breaking changes but only the patch or minor number goes up, say so.

## The section

Start from the `## [Unreleased]` section. If it's empty or missing, because changes weren't noted as they were made, write the section from the changes alone: the steps below are the same.

- Check every line against the changes: correct what's wrong, remove what was undone or isn't in the release, and add what's missing. Merge lines that describe the same area.
- The section goes below the introduction, above the previous release. Head it `## [X.Y.Z] - YYYY-MM-DD`, with today's date, and put a new, empty `## [Unreleased]` above it.
- At the end of the file, make the `[Unreleased]` link compare from the new version, and add the version's link below it: `[Unreleased]: https://github.com/oregonpillow/gPlugD-exporter/compare/vX.Y.Z...HEAD` and `[X.Y.Z]: https://github.com/oregonpillow/gPlugD-exporter/compare/v<last release>...vX.Y.Z`. For the first release, the version's link is `[X.Y.Z]: https://github.com/oregonpillow/gPlugD-exporter/releases/tag/vX.Y.Z`.

The version's section looks like the previous releases':

```md
## [X.Y.Z] - YYYY-MM-DD

One to three sentences: what the release is about, for someone deciding whether to upgrade.

### Upgrade notes

- What breaks, and what to do instead.

### Added

### Changed

### Fixed

### Removed

### Security
```

- Leave out empty headings, and "Upgrade notes" when nothing breaks.
- Write for the exporter's and Docker image's users: what they can monitor or configure now, not how it's implemented. Group related changes, e.g. "Wi-Fi: signal strength, reconnects and downtime", instead of listing every metric. Name metrics, labels, CLI options and environment variables in backticks, e.g. `gplugd_meter_power_import_watts` or `--interval`. For a renamed metric or label, give the old and the new name, so users can update their queries.
- Every line must be backed by the changes. Don't guess what a change is for: read the code, its HELP texts and tests, or ask.
- Short, plain sentences. Bold a leading label only where a list mixes areas, e.g. **Meter metrics**: or **Docker image**:.

## Then

1. Run `uv run scripts/release_notes.py $ARGUMENTS` to show the notes as the release will have them, and `npx --yes prettier --write CHANGELOG.md`.
2. Show the draft, and list what you changed in the Unreleased section and anything you weren't sure about.
3. Don't commit, tag or push: the user reviews the notes first.
