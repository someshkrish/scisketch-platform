"""Tests for S3StorageBackend.ensure_bucket's error-code handling.

The bucket-already-exists race is genuinely benign and must stay swallowed (both original
services relied on this for idempotent bucket creation), but a bare `except ClientError: pass`
previously swallowed EVERYTHING, including real failures like a permission or credentials
problem -- those must propagate instead of failing silently and surfacing as a much more
confusing error later (or not at all) on the subsequent put_object/get_object call.
"""
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError

from app.services.storage.s3_backend import S3StorageBackend


def _client_error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": "boom"}}, "CreateBucket")


def _backend_with_create_bucket_error(code: str) -> tuple[S3StorageBackend, MagicMock]:
    client = MagicMock()
    client.create_bucket.side_effect = _client_error(code)
    backend = S3StorageBackend(settings=MagicMock(), client=client)
    return backend, client


@pytest.mark.parametrize("benign_code", ["BucketAlreadyOwnedByYou", "BucketAlreadyExists"])
def test_ensure_bucket_swallows_already_exists_races(benign_code):
    backend, _ = _backend_with_create_bucket_error(benign_code)
    backend.ensure_bucket("protein-assets")  # must not raise


@pytest.mark.parametrize(
    "real_error_code", ["AccessDenied", "InvalidAccessKeyId", "SignatureDoesNotMatch", ""]
)
def test_ensure_bucket_reraises_real_errors(real_error_code):
    backend, _ = _backend_with_create_bucket_error(real_error_code)
    with pytest.raises(ClientError):
        backend.ensure_bucket("protein-assets")


def test_ensure_bucket_succeeds_silently_when_creation_works():
    client = MagicMock()
    backend = S3StorageBackend(settings=MagicMock(), client=client)
    backend.ensure_bucket("protein-assets")
    client.create_bucket.assert_called_once_with(Bucket="protein-assets")
