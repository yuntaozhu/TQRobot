from pathlib import Path
p = Path(r"d:/bumi/bumi/scripts/bumi_server.py")
t = p.read_text(encoding="utf-8")
old = 'window.location.href="/api/log/download";'
new = 'window.location.href="/api/log/download";'
# Wait - need different chars. Wrong has open paren after href
old = "window.location.href(\"/api/log/download\";"
new = "window.location.href=\"/api/log/download\";"
print("count old", t.count(old))
p.write_text(t.replace(old, new), encoding="utf-8")
t2 = p.read_text(encoding="utf-8")
print("count new", t2.count(new))
for i,l in enumerate(t2.splitlines()):
    if "location.href" in l:
        print(i+1, l)
