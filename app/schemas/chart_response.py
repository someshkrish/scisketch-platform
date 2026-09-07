from pydantic import BaseModel, ConfigDict


class ChartBase64Response(BaseModel):
    """The `image` field's exact shape — `/api/datasets/image?key=<S3_KEY>` — is load-bearing:
    Spring's ChartController extracts the S3 key via a naive `indexOf("key=")` substring
    search, not real URL parsing, and does not URL-decode the result. Changing this format
    (e.g. reordering query params, URL-encoding the key) would silently break Spring's key
    extraction without any error on either side."""

    model_config = ConfigDict(extra="forbid")

    image: str
    format: str = "png"
