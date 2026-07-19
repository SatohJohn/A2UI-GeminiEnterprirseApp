"""a2a-sdk compatibility layer."""

import sys
import a2a.types

if hasattr(a2a.types, "a2a_pb2"):
    sys.modules["a2a_pb2"] = a2a.types.a2a_pb2
