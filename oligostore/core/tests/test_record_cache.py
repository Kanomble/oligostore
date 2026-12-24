import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from core.services import sequence_records


class RecordCacheTests(SimpleTestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "sample"
        self.source = SimpleNamespace(file=SimpleNamespace(path=self.path), file_type="fasta")
        self.addCleanup(sequence_records._load_sequences_cached.cache_clear)

    def test_exact_bytes_and_format_control_reuse(self):
        self.path.write_bytes(b"one")
        loader = Mock(side_effect=lambda stream, kind: [stream.read()])
        read = sequence_records.get_sequence_records
        self.assertEqual(read(self.source, loader), ("one",))
        self.assertEqual(read(self.source, loader), ("one",))
        self.assertEqual(loader.call_count, 1)
        self.source.file_type = "snapgene"
        self.assertEqual(read(self.source, loader), (b"one",))
        self.path.write_bytes(b"two")
        self.assertEqual(read(self.source, loader), (b"two",))
        self.path.unlink()
        with self.assertRaises(FileNotFoundError):
            read(self.source, loader)

    @patch.object(sequence_records, "_MAX_CACHED_BYTES", 2)
    def test_larger_inputs_are_read_from_the_start_and_never_cached(self):
        self.path.write_bytes(b"large")
        loader = Mock(side_effect=lambda stream, kind: [stream.read()])
        for _ in range(2):
            self.assertEqual(sequence_records.get_sequence_records(self.source, loader), ("large",))
        self.assertEqual(loader.call_count, 2)
