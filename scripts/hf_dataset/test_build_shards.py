import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image
import pyarrow as pa
import pyarrow.parquet as pq

import build_shards as builder


class ShardCacheTests(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.inputs = self.root / "input"
        self.inputs.mkdir()
        (self.root / "data").mkdir()
        self.shard = self.root / "data" / "train-00000-of-00001.parquet"

    def image(self, identifier, color):
        Image.new("RGB", (4, 4), color).save(self.inputs / f"{identifier}.png")

    def build(self, *rows):
        return builder.write_shard((0, 1, list(rows), self.inputs, self.root))

    def test_legacy_shard_is_rebuilt_when_expected_ids_change(self):
        pq.write_table(pa.table({"id": ["stale-id"]}), self.shard)
        self.image("new-id", "red")
        self.build({"id": "new-id"})
        self.assertEqual(pq.read_table(self.shard, columns=["id"]).column("id").to_pylist(), ["new-id"])

    def test_identical_inputs_keep_the_cached_shard(self):
        self.image("same", "red")
        row = {"id": "same", "prompt": "original"}
        first = self.build(row)
        with patch.object(builder, "encode", side_effect=AssertionError("identical input was re-encoded")):
            self.assertEqual(first, self.build(dict(row)))

    def test_recipe_and_source_image_changes_each_rebuild(self):
        self.image("same", "red")
        self.build({"id": "same", "prompt": "original"})
        self.build({"id": "same", "prompt": "revised"})
        self.assertEqual(pq.read_table(self.shard, columns=["prompt"]).column("prompt").to_pylist(), ["revised"])

        self.image("same", "blue")
        self.build({"id": "same", "prompt": "revised"})
        raw = pq.read_table(self.shard, columns=["image"]).column("image")[0].as_py()["bytes"]
        with Image.open(io.BytesIO(raw)) as image:
            self.assertEqual(image.getpixel((0, 0)), (0, 0, 255))

    def test_same_shard_count_with_reordered_rows_rebuilds(self):
        self.image("first", "red")
        self.image("second", "blue")
        self.build({"id": "first"}, {"id": "second"})
        self.build({"id": "second"}, {"id": "first"})
        self.assertEqual(
            pq.read_table(self.shard, columns=["id"]).column("id").to_pylist(), ["second", "first"],
        )


if __name__ == "__main__":
    unittest.main()
