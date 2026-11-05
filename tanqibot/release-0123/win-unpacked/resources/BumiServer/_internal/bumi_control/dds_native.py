"""
Native DDS client via ctypes — no cyclonedds Python package needed.
Uses precompiled libddsc.so directly.
"""
import os
import ctypes
import struct
import time
from ctypes import c_char_p, c_void_p, c_int, c_uint, c_bool, c_double, byref, POINTER

# ─── Load DDS lib ───────────────────────────────────────────────────────
_here = os.path.dirname(os.path.abspath(__file__))
_lib_paths = [
    os.path.join(os.path.dirname(_here), "lib", "libddsc.so"),
    os.path.join(os.path.expanduser("~"), "lib", "libddsc.so"),
    "/data/data/com.termux/files/usr/lib/libddsc.so",
]
_dll = None
for p in _lib_paths:
    if os.path.exists(p):
        _dll = ctypes.CDLL(p)
        break
if not _dll:
    raise RuntimeError(f"libddsc.so not found. Tried: {_lib_paths}")

# ─── DDS C API ──────────────────────────────────────────────────────────
# Participant
_dll.dds_create_participant.argtypes = [c_uint, c_void_p, c_void_p]
_dll.dds_create_participant.restype = c_void_p

_dll.dds_delete.argtypes = [c_void_p]
_dll.dds_delete.restype = c_int

# Topic
_dll.dds_create_topic.argtypes = [c_void_p, c_void_p, c_char_p, c_void_p, c_void_p, c_void_p]
_dll.dds_create_topic.restype = c_void_p

# Writer
_dll.dds_create_writer.argtypes = [c_void_p, c_void_p, c_void_p, c_void_p]
_dll.dds_create_writer.restype = c_void_p

_dll.dds_write.argtypes = [c_void_p, c_void_p]
_dll.dds_write.restype = c_int

# Reader
_dll.dds_create_reader.argtypes = [c_void_p, c_void_p, c_void_p, c_void_p]
_dll.dds_create_reader.restype = c_void_p

_dll.dds_read.argtypes = [c_void_p, c_void_p, c_void_p, c_uint]
_dll.dds_read.restype = c_int

_dll.dds_take.argtypes = [c_void_p, c_void_p, c_void_p, c_uint]
_dll.dds_take.restype = c_int

# Misc
_dll.dds_sleepuntil.argtypes = [c_int64_t]
_dll.dds_sleepuntil.restype = None


# ─── DDS Return Codes ───────────────────────────────────────────────────
DDS_RETCODE_OK = 0

# ─── Simple Types (IDL structs as bytes) ────────────────────────────────

# RobotSetMode::SetMode: { uint16_t mode; }
def _pack_set_mode(mode: int) -> bytes:
    return struct.pack("<Hxx", mode)  # 2 bytes + 2 pad for 4-byte alignment

# RobotControlCmd::ControlCmd v3.1.0: { double axes[3]; int32_t action; uint16_t data; }
def _pack_control_cmd(ver: float, hor: float, action: int, data: int = 0) -> bytes:
    # axes=[x,y,z]=[ver, 0, hor]; 8*3+4+2+2pad = 32
    return struct.pack("<dddiHxx", ver, 0.0, hor, action, data)


# ─── Topic Type Names (must match robot's IDL) ──────────────────────────

SET_MODE_TYPE = b"RobotSetMode::SetMode"
CONTROL_CMD_TYPE = b"RobotControlCmd::ControlCmd"
STATUS_TYPE = b"RobotStatus::StatusData"


# ─── High-Level API ─────────────────────────────────────────────────────

class DdsClient:
    """Minimal DDS client for Bumi robot control."""

    def __init__(self, domain_id: int = 0):
        self._dp = _dll.dds_create_participant(domain_id, None, None)
        if not self._dp:
            raise RuntimeError("Failed to create DDS participant")
        self._writers = {}
        self._reader = None
        time.sleep(0.5)  # Let discovery happen

    def close(self):
        for w in self._writers.values():
            _dll.dds_delete(w)
        if self._reader:
            _dll.dds_delete(self._reader)
        _dll.dds_delete(self._dp)

    def create_writer(self, topic_name: str, type_name: str) -> c_void_p:
        key = (topic_name, type_name)
        if key in self._writers:
            return self._writers[key]

        # Create topic
        topic = _dll.dds_create_topic(
            self._dp, None, topic_name.encode(), None, None, None
        )
        if not topic:
            raise RuntimeError(f"Failed to create topic: {topic_name}")

        # Create writer
        writer = _dll.dds_create_writer(self._dp, topic, None, None)
        if not writer:
            _dll.dds_delete(topic)
            raise RuntimeError(f"Failed to create writer: {topic_name}")

        self._writers[key] = writer
        return writer

    def create_reader(self, topic_name: str) -> c_void_p:
        if self._reader:
            return self._reader

        topic = _dll.dds_create_topic(
            self._dp, None, topic_name.encode(), None, None, None
        )
        if not topic:
            raise RuntimeError(f"Failed to create topic: {topic_name}")

        self._reader = _dll.dds_create_reader(self._dp, topic, None, None)
        if not self._reader:
            _dll.dds_delete(topic)
            raise RuntimeError(f"Failed to create reader: {topic_name}")

        return self._reader

    def write(self, writer: c_void_p, data: bytes) -> int:
        buf = (ctypes.c_char * len(data)).from_buffer_copy(data)
        return _dll.dds_write(writer, ctypes.cast(buf, c_void_p))

    def read(self, max_samples: int = 1):
        """Return raw data from reader (best-effort)."""
        if not self._reader:
            return None
        # Simplified: just check if data is available
        # Full implementation needs proper CDR deserialization
        return None


# ─── Convenience ────────────────────────────────────────────────────────

class BumiDds:
    """Bumi-specific DDS interface."""

    def __init__(self):
        self._dds = DdsClient()
        self._setmode_writer = None
        self._cmd_writer = None

    def init(self, mode: int = 1) -> bool:
        """Initialize: send SetMode, create cmd writer."""
        try:
            # SetMode → Control_Mode_Topic
            self._setmode_writer = self._dds.create_writer(
                "Control_Mode_Topic", "RobotSetMode::SetMode"
            )
            time.sleep(0.1)
            data = _pack_set_mode(mode)
            self._dds.write(self._setmode_writer, data)
            time.sleep(0.2)

            # ControlCmd → Control_Cmd_Topic
            self._cmd_writer = self._dds.create_writer(
                "Control_Cmd_Topic", "RobotControlCmd::ControlCmd"
            )
            return True
        except Exception as e:
            print(f"[DDS] Init failed: {e}")
            return False

    def send_cmd(self, ver: float = 0.0, hor: float = 0.0, action: int = 17, index: int = 0):
        """Send ControlCmd."""
        if not self._cmd_writer:
            return
        data = _pack_control_cmd(ver, hor, action, index)
        self._dds.write(self._cmd_writer, data)

    def close(self):
        self._dds.close()
