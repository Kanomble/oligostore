"""Exercise the dedicated Redis service from independent Python interpreters."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from django.conf import settings
from django.test import SimpleTestCase

from core.models import SequenceFile
from core.services.workspace_index import indexed_upload


class SharedCacheTests(SimpleTestCase):
    def test_second_worker_can_view_without_reparsing(self):
        media = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(self.settings(MEDIA_ROOT=media))
        Path(media, "shared.fa").write_bytes(b">one\nAA\n>two\n" + b"C" * 250000)
        source = SequenceFile(pk=1, file="shared.fa", file_type="fasta")
        upload = indexed_upload(source)
        child = """
import sys
from unittest.mock import patch
import django
django.setup()
from django.test import override_settings
from core.models import SequenceFile
from core.services.workspace_index import indexed_upload

with override_settings(MEDIA_ROOT=sys.argv[1]), patch("core.services.workspace_index._build", side_effect=AssertionError):
    source = SequenceFile(pk=1, file="shared.fa", file_type="fasta")
    upload = indexed_upload(source)
    assert upload.records[1].seq[249995:250000] == "CCCCC"
    print(upload.checksum)
"""
        result = subprocess.run(
            [sys.executable, "-c", child, media], text=True, capture_output=True, timeout=30,
            env={**os.environ, "POSTGRES_DB": settings.DATABASES["default"]["NAME"]},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), upload.checksum)
