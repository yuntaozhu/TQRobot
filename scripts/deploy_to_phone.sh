#!/bin/bash
# ============================================================================
# Bumi Voice Robot — Deploy to Phone (Android Termux)
# ============================================================================
#
# Prerequisites:
#   1. ADB installed and in PATH
#   2. Phone connected via USB with USB debugging enabled
#   3. Termux installed on phone (from F-Droid, NOT Play Store)
#   4. Termux: pkg install openssh (for sshd if needed)
#
# Usage:
#   bash scripts/deploy_to_phone.sh
#   bash scripts/deploy_to_phone.sh --full   # Full setup including Termux pkgs
#   bash scripts/deploy_to_phone.sh --dry-run  # Show what would be done
#
# ============================================================================

set -euo pipefail

# ── Configuration ────────────────────────────────────────────────────────

# Termux home directory on Android
TERMUX_HOME="/data/data/com.termux/files/home"
APP_DIR="$TERMUX_HOME/bumi_app"

# Files to deploy
DEPLOY_FILES=(
    "bumi_control/__init__.py"
    "bumi_control/controller.py"
    "bumi_control/types.py"
    "bumi_control/dds.xml"
    "app/__init__.py"
    "app/config.py"
    "app/intent_parser.py"
    "app/audio_android.py"
    "app/voice_robot.py"
    "scripts/gen_dds_config.py"
)

# Python packages to install on phone
PIP_PACKAGES=(
    "cyclonedds"
    "requests"
    "numpy"
)

# ── Colors ───────────────────────────────────────────────────────────────

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

# ── Functions ────────────────────────────────────────────────────────────

log() { echo -e "${GREEN}[DEPLOY]${NC} $1"; }
warn() { echo -e "${YELLOW}[WARN]${NC} $1"; }
err() { echo -e "${RED}[ERROR]${NC} $1"; }

check_adb() {
    if ! command -v adb &>/dev/null; then
        err "ADB not found. Install Android Platform Tools first."
        echo "  Download: https://developer.android.com/studio/releases/platform-tools"
        return 1
    fi

    local devices
    devices=$(adb devices | grep -v "List of" | grep -v "^$" | wc -l)
    if [ "$devices" -eq 0 ]; then
        err "No ADB device detected."
        echo ""
        echo "  Checklist:"
        echo "  1. Phone connected via USB?"
        echo "  2. USB debugging enabled? (Settings > Developer Options)"
        echo "  3. Tap 'Always allow' on the RSA fingerprint prompt on phone"
        echo "  4. Try: adb kill-server && adb start-server && adb devices"
        return 1
    fi
    log "ADB device found"
    return 0
}

check_termux() {
    if ! adb shell "test -d $TERMUX_HOME" 2>/dev/null; then
        warn "Termux home not found at $TERMUX_HOME"
        warn "Install Termux from F-Droid: https://f-droid.org/packages/com.termux/"
        return 1
    fi
    log "Termux detected"
    return 0
}

setup_termux_pkgs() {
    log "Installing Termux packages..."
    adb shell "pkg update -y && pkg upgrade -y" || warn "pkg update failed (non-fatal)"

    local pkgs="python python-pip clang cmake make termux-api"
    adb shell "pkg install -y $pkgs" || warn "pkg install failed (non-fatal)"

    log "Installing Python packages..."
    for pkg in "${PIP_PACKAGES[@]}"; do
        adb shell "pip install $pkg" || warn "pip install $pkg failed"
    done
}

deploy_files() {
    log "Creating app directory: $APP_DIR"
    adb shell "mkdir -p $APP_DIR/bumi_control $APP_DIR/app $APP_DIR/scripts" || true

    local project_root
    project_root="$(cd "$(dirname "$0")/.." && pwd)"

    for file in "${DEPLOY_FILES[@]}"; do
        local src="$project_root/$file"
        local dst="$APP_DIR/$file"

        if [ ! -f "$src" ]; then
            warn "Source file not found: $src (skipping)"
            continue
        fi

        echo "  $file → phone"
        adb push "$src" "$dst" >/dev/null
    done

    log "Deployed ${#DEPLOY_FILES[@]} files to $APP_DIR"
}

gen_phone_dds_config() {
    log "Generating DDS config for phone..."

    # Detect phone's IP on 192.168.55.x subnet
    # First, try to get phone's IP via ADB
    local phone_ip=""
    phone_ip=$(adb shell "ip addr show 2>/dev/null | grep 'inet 192.168.55' | head -1" 2>/dev/null || true)
    if [ -n "$phone_ip" ]; then
        phone_ip=$(echo "$phone_ip" | grep -oP '192\.168\.55\.\d+')
        log "Detected phone IP: $phone_ip"
    else
        phone_ip="192.168.55.100"
        warn "Could not detect phone IP, using default: $phone_ip"
    fi

    # Push config generation script and run
    adb shell "cd $APP_DIR && python scripts/gen_dds_config.py --ip $phone_ip" || warn "DDS config generation failed"
}

verify_deployment() {
    log "Verifying deployment..."
    adb shell "cd $APP_DIR && python -c 'from bumi_control import BumiController; print(\"OK: bumi_control imported\")'" 2>&1 || warn "bumi_control import check failed"
    adb shell "cd $APP_DIR && python -c 'from app.intent_parser import parse_text; r = parse_text(\"往前走\"); print(f\"OK: intent parser → {r.cmd_type.value if r else None}\")'" 2>&1 || warn "intent_parser check failed"
}

show_usage() {
    echo ""
    echo -e "${CYAN}══════════════════════════════════════════════════════${NC}"
    echo -e "${CYAN}  Deployment complete!${NC}"
    echo -e "${CYAN}══════════════════════════════════════════════════════${NC}"
    echo ""
    echo "  On the phone (Termux):"
    echo ""
    echo "    # Navigate to app"
    echo "    cd ~/bumi_app"
    echo ""
    echo "    # Generate DDS config for phone's IP"
    echo "    python scripts/gen_dds_config.py"
    echo ""
    echo "    # Test robot connection"
    echo "    python scripts/test_pipeline.py --test-dds"
    echo ""
    echo "    # Run voice robot"
    echo "    python app/voice_robot.py --mode text"
    echo ""
    echo "    # Or with auto voice VAD"
    echo "    python app/voice_robot.py --mode auto"
    echo ""
}

# ── Main ─────────────────────────────────────────────────────────────────

FULL_SETUP=false
DRY_RUN=false

for arg in "$@"; do
    case $arg in
        --full) FULL_SETUP=true ;;
        --dry-run) DRY_RUN=true ;;
        --help|-h)
            echo "Usage: $0 [--full] [--dry-run]"
            echo "  --full     Full setup including Termux package installation"
            echo "  --dry-run  Show what would be done without doing it"
            exit 0
            ;;
    esac
done

if $DRY_RUN; then
    log "DRY RUN — no changes will be made"
    echo ""
    echo "Would deploy these files:"
    for f in "${DEPLOY_FILES[@]}"; do echo "  $f"; done
    echo ""
    echo "Would push to: $APP_DIR"
    echo "Pip packages: ${PIP_PACKAGES[*]}"
    exit 0
fi

# Check prerequisites
check_adb || exit 1
check_termux || true  # non-fatal; Termux might be in different path

# Full setup
if $FULL_SETUP; then
    setup_termux_pkgs
fi

# Deploy files
deploy_files

# Generate DDS config for phone
gen_phone_dds_config

# Quick verification
verify_deployment

# Show usage
show_usage
