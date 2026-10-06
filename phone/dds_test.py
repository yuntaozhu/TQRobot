#!/data/data/com.termux/files/usr/bin/python3
"""手机 DDS 连通性测试 — 用 cyclonedds 包 (和 PC 一致)"""
import os, sys, time

H = "/data/data/com.termux/files/home"
os.environ["LD_LIBRARY_PATH"] = f"{H}/ci011/lib:" + os.environ.get("LD_LIBRARY_PATH", "")
sys.path.insert(0, f"{H}/bumi_app")

# DDS 配置 (WiFi 桥接器: 手机 192.168.55.100 -> Bumi 192.168.55.102)
import socket
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
try:
    s.connect(("192.168.55.102", 80))
    LOCAL_IP = s.getsockname()[0]
finally:
    s.close()
print(f"本机 IP: {LOCAL_IP}")

CONFIG = f"/data/data/com.termux/files/home/dds_config.xml"
with open(CONFIG, "w") as f:
    f.write(f"""<?xml version="1.0" encoding="UTF-8"?>
<CycloneDDS>
  <Domain id="any">
    <General>
      <NetworkInterfaceAddress>{LOCAL_IP}</NetworkInterfaceAddress>
      <Transport>udp</Transport>
      <AllowMulticast>false</AllowMulticast>
    </General>
    <Discovery>
      <ParticipantIndex>auto</ParticipantIndex>
      <Peers><Peer address="192.168.55.102"/></Peers>
    </Discovery>
    <Compatibility>
      <StandardsConformance>lax</StandardsConformance>
    </Compatibility>
  </Domain>
</CycloneDDS>""")
os.environ["CYCLONEDDS_URI"] = f"file://{CONFIG}"

from cyclonedds.domain import DomainParticipant
from cyclonedds.topic import Topic
from cyclonedds.pub import DataWriter
from cyclonedds.sub import DataReader
from cyclonedds.qos import Qos, Policy

from bumi_control.types import ControlCmd, StatusData, SetMode
from bumi_control import MODE_NAMES

print("创建 participant...")
dp = DomainParticipant()
qos = Qos(Policy.Reliability.Reliable(0))

print("创建 topics...")
mt = Topic(dp, "Control_Mode_Topic", SetMode, qos=qos)
mw = DataWriter(dp, mt)
ct = Topic(dp, "Control_Cmd_Topic", ControlCmd, qos=qos)
cw = DataWriter(dp, ct)
st = Topic(dp, "Robot_Status_Topic", StatusData, qos=qos)
sr = DataReader(dp, st)

print("发送 SetMode(1)...")
sm = SetMode(mode=1)
mw.write(sm)
time.sleep(1.0)

print("等待状态数据 (10s)...")
got = False
for i in range(50):
    samples = sr.take(1) or []
    for s in samples:
        mode = s.workmode
        bat = s.bmsdata.battery_soc
        acc = list(s.imudata.linear_acc)
        print(f"✅ 收到状态! mode={mode} ({MODE_NAMES.get(mode,'?')}) 电池={bat}% accel={[round(a,2) for a in acc]}")
        got = True
        break
    if got:
        break
    time.sleep(0.2)

if not got:
    print("❌ 10秒内未收到状态")
    print("   检查: Bumi 开机? 网线接桥接器? 桥接器网段 192.168.55.x?")

print("=== 完成 ===")
