"""Check the published image of a commit, the way a stranger gets it (ADR 0050).

It asks the registry without signing in, so it also shows whether the image is public.
Then it downloads the image by its digest and runs every check of
check_container_image.py on it.

Usage:
    python scripts/check_published_image.py COMMIT
"""

import argparse
import json
import re
import ssl
import sys
import urllib.error
import urllib.request
from collections.abc import Sequence
from pathlib import Path

import certifi

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_container_image as container

REGISTRY = "https://ghcr.io"
REPOSITORY = "kingsley-htut/pennytrack-hosted"
NAME = f"ghcr.io/{REPOSITORY}"
SETTINGS = (
    "https://github.com/users/Kingsley-Htut/packages/container/"
    "pennytrack-hosted/settings"
)
# One image for one kind of computer, in the two ways a registry may describe it.
KINDS = (
    "application/vnd.oci.image.manifest.v1+json, "
    "application/vnd.docker.distribution.manifest.v2+json"
)
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


def fetch(url: str, headers: dict[str, str]) -> tuple[dict[str, str], bytes]:
    """Return the headers and the answer of an address on the registry."""
    trusted = ssl.create_default_context()
    # A Mac's Python may know no certificate authorities of its own.
    trusted.load_verify_locations(certifi.where())
    asked = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(asked, timeout=30, context=trusted) as reply:
        return {
            name.lower(): text for name, text in reply.headers.items()
        }, reply.read()


def public_digest(commit: str) -> str:
    """Return the digest of a commit's image, asked for by nobody in particular."""
    try:
        _, body = fetch(
            f"{REGISTRY}/token?service=ghcr.io&scope=repository:{REPOSITORY}:pull", {}
        )
        headers, _ = fetch(
            f"{REGISTRY}/v2/{REPOSITORY}/manifests/{commit}",
            {"Authorization": f"Bearer {json.loads(body)['token']}", "Accept": KINDS},
        )
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise container.CheckError(
                f"The image is not public, or not published yet. See {SETTINGS}"
            ) from None
        if error.code == 404:
            raise container.CheckError(
                "This commit has no published image. Start with: "
                "zsh scripts/publish_image.zsh"
            ) from None
        raise container.CheckError(f"The registry answered {error.code}.") from None
    except OSError as error:
        raise container.CheckError(
            f"The registry did not answer ({type(error).__name__})."
        ) from None
    digest = headers.get("docker-content-digest", "")
    if not DIGEST.fullmatch(digest):
        raise container.CheckError("The registry gave no digest.")
    return digest


def check_origin(image: str, commit: str) -> None:
    """Check that the image says it was built from this commit."""
    platform = ("--platform", "linux/amd64")
    about = json.loads(container.docker("image", "inspect", *platform, image))[0]
    labels = about["Config"].get("Labels") or {}
    if labels.get("org.opencontainers.image.revision") != commit:
        raise container.CheckError("The image was built from another commit.")
    print(f"  ok    built from commit {commit[:7]}")


def main(argv: Sequence[str] | None = None) -> int:
    """Check the image. Return 0 if it is public and passes."""
    parser = argparse.ArgumentParser(description="Check the published image.")
    parser.add_argument("commit", help="the full commit that was published")
    commit = parser.parse_args(argv).commit
    try:
        if not re.fullmatch(r"[0-9a-f]{40}", commit):
            raise container.CheckError("Give the full commit, which has 40 characters.")
        container.find_docker()
        image = f"{NAME}@{public_digest(commit)}"
        print("  ok    everybody can download it")
        container.docker("pull", "--quiet", "--platform", "linux/amd64", image)
        check_origin(image, commit)
    except container.CheckError as error:
        print(f"STOP: {error}", file=sys.stderr)
        return 1
    if container.main([image]):
        return 1
    print(f"DONE: this is the published image:\n  {image}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
