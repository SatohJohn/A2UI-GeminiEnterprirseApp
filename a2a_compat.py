"""a2a-sdk v1.1.1 compatibility layer for a2ui-agent-sdk and ADK.

Patches a2a.types to restore DataPart, TextPart, Part.root, and AgentCard
legacy keywords for backward compatibility on a2a-sdk v1.1.1.
"""

from google.protobuf.json_format import MessageToDict, ParseDict
from google.protobuf.struct_pb2 import Value
import a2a.types

class DataPart:
    def __init__(self, data=None, metadata=None):
        self.data = data or {}
        self.metadata = metadata or {}

    def __repr__(self):
        return f"DataPart(data={self.data!r}, metadata={self.metadata!r})"

class TextPart:
    def __init__(self, text=""):
        self.text = text

    def __repr__(self):
        return f"TextPart(text={self.text!r})"

# Inject missing types into a2a.types
if not hasattr(a2a.types, "DataPart"):
    setattr(a2a.types, "DataPart", DataPart)

if not hasattr(a2a.types, "TextPart"):
    setattr(a2a.types, "TextPart", TextPart)

# Patch Part class
PartClass = a2a.types.Part

if not getattr(PartClass, "_a2ui_compat_patched", False):
    _orig_init = PartClass.__init__

    def _compat_init(self, *args, root=None, **kwargs):
        if root is not None:
            if isinstance(root, DataPart):
                if root.data is not None and "data" not in kwargs:
                    if isinstance(root.data, dict):
                        val_msg = Value()
                        ParseDict(root.data, val_msg)
                        kwargs["data"] = val_msg
                    else:
                        kwargs["data"] = root.data
                if root.metadata and "metadata" not in kwargs:
                    kwargs["metadata"] = root.metadata
            elif isinstance(root, TextPart):
                if root.text and "text" not in kwargs:
                    kwargs["text"] = root.text
        elif "data" in kwargs and isinstance(kwargs["data"], dict):
            val_msg = Value()
            ParseDict(kwargs["data"], val_msg)
            kwargs["data"] = val_msg

        _orig_init(self, *args, **kwargs)

    PartClass.__init__ = _compat_init

    @property
    def root(self):
        # Read from protobuf fields safely
        try:
            has_data = bool(self.WhichOneof("content") == "data" or len(self.data.ListFields()) > 0 or len(self.data.struct_value.fields) > 0)
        except Exception:
            has_data = bool(getattr(self, "data", None))

        if has_data:
            data_val = getattr(self, "data", None)
            if data_val is not None:
                if isinstance(data_val, Value):
                    data_dict = MessageToDict(data_val)
                elif isinstance(data_val, dict):
                    data_dict = data_val
                else:
                    data_dict = {}
            else:
                data_dict = {}
            metadata_dict = dict(getattr(self, "metadata", {}) or {})
            return DataPart(data=data_dict, metadata=metadata_dict)

        try:
            has_text = bool(self.WhichOneof("content") == "text" or self.text)
        except Exception:
            has_text = bool(getattr(self, "text", None))

        if has_text:
            return TextPart(text=getattr(self, "text", ""))
        return None

    PartClass.root = root
    PartClass._a2ui_compat_patched = True

# Patch AgentCard class to support legacy `url` and `preferred_transport` kwargs
AgentCardClass = a2a.types.AgentCard

if not getattr(AgentCardClass, "_a2ui_compat_patched", False):
    _orig_card_init = AgentCardClass.__init__

    def _compat_card_init(self, *args, url=None, preferred_transport=None, **kwargs):
        if url is not None or preferred_transport is not None:
            interfaces = list(kwargs.get("supported_interfaces", []))
            interface_kwargs = {}
            if url is not None:
                interface_kwargs["url"] = url
            if preferred_transport is not None:
                interface_kwargs["protocol_binding"] = preferred_transport

            if interface_kwargs and hasattr(a2a.types, "AgentInterface"):
                interfaces.append(a2a.types.AgentInterface(**interface_kwargs))
            kwargs["supported_interfaces"] = interfaces

        _orig_card_init(self, *args, **kwargs)

    AgentCardClass.__init__ = _compat_card_init
    AgentCardClass._a2ui_compat_patched = True
