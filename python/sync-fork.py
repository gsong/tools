#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["gitpython"]
# ///

"""Sync fork's origin remote with upstream — branches and tags."""

import sys

from git import InvalidGitRepositoryError, Repo
from git.exc import GitCommandError


def get_repo() -> Repo:
    try:
        return Repo(".", search_parent_directories=True)
    except InvalidGitRepositoryError:
        print("Error: not inside a git repository", file=sys.stderr)
        sys.exit(1)


def validate_remotes(repo: Repo) -> tuple:
    remotes = {r.name for r in repo.remotes}
    for name in ("origin", "upstream"):
        if name not in remotes:
            print(f"Error: remote '{name}' not found", file=sys.stderr)
            print(f"  Available remotes: {', '.join(sorted(remotes))}", file=sys.stderr)
            sys.exit(1)
    return repo.remotes["origin"], repo.remotes["upstream"]


def fetch_remote(remote) -> None:
    print(f"  Fetching {remote.name}...")
    try:
        remote.fetch(prune=True, tags=True)
    except GitCommandError as e:
        print(f"  Error fetching {remote.name}: {e.stderr}", file=sys.stderr)
        sys.exit(1)


def get_branch_names(remote) -> dict[str, str]:
    """Return {branch_name: commit_hex} for a remote, skipping HEAD."""
    prefix = f"{remote.name}/"
    branches = {}
    for ref in remote.refs:
        name = ref.name
        if name.endswith("/HEAD"):
            continue
        branch = name.removeprefix(prefix)
        branches[branch] = ref.commit.hexsha
    return branches


def push_to_origin(repo: Repo, refspecs: list[str], force: bool = False) -> bool:
    """Push refspecs to origin. Returns True on success."""
    if not refspecs:
        return True
    try:
        cmd = ["push", "origin"] + refspecs
        if force:
            cmd.insert(2, "--force-with-lease")
        repo.git.execute(["git"] + cmd)
        return True
    except GitCommandError as e:
        print(f"  Push error: {e.stderr}", file=sys.stderr)
        return False


def main() -> None:
    repo = get_repo()
    origin, upstream = validate_remotes(repo)

    print("Fetching remotes...")
    fetch_remote(upstream)
    fetch_remote(origin)
    print("  ✓ Fetched both remotes")
    print()

    upstream_branches = get_branch_names(upstream)
    origin_branches = get_branch_names(origin)

    upstream_names = set(upstream_branches)
    origin_names = set(origin_branches)

    missing = sorted(upstream_names - origin_names)
    shared = sorted(upstream_names & origin_names)
    origin_only = sorted(origin_names - upstream_names)

    diverged = [b for b in shared if upstream_branches[b] != origin_branches[b]]

    print(f"  upstream: {len(upstream_branches)} branches")
    print(f"  origin:  {len(origin_branches)} branches")
    print(f"  missing from origin: {len(missing)}")
    print(f"  shared: {len(shared)} ({len(diverged)} diverged)")
    print(f"  origin-only: {len(origin_only)}")
    print()

    print("Syncing branches...")
    if missing:
        refspecs = [f"upstream/{b}:refs/heads/{b}" for b in missing]
        print(f"  Pushing {len(missing)} new branches to origin...")
        push_to_origin(repo, refspecs)

    if diverged:
        refspecs = [f"upstream/{b}:refs/heads/{b}" for b in diverged]
        print(f"  Updating {len(diverged)} diverged branches on origin...")
        push_to_origin(repo, refspecs, force=True)

    if not missing and not diverged:
        print("  Nothing to sync")
    print("  ✓ Done")
    print()

    origin_tag_output = repo.git.ls_remote("origin", tags=True)
    upstream_tag_output = repo.git.ls_remote("upstream", tags=True)

    def parse_ls_remote_tags(output: str) -> dict[str, str]:
        """Parse ls-remote output into {tag_name: sha}. Skip ^{} derefs."""
        tags = {}
        for line in output.strip().splitlines():
            if not line:
                continue
            sha, ref = line.split("\t")
            if ref.endswith("^{}"):
                continue
            name = ref.removeprefix("refs/tags/")
            tags[name] = sha
        return tags

    origin_tags = parse_ls_remote_tags(origin_tag_output)
    upstream_tags = parse_ls_remote_tags(upstream_tag_output)

    missing_tags = sorted(set(upstream_tags) - set(origin_tags))
    shared_tags = sorted(set(upstream_tags) & set(origin_tags))
    origin_only_tags = sorted(set(origin_tags) - set(upstream_tags))
    diverged_tags = [t for t in shared_tags if upstream_tags[t] != origin_tags[t]]

    print("Syncing tags...")
    if missing_tags:
        refspecs = [f"refs/tags/{t}:refs/tags/{t}" for t in missing_tags]
        print(f"  Pushing {len(missing_tags)} new tags to origin...")
        push_to_origin(repo, refspecs)
    else:
        print("  No new tags to sync")
    print("  ✓ Done")
    print()

    if origin_only:
        print(f"Branches on origin but NOT upstream ({len(origin_only)}):")
        for b in origin_only:
            print(f"  - {b}")
        print()

    if diverged_tags:
        print(f"Diverged tags ({len(diverged_tags)}):")
        for t in diverged_tags:
            print(f"  - {t}  origin={origin_tags[t][:8]}  upstream={upstream_tags[t][:8]}")
        print()

    if origin_only_tags:
        print(f"Tags on origin but NOT upstream ({len(origin_only_tags)}):")
        for t in origin_only_tags:
            print(f"  - {t}")
        print()

    if not origin_only and not diverged_tags and not origin_only_tags:
        print("All branches and tags are in sync!")


if __name__ == "__main__":
    main()
