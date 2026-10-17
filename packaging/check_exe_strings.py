from pathlib import Path

p = Path(__file__).resolve().parents[1] / "tanqibot/release/win-unpacked/resources/BumiServer/BumiServer.exe"
b = p.read_bytes()
text = b.decode("latin1", errors="ignore")
for s in ("/api/jog", "dds_unmatched", "Capabilities", "dds_gate"):
    print(s, s in text)
print("exe", p, "size", p.stat().st_size)
