"""Test DDS loading on phone — pushed and run locally"""
import ctypes, os, subprocess

home = "/data/data/com.termux/files/home"
prefix = "/data/data/com.termux/files/usr"
libdir = f"{home}/lib"

# Fix symlinks to be absolute
for libdir in [libdir, f"{prefix}/lib"]:
    os.makedirs(libdir, exist_ok=True)
    for name, target in [("libssl.so.1.1", "libssl.so.3"), ("libcrypto.so.1.1", "libcrypto.so.3")]:
        src = f"{libdir}/{name}"
        tgt = f"{libdir}/{target}"
        if os.path.exists(tgt) and not os.path.exists(src):
            try:
                os.symlink(tgt, src)
                print(f"  ln -s {tgt} {src}")
            except:
                pass

# Set LD_LIBRARY_PATH
os.environ["LD_LIBRARY_PATH"] = f"{libdir}:{prefix}/lib"
print(f"LD_LIBRARY_PATH={os.environ['LD_LIBRARY_PATH']}")

# Try loading
lib = f"{home}/lib/libddsc.so"
print(f"Loading {lib} (exists={os.path.exists(lib)})")
try:
    dll = ctypes.CDLL(lib)
    print(f"✅ DLL loaded: {dll}")
    # Quick API test
    dll.dds_create_participant.restype = ctypes.c_void_p
    dll.dds_create_participant.argtypes = [ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
    dp = dll.dds_create_participant(0, None, None)
    print(f"✅ Participant created: {dp}")
except OSError as e:
    print(f"❌ {e}")
    # Check what's missing
    result = subprocess.run(["readelf", "-d", lib], capture_output=True, text=True)
    for line in result.stdout.splitlines():
        if "NEEDED" in line:
            print(f"  NEEDED: {line.strip()}")
