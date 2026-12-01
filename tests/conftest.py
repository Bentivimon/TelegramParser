import os
import sys

# tests/ lives next to TelegramParser.ServerPy/, not inside it - make the
# service's modules importable as `import raw_storage` etc. without turning
# it into an installed package.
_SERVERPY = os.path.join(os.path.dirname(__file__), "..", "TelegramParser.ServerPy")
sys.path.insert(0, os.path.abspath(_SERVERPY))

# Same idea for the sandbox's synthetic data generator (TZ-SANDBOX), used
# by tests/test_sandbox.py.
_SYNTHETIC_DATA = os.path.join(os.path.dirname(__file__), "..", "sandbox", "synthetic_data")
sys.path.insert(0, os.path.abspath(_SYNTHETIC_DATA))

# Same idea for TelegramParser.ChannelAudience's analytics_topics module
# (Z3 TF-IDF/NMF persistence), used by tests/test_analytics_topics.py.
_CHANNEL_AUDIENCE = os.path.join(os.path.dirname(__file__), "..", "TelegramParser.ChannelAudience")
sys.path.insert(0, os.path.abspath(_CHANNEL_AUDIENCE))
