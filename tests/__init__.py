"""QuoteMaster test-suite. The bundled customer master is NOT loaded into the isolated databases the tests create."""
import os

os.environ.setdefault("QUOTEMASTER_NO_SEED", "1")
