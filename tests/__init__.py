import os
import tempfile
import uuid

# Keep the test suite hermetic: production auto-loads a user overlay, but tests
# should start from the built-in lexicon unless they pass an explicit path.
os.environ.setdefault(
    "RAGE_LEXICON",
    os.path.join(tempfile.gettempdir(), f"rage-test-lexicon-{uuid.uuid4().hex}.json"),
)
