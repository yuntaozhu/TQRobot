"""Install lightweight cyclonedds stubs so unit tests import without the wheel."""
from __future__ import annotations

import sys
from types import ModuleType


def ensure_cyclonedds_stub() -> None:
    if "cyclonedds" in sys.modules and hasattr(sys.modules["cyclonedds"], "domain"):
        return

    def _mod(name: str) -> ModuleType:
        m = ModuleType(name)
        sys.modules[name] = m
        return m

    cyc = _mod("cyclonedds")
    domain = _mod("cyclonedds.domain")
    domain.DomainParticipant = object
    pub = _mod("cyclonedds.pub")
    pub.DataWriter = object
    pub.Publisher = object
    sub = _mod("cyclonedds.sub")
    sub.DataReader = object
    sub.Subscriber = object
    topic = _mod("cyclonedds.topic")
    topic.Topic = object
    idl = _mod("cyclonedds.idl")
    idl_types = _mod("cyclonedds.idl.types")
    idl_types.uint16 = int
    idl_types.int16 = int
    idl_types.float32 = float
    idl_types.sequence = list
    idl_types.array = list
    util = _mod("cyclonedds.util")
    util.duration = lambda *a, **k: 0
    cyc.domain = domain
    cyc.pub = pub
    cyc.sub = sub
    cyc.topic = topic
    cyc.idl = idl
