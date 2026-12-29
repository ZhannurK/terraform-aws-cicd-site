"""Upload the static site to S3 and refresh the CloudFront cache.

Usage:
    python -m scripts.deploy --bucket BUCKET --distribution-id ID [--dry-run]
"""

import argparse
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import boto3

# An explicit table: mimetypes reads the Windows registry, so its answers
# differ between a laptop and the CI runner.
CONTENT_TYPES = {
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".ico": "image/x-icon",
    ".jpeg": "image/jpeg",
    ".jpg": "image/jpeg",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".txt": "text/plain; charset=utf-8",
    ".webp": "image/webp",
    ".woff2": "font/woff2",
}


@dataclass(frozen=True)
class DeployResult:
    uploaded: list[str]
    deleted: list[str]
    invalidation_id: str | None


def collect_files(site_dir: Path) -> dict[str, Path]:
    """Map S3 keys to local files, skipping hidden files and folders."""
    files = {}
    for path in sorted(site_dir.rglob("*")):
        relative = path.relative_to(site_dir)
        if path.is_file() and not any(part.startswith(".") for part in relative.parts):
            files[relative.as_posix()] = path
    if "index.html" not in files:
        raise ValueError(f"index.html not found in {site_dir}, refusing to deploy")
    return files


def content_type(key: str) -> str:
    suffix = PurePosixPath(key).suffix.lower()
    if suffix not in CONTENT_TYPES:
        raise ValueError(f"no content type known for {key}")
    return CONTENT_TYPES[suffix]


def cache_control(key: str) -> str:
    return "no-cache" if key.endswith(".html") else "public, max-age=3600"


def _upload_order(key: str) -> tuple[bool, bool, str]:
    # Assets first and index.html last, so a live page never links to a file
    # that is not there yet.
    return key.endswith(".html"), key == "index.html", key


def _remote_keys(s3, bucket: str) -> set[str]:
    pages = s3.get_paginator("list_objects_v2").paginate(Bucket=bucket)
    return {item["Key"] for page in pages for item in page.get("Contents", [])}


def deploy(
    s3,
    cloudfront,
    bucket: str,
    distribution_id: str,
    site_dir: Path,
    dry_run: bool = False,
) -> DeployResult:
    """Make the bucket match site_dir, then invalidate the CDN cache."""
    # Everything that can be wrong with the local files is checked here,
    # before the first change to the bucket.
    files = collect_files(site_dir)
    types = {key: content_type(key) for key in files}

    to_upload = sorted(files, key=_upload_order)
    to_delete = sorted(_remote_keys(s3, bucket) - files.keys())
    if dry_run:
        return DeployResult(to_upload, to_delete, None)

    for key in to_upload:
        s3.put_object(
            Bucket=bucket,
            Key=key,
            Body=files[key].read_bytes(),
            ContentType=types[key],
            CacheControl=cache_control(key),
        )
    for key in to_delete:
        s3.delete_object(Bucket=bucket, Key=key)

    invalidation_id = _invalidate(cloudfront, distribution_id)
    return DeployResult(to_upload, to_delete, invalidation_id)


def _invalidate(cloudfront, distribution_id: str) -> str:
    response = cloudfront.create_invalidation(
        DistributionId=distribution_id,
        InvalidationBatch={
            "Paths": {"Quantity": 1, "Items": ["/*"]},
            "CallerReference": f"deploy-{uuid.uuid4()}",
        },
    )
    invalidation_id = response["Invalidation"]["Id"]
    cloudfront.get_waiter("invalidation_completed").wait(
        DistributionId=distribution_id, Id=invalidation_id
    )
    return invalidation_id


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--distribution-id", required=True)
    parser.add_argument("--site-dir", type=Path, default=Path("site"))
    parser.add_argument("--dry-run", action="store_true", help="only print the changes")
    args = parser.parse_args(argv)

    try:
        result = deploy(
            boto3.client("s3"),
            boto3.client("cloudfront"),
            args.bucket,
            args.distribution_id,
            args.site_dir,
            dry_run=args.dry_run,
        )
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    prefix = "would " if args.dry_run else ""
    for key in result.uploaded:
        print(f"{prefix}upload {key}")
    for key in result.deleted:
        print(f"{prefix}delete {key}")
    if result.invalidation_id:
        print(f"invalidation {result.invalidation_id} completed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
