import os
from unittest import skipUnless


LOCAL_MEDIA = os.environ.get("OLIGOSTORE_TEST_LOCAL_MEDIA") == "1"
requires_local_media = skipUnless(LOCAL_MEDIA, "Requires private media fixtures")
