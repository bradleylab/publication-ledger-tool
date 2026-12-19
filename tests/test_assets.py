import hashlib

import pytest

from ledger.assets import AssetError, hash_assets, image_references

BODY = """\
![First](/images/fig-1.png "Caption")
Text with a [link](https://example.org/page) that is not an image.
<img src="local.webp" alt="second">
![Again](/images/fig-1.png)
![Ref][r]

[r]: /images/fig-2.jpg
[docs]: https://example.org/docs
"""


def test_references_in_order_without_duplicates():
    assert image_references(BODY) == [
        "/images/fig-1.png",
        "local.webp",
        "/images/fig-2.jpg",
    ]


def test_mdx_image_imports_are_found():
    body = (
        "import Chart from '../charts/chart.svg'\nimport Thing from './Thing.astro'\n"
    )
    assert image_references(body) == ["../charts/chart.svg"]


def test_hashes_resolve_against_public_and_post_folders(tmp_path):
    public, posts = tmp_path / "public", tmp_path / "posts"
    (public / "images").mkdir(parents=True)
    posts.mkdir()
    files = {
        public / "images/fig-1.png": b"one",
        posts / "local.webp": b"two",
        public / "images/fig-2.jpg": b"three",
    }
    for path, data in files.items():
        path.write_bytes(data)
    assert hash_assets(BODY, posts, public) == [
        {"path": "/images/fig-1.png", "sha256": hashlib.sha256(b"one").hexdigest()},
        {"path": "local.webp", "sha256": hashlib.sha256(b"two").hexdigest()},
        {"path": "/images/fig-2.jpg", "sha256": hashlib.sha256(b"three").hexdigest()},
    ]


@pytest.mark.parametrize(
    "body, message",
    [
        ("![x](https://cdn.example.org/a.png)", "remote images cannot be pinned"),
        ("![x](//cdn.example.org/a.png)", "remote images cannot be pinned"),
        ("![x](missing.png)", "no file at"),
    ],
)
def test_unpinnable_images_are_refused(tmp_path, body, message):
    with pytest.raises(AssetError, match=message):
        hash_assets(body, tmp_path, tmp_path)


def test_component_image_attributes_are_found():
    body = (
        '<Figure src="/images/scan.jpg" alt="A sheet">\n  Caption.\n</Figure>\n'
        '<Compare\n  before="/images/scan.jpg"\n  after="/images/overlay.webp"\n/>\n'
        '<Figure src="/data/table.csv" caption="not an image" />\n'
        'Prose that mentions src="/images/prose.png" outside any tag.\n'
    )
    assert image_references(body) == ["/images/scan.jpg", "/images/overlay.webp"]
