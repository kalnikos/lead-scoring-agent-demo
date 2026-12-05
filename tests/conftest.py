import os
import sys
import tempfile

# Make the project root importable (agent.py, scorers.py, storage.py ...)
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# Tests must never call a paid API, whatever is in the local .env
os.environ["SCORER_MODE"] = "mock"

# Agent run logs go to a temp folder, not the project
os.environ["LOG_DIR"] = tempfile.mkdtemp(prefix="lead-agent-logs-")
