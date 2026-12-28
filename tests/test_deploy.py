from unittest.mock import MagicMock

import boto3
import pytest
from moto import mock_aws

from scripts import deploy as deploy_module
from scripts.deploy import cache_control, collect_files, content_type, deploy

BUCKET = "devops-portfolio-site-test"
DISTRIBUTION = "EDFDVBD6EXAMPLE"


@pytest.fixture
def s3():
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        yield client


@pytest.fixture
def cloudfront():
    client = MagicMock()
    client.create_invalidation.return_value = {"Invalidation": {"Id": "I123"}}
    return client


@pytest.fixture
def site(tmp_path):
    (tmp_path / "index.html").write_text("<h1>home</h1>", encoding="utf-8")
    (tmp_path / "error.html").write_text("<h1>404</h1>", encoding="utf-8")
    (tmp_path / "styles.css").write_text("body{}", encoding="utf-8")
    (tmp_path / "img").mkdir()
    (tmp_path / "img" / "logo.svg").write_text("<svg/>", encoding="utf-8")
    return tmp_path


def keys(s3):
    return {o["Key"] for o in s3.list_objects_v2(Bucket=BUCKET).get("Contents", [])}


def test_collect_files_uses_posix_keys_and_skips_hidden_files(site):
    (site / ".DS_Store").write_text("junk", encoding="utf-8")
    (site / ".git").mkdir()
    (site / ".git" / "config").write_text("junk", encoding="utf-8")
    assert set(collect_files(site)) == {
        "index.html",
        "error.html",
        "styles.css",
        "img/logo.svg",
    }


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("index.html", "text/html; charset=utf-8"),
        ("styles.css", "text/css; charset=utf-8"),
        ("img/logo.svg", "image/svg+xml"),
        ("PHOTO.JPG", "image/jpeg"),
    ],
)
def test_content_type(key, expected):
    assert content_type(key) == expected


def test_content_type_rejects_unknown_extension():
    with pytest.raises(ValueError, match="notes.xyz"):
        content_type("notes.xyz")


def test_html_is_revalidated_and_assets_are_cached():
    assert cache_control("index.html") == "no-cache"
    assert cache_control("styles.css") == "public, max-age=3600"


def test_missing_index_changes_nothing(s3, cloudfront, tmp_path):
    s3.put_object(Bucket=BUCKET, Key="index.html", Body=b"live")
    with pytest.raises(ValueError, match="index.html"):
        deploy(s3, cloudfront, BUCKET, DISTRIBUTION, tmp_path)
    assert keys(s3) == {"index.html"}
    cloudfront.create_invalidation.assert_not_called()


def test_unknown_file_type_changes_nothing(s3, cloudfront, site):
    s3.put_object(Bucket=BUCKET, Key="old.css", Body=b"old")
    (site / "notes.xyz").write_text("?", encoding="utf-8")
    with pytest.raises(ValueError):
        deploy(s3, cloudfront, BUCKET, DISTRIBUTION, site)
    assert keys(s3) == {"old.css"}


def test_uploads_html_last(s3, cloudfront, site):
    result = deploy(s3, cloudfront, BUCKET, DISTRIBUTION, site)
    assert result.uploaded == ["img/logo.svg", "styles.css", "error.html", "index.html"]
    assert keys(s3) == set(result.uploaded)


def test_sets_headers(s3, cloudfront, site):
    deploy(s3, cloudfront, BUCKET, DISTRIBUTION, site)
    head = s3.head_object(Bucket=BUCKET, Key="index.html")
    assert head["ContentType"] == "text/html; charset=utf-8"
    assert head["CacheControl"] == "no-cache"


def test_deletes_stale_objects(s3, cloudfront, site):
    s3.put_object(Bucket=BUCKET, Key="old.css", Body=b"old")
    result = deploy(s3, cloudfront, BUCKET, DISTRIBUTION, site)
    assert result.deleted == ["old.css"]
    assert "old.css" not in keys(s3)


def test_invalidates_and_waits(s3, cloudfront, site):
    result = deploy(s3, cloudfront, BUCKET, DISTRIBUTION, site)
    batch = cloudfront.create_invalidation.call_args.kwargs["InvalidationBatch"]
    assert batch["Paths"] == {"Quantity": 1, "Items": ["/*"]}
    cloudfront.get_waiter.assert_called_once_with("invalidation_completed")
    cloudfront.get_waiter.return_value.wait.assert_called_once_with(
        DistributionId=DISTRIBUTION, Id="I123"
    )
    assert result.invalidation_id == "I123"


def test_dry_run_makes_no_changes(s3, cloudfront, site):
    s3.put_object(Bucket=BUCKET, Key="old.css", Body=b"old")
    result = deploy(s3, cloudfront, BUCKET, DISTRIBUTION, site, dry_run=True)
    assert keys(s3) == {"old.css"}
    assert result.deleted == ["old.css"]
    assert "index.html" in result.uploaded
    assert result.invalidation_id is None
    cloudfront.create_invalidation.assert_not_called()


def test_cli_reports_a_bad_site_dir_without_a_traceback(tmp_path, capsys):
    code = deploy_module.main(
        ["--bucket", BUCKET, "--distribution-id", DISTRIBUTION, "--site-dir", str(tmp_path)]
    )
    assert code == 1
    assert "index.html" in capsys.readouterr().err
