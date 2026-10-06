#!/data/data/com.termux/files/usr/bin/bash
# Clean and setup .bashrc for Bumi auto-start
HOME=/data/data/com.termux/files/home
cat > $HOME/.bashrc << 'RC'
# Bumi App — auto-start on Termux launch
export PATH=$HOME/../usr/bin:$HOME/../usr/bin/applets:$PATH
export LD_LIBRARY_PATH="$HOME/ci/lib:$LD_LIBRARY_PATH"

# Auto-launch Bumi server (silent)
if [ -f $HOME/bumi_app/autostart.sh ]; then
    bash $HOME/bumi_app/autostart.sh
fi

alias b='bash $HOME/bumi_app/autostart.sh'
alias blog='cat $HOME/bumi_app/logs/bumi_*.log | tail -60'
alias bstatus='curl -s http://localhost:9550/s | python3 -m json.tool 2>/dev/null'
RC
echo ".bashrc updated"
cat $HOME/.bashrc
