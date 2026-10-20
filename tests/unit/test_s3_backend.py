"""Tests for S3StorageBackend.ensure_bucket.

The bucket is only created when it is missing: creating on every save needs bucket-admin rights, which an
object-only key (a typical Cloudflare R2 token) does not have, so every save failed with AccessDenied even
though the bucket existed. The already-exists race on creation stays benign (both original services relied on
it), and real failures (bad credentials, a refused creation) must still propagate instead of failing silently.
"""
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError

from app.services.storage.s3_backend import S3StorageBackend


def _client_error(code: str, op: str = "CreateBucket") -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": "boom"}}, op)


def _backend(head_error: str | None = None, create_error: str | None = None) -> tuple[S3StorageBackend, MagicMock]:
    client = MagicMock()
    if head_error is not None:
        client.head_bucket.side_effect = _client_error(head_error, "HeadBucket")
    if create_error is not None:
        client.create_bucket.side_effect = _client_error(create_error)
    return S3StorageBackend(settings=MagicMock(), client=client), client


def test_existing_bucket_is_not_created_and_the_check_is_remembered():
    backend, client = _backend()
    backend.ensure_bucket("protein-assets")
    backend.ensure_bucket("protein-assets")
    client.create_bucket.assert_not_called()
    client.head_bucket.assert_called_once_with(Bucket="protein-assets")


@pytest.mark.parametrize("missing_code", ["404", "NoSuchBucket", "NotFound"])
def test_missing_bucket_is_created(missing_code):
    backend, client = _backend(head_error=missing_code)
    backend.ensure_bucket("protein-assets")
    client.create_bucket.assert_called_once_with(Bucket="protein-assets")


@pytest.mark.parametrize("code", ["403", "AccessDenied", "Forbidden"])
def test_a_key_that_cannot_inspect_buckets_is_trusted_and_never_asked_to_create(code):
    backend, client = _backend(head_error=code)
    backend.ensure_bucket("protein-assets")  # must not raise
    client.create_bucket.assert_not_called()


@pytest.mark.parametrize("benign_code", ["BucketAlreadyOwnedByYou", "BucketAlreadyExists"])
def test_already_exists_race_on_creation_is_swallowed(benign_code):
    backend, _ = _backend(head_error="404", create_error=benign_code)
    backend.ensure_bucket("protein-assets")  # must not raise


@pytest.mark.parametrize("real_error_code", ["AccessDenied", "InvalidAccessKeyId", "SignatureDoesNotMatch", ""])
def test_real_errors_creating_a_missing_bucket_propagate(real_error_code):
    backend, _ = _backend(head_error="404", create_error=real_error_code)
    with pytest.raises(ClientError):
        backend.ensure_bucket("protein-assets")


@pytest.mark.parametrize("real_error_code", ["InvalidAccessKeyId", "SignatureDoesNotMatch", "500", ""])
def test_unexpected_errors_checking_the_bucket_propagate(real_error_code):
    backend, _ = _backend(head_error=real_error_code)
    with pytest.raises(ClientError):
        backend.ensure_bucket("protein-assets")
