#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright (C) 2026 Hsin-Hsien Lee
#
# kahlali-build doctor: check this machine once before the first build, so you do not hit problems one at a time.
#
#   ./kahlali-build doctor [PROJECT_DIR] [--json] [--pull-probe] [--offline]
#
# Read-only: installs nothing, changes no setting, accepts no license. The only things it runs are
# `docker version/info/image inspect/volume inspect`, HTTPS HEAD requests (5 s each; none with --offline), and two
# tiny throw-away containers (--rm, --network none) from the official busybox image pinned (by digest) in
# builder/versions.env: one native (free disk space, cache volume mounted read-only), one linux/amd64 (can this
# machine run x86_64?). With a proxy set, a third --rm container checks that containers can reach the proxy.
# doctor downloads nothing without asking: when the busybox copy is not on this machine yet, it asks before pulling
# it (~2 MB, from Docker Hub) in a terminal, and pulls without asking only with --pull-probe. Not pulled (answer no,
# --json or no terminal, --offline): the checks that need it are shown as ! "not checked", the rest still run.
# Once pulled it is kept as kahlali-port-doctor-probe:<version> (+ -amd64 on ARM hosts), so later runs need no pull
# (and do not count against Docker Hub's pull limit). Remove it any time with:
#   docker image rm kahlali-port-doctor-probe:<version> kahlali-port-doctor-probe:<version>-amd64
#
#   --pull-probe   pull the busybox probe image if it is missing, without asking (CI)
#   --offline      no network at all: no HTTPS HEAD requests, no pull (network items are shown as not tested)
#
# Every item is ✓ (fine), ! (reminder: the build can run) or ✗ (the build cannot run), with the reason and the
# fix for your OS (macOS Apple silicon / Intel, Debian / Ubuntu, other Linux, WSL2).
# Fix commands are printed for you to run; doctor never runs them.
#
# Exit code: 0 = ready, 1 = ready with reminders, 2 = not ready (or usage error).
# --json prints one JSON object instead: verdict, exit_code, host, checks[{id, group, status, title, detail, fix}].
#
# Environment (same as kahlali-build): CEL_BUILDER_IMAGE, CEL_BUILDER_CACHE.
# Support/testing only: CEL_DOCTOR_OS=macos-arm64|macos-intel|debian|linux|wsl2 forces the OS family,
# CEL_DOCTOR_ARCH=x86_64|arm64 the host architecture.
set -u
export LC_ALL=C

KIT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSIONS="$KIT/builder/versions.env"
. "$KIT/tools/builder-inputs.sh"
venv() { sed -n "s/^$1=//p" "$VERSIONS" | head -n 1 | tr -d '"'; }
# brand.toml is the single place the product-facing names live (same parsing as kahlali-build).
APP_CONFIG="$(sed -n 's/^[[:space:]]*app_config[[:space:]]*=[[:space:]]*"\([^"]*\)".*/\1/p' "$KIT/brand.toml")"
APP_CONFIG="${APP_CONFIG:-cel-app.toml}"
IMAGE="${CEL_BUILDER_IMAGE:-kahlali-port-builder:0.1}"
CACHE_VOL="${CEL_BUILDER_CACHE:-kahlali-port-cache}"
PROBE="$(venv DOCTOR_PROBE_IMAGE)"
PROBE="${PROBE:-busybox:1.37.0}"
# Kept locally under our own name: native variant, and on non-x86_64 hosts the linux/amd64 variant as -amd64
# (Docker's classic image store holds one platform per reference, so the two need separate tags).
PROBE_TAG="$(venv DOCTOR_PROBE_TAG)"
PROBE_TAG="${PROBE_TAG:-kahlali-port-doctor-probe:1.37.0}"
PROBE_TAG_AMD="$PROBE_TAG-amd64"
BUILD_PY="$(venv BUILD_PYTHON_VERSION)"
COMPILE_SDK="$(venv COMPILE_SDK)"
BUILD_TOOLS="$(venv BUILD_TOOLS)"
AGP="$(venv AGP_VERSION)"
CHAQUOPY="$(venv CHAQUOPY_VERSION)"
GRADLE_VERSION="$(venv GRADLE_VERSION)"
CMDLINE_URL="$(venv CMDLINE_TOOLS_URL)"

# Disk sizes, measured 2026-11-14 on an x86_64 Ubuntu host after the tutorial build:
#   image kahlali-port-builder:0.1 = 906 MB; cache volume = 1254 MB (android-sdk 489, gradle 605, downloads 174).
# NEED = what is still to be downloaded + 1 GB for the build's work tree (inside the container layer).
# Below NEED: ✗. Below NEED + 5 GB (your pip packages, image rebuilds, Docker's own overhead): !.
IMAGE_MB=906
CACHE_MB=1254
WORK_MB=1000
SPARE_MB=5000

JSON=0 PROJ="" PULL=ask OFFLINE=0
for a in "$@"; do
  case "$a" in
    --json) JSON=1 ;;
    --pull-probe) PULL=yes ;;
    --offline) OFFLINE=1 ;;
    -h|--help) sed -n '4,34p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    -*) echo "doctor: unknown option $a (usage: kahlali-build doctor [PROJECT_DIR] [--json] [--pull-probe] [--offline])" >&2; exit 2 ;;
    *) [ -z "$PROJ" ] || { echo "doctor: only one PROJECT_DIR" >&2; exit 2; }; PROJ="$a" ;;
  esac
done

T="$(mktemp -d "${TMPDIR:-/tmp}/kahlali-doctor.XXXXXX")" || exit 2
cleanup() { rm -rf "$T"; }
trap cleanup EXIT
trap 'exit 2' INT TERM

TIMEOUT_BIN="$(command -v timeout 2>/dev/null || command -v gtimeout 2>/dev/null || true)"
# run_t SECS CMD... -> stdout in $T/out, stderr in $T/err, exit status in RC (124 = timed out)
run_t() {
  local secs=$1; shift
  if [ -n "$TIMEOUT_BIN" ]; then
    "$TIMEOUT_BIN" "$secs" "$@" >"$T/out" 2>"$T/err" </dev/null; RC=$?
  else
    "$@" >"$T/out" 2>"$T/err" </dev/null &
    local pid=$!
    ( trap 'exit 0' TERM; n=0
      while [ $n -lt "$secs" ]; do sleep 1 & wait $!; kill -0 $pid 2>/dev/null || exit 0; n=$((n + 1)); done
      kill -TERM $pid 2>/dev/null ) >/dev/null 2>&1 &
    local w=$!
    wait $pid; RC=$?
    kill $w 2>/dev/null
    [ $RC = 143 ] && RC=124
  fi
  return 0
}
lastline() { tr -d '\r' <"$1" | grep -v -e '^[[:space:]]*$' -e "^See '" -e "^Run '" | tail -n 1 | cut -c1-240; }

# ---------------------------------------------------------------- host
HOST_ARCH="$(uname -m)"
case "$HOST_ARCH" in arm64|aarch64) HOST_ARCH=arm64 ;; x86_64|amd64) HOST_ARCH=x86_64 ;; esac
OS_PRETTY=""
if [ -r /etc/os-release ]; then OS_PRETTY="$(. /etc/os-release; echo "${PRETTY_NAME:-${ID:-}}")"; fi
detect_os() {
  case "$(uname -s)" in
    Darwin)
      if [ "$(sysctl -n hw.optional.arm64 2>/dev/null)" = 1 ]; then OS=macos-arm64; HOST_ARCH=arm64; else OS=macos-intel; fi ;;
    Linux)
      local id="" like=""
      [ -r /etc/os-release ] && { id="$(. /etc/os-release; echo "${ID:-}")"; like="$(. /etc/os-release; echo "${ID_LIKE:-}")"; }
      if grep -qi microsoft /proc/sys/kernel/osrelease 2>/dev/null || [ -n "${WSL_DISTRO_NAME:-}" ]; then OS=wsl2
      else
        case " $id $like " in *" debian "*|*" ubuntu "*|*" raspbian "*) OS=debian ;; *) OS=linux ;; esac
      fi ;;
    *) OS=linux ;;
  esac
}
OS=""
detect_os
[ -n "${CEL_DOCTOR_OS:-}" ] && OS="$CEL_DOCTOR_OS"
[ -n "${CEL_DOCTOR_ARCH:-}" ] && HOST_ARCH="$CEL_DOCTOR_ARCH"
case "$OS" in
  macos-arm64) OS_LABEL="macOS (Apple silicon)" ;;
  macos-intel) OS_LABEL="macOS (Intel)" ;;
  debian) OS_LABEL="${OS_PRETTY:-Debian/Ubuntu}" ;;
  wsl2) OS_LABEL="WSL2${OS_PRETTY:+ ($OS_PRETTY)}" ;;
  *) OS="linux"; OS_LABEL="${OS_PRETTY:-Linux}" ;;
esac
PAGESIZE="$(getconf PAGESIZE 2>/dev/null || echo 4096)"

# ---------------------------------------------------------------- recording
NFAIL=0 NWARN=0 JCHECKS="" CUR_GROUP=""
jesc() {
  printf '%s' "$1" | awk 'BEGIN{ORS=""} {gsub(/\\/,"\\\\"); gsub(/"/,"\\\""); gsub(/\t/," "); gsub(/\r/,""); if (NR>1) printf "\\n"; print}'
}
# rec ID GROUP STATUS(ok|warn|fail|skip) TITLE DETAIL [FIX]
rec() {
  local id=$1 grp=$2 st=$3 title=$4 det=$5 fix=${6:-} sym
  case "$st" in fail) NFAIL=$((NFAIL + 1)); sym="✗" ;; warn) NWARN=$((NWARN + 1)); sym="!" ;; ok) sym="✓" ;; *) sym="-" ;; esac
  if [ "$JSON" = 0 ]; then
    [ "$grp" = "$CUR_GROUP" ] || { printf '\n%s\n' "$grp"; CUR_GROUP=$grp; }
    printf '  %s %-22s %s\n' "$sym" "$title" "$det"
    if [ -n "$fix" ] && [ "$st" != ok ]; then
      printf '%s\n' "$fix" | awk 'NR==1{print "      fix: " $0; next} {print "           " $0}'
    fi
  fi
  JCHECKS="${JCHECKS:+$JCHECKS,}{\"id\":\"$id\",\"group\":\"$(jesc "$grp")\",\"status\":\"$st\",\"title\":\"$(jesc "$title")\",\"detail\":\"$(jesc "$det")\",\"fix\":\"$(jesc "$fix")\"}"
}
note() { [ "$JSON" = 1 ] || printf '%s\n' "$1" | awk '{print "      note: " $0}'; }
progress() { [ "$JSON" = 1 ] || [ ! -t 2 ] || printf '  ... %s\n' "$1" >&2; }

# ---------------------------------------------------------------- fix text per OS
fix_install_docker() {
  case "$OS" in
    macos-arm64) echo "Install Docker Desktop for Mac (Apple silicon): https://docs.docker.com/desktop/setup/install/mac-install/
or Colima: brew install colima docker && colima start --vm-type vz --vz-rosetta" ;;
    macos-intel) echo "Install Docker Desktop for Mac (Intel chip): https://docs.docker.com/desktop/setup/install/mac-install/
or Colima: brew install colima docker && colima start" ;;
    debian) echo "sudo apt-get install -y docker.io      (or Docker CE: https://docs.docker.com/engine/install/)
then: sudo usermod -aG docker \$USER  and log out and back in" ;;
    wsl2) echo "Install Docker Desktop for Windows, then Settings > Resources > WSL integration > enable this distro:
https://docs.docker.com/desktop/features/wsl/" ;;
    *) echo "Install Docker Engine with your distribution's packages or https://docs.docker.com/engine/install/" ;;
  esac
}
fix_start_daemon() {
  case "$OS" in
    macos-*)
      case "$DOCKER_CTX" in
        colima) echo "colima start" ;;
        colima-*) echo "colima start -p ${DOCKER_CTX#colima-}" ;;
        orbstack) echo "open -a OrbStack" ;;
        *) echo "open -a Docker      (start Docker Desktop and wait until it says it is running)" ;;
      esac ;;
    wsl2) echo "Start Docker Desktop on Windows; check Settings > Resources > WSL integration is on for this distro." ;;
    *) echo "sudo systemctl start docker      (start at boot: sudo systemctl enable docker)" ;;
  esac
}
fix_docker_perm() {
  case "$OS" in
    macos-*|wsl2) echo "Restart Docker Desktop / your Docker VM; the socket should belong to you (check: ls -l ${DOCKER_SOCK:-/var/run/docker.sock})" ;;
    *) echo "sudo usermod -aG docker \$USER     then log out and back in (or: newgrp docker)
(docker group = root-equivalent; rootless Docker is the alternative: https://docs.docker.com/engine/security/rootless/)" ;;
  esac
}
fix_amd64() {
  case "$OS" in
    macos-arm64)
      case "$DOCKER_CTX" in
        colima*) echo "Colima: start a VM with Rosetta: colima start -p kahlali --vm-type vz --vz-rosetta
or register QEMU inside the VM: docker run --privileged --rm tonistiigi/binfmt --install amd64" ;;
        *) echo "Docker Desktop: Settings > General > 'Use Rosetta for x86_64/amd64 emulation on Apple Silicon' (needs the
Apple Virtualization framework), or leave it off to use the built-in QEMU emulation; then restart Docker Desktop." ;;
      esac ;;
    macos-intel) echo "This Mac is x86_64; the amd64 test should pass natively. Restart Docker Desktop and run doctor again." ;;
    debian) echo "sudo apt-get install -y qemu-user-static        (registers x86_64 emulation, survives reboot)
or, until the next reboot: docker run --privileged --rm tonistiigi/binfmt --install amd64" ;;
    wsl2) echo "Docker Desktop for Windows runs amd64 natively on x86_64 PCs. On Windows on Arm, enable QEMU emulation:
docker run --privileged --rm tonistiigi/binfmt --install amd64" ;;
    *) echo "docker run --privileged --rm tonistiigi/binfmt --install amd64     (until reboot)
or your distribution's qemu-user-static / binfmt package" ;;
  esac
}
fix_disk() {
  case "$OS" in
    macos-*|wsl2)
      case "$DOCKER_CTX" in
        colima*) p=""; [ "$DOCKER_CTX" = colima ] || p=" -p ${DOCKER_CTX#colima-}"
                 echo "Free space in the Colima VM (docker system df shows what Docker uses; review before pruning),
or give the VM a bigger disk: colima stop$p && colima start$p --disk <GB>   (Colima can grow a disk, not shrink it)" ;;
        *) echo "Docker Desktop: Settings > Resources > Advanced > Disk usage limit (raise it), or remove images you
no longer need (review docker system df; docker image prune deletes unused images)." ;;
      esac ;;
    *) local where="Docker's data-root"; [ -n "$DOCKER_ROOT" ] && where="$DOCKER_ROOT"
       echo "Free space on the partition that holds $where (docker system df shows what Docker uses;
review before pruning), or move Docker's data-root to a bigger disk (data-root in /etc/docker/daemon.json)." ;;
  esac
}
fix_buildx() {
  case "$OS" in
    debian) echo "sudo apt-get install -y docker-buildx      (Docker CE users: docker-buildx-plugin)" ;;
    macos-*) echo "brew install docker-buildx  (Docker Desktop ships it already)" ;;
    *) echo "Install the buildx plugin: https://github.com/docker/buildx#installing" ;;
  esac
}
# Colima shares the folders under mounts: in the profile's colima.yaml; with none listed, your home directory.
fix_colima_mount() {   # fix_colima_mount FOLDER
  local p="" prof=default cfg="" c list
  [ "$DOCKER_CTX" = colima ] || { p=" -p ${DOCKER_CTX#colima-}"; prof="${DOCKER_CTX#colima-}"; }
  for c in ${COLIMA_HOME:+"$COLIMA_HOME"} "$HOME/.colima" "${XDG_CONFIG_HOME:-$HOME/.config}/colima"; do
    [ -f "$c/$prof/colima.yaml" ] && { cfg="$c/$prof/colima.yaml"; break; }
  done
  list="$( [ -n "$cfg" ] && awk '/^mounts:/{m=1;next} m&&/^[^ \t#-]/{exit} m&&/^[ \t-]*location:/{sub(/^[ \t-]*location:[ \t]*/,"");print}' "$cfg" )"
  [ -n "$cfg" ] || cfg="~/.colima/$prof/colima.yaml"
  if [ -n "$list" ]; then
    echo "This Colima profile shares only the folders under mounts: in $cfg:"
    printf '%s\n' "$list" | sed 's/^/  /'
    echo "Move the project into one of them (with writable: true), or add this entry to that list:"
  else
    echo "Colima shares your home directory unless mounts: in $cfg lists other folders: move the project under ~,"
    echo "or set (a list replaces the default, so it names your home directory too):"
    echo "mounts:"
    printf '  - location: "~"\n    writable: true\n'
  fi
  printf '  - location: "%s"\n    writable: true\n' "$1"
  echo "then: colima stop$p && colima start$p"
}
fix_tool() {   # fix_tool python3|git|adb|curl
  case "$1:$OS" in
    python3:macos-*) echo "xcode-select --install      (or: brew install python)" ;;
    git:macos-*) echo "xcode-select --install      (or: brew install git)" ;;
    adb:macos-*) echo "brew install --cask android-platform-tools" ;;
    curl:macos-*) echo "curl ships with macOS; check your PATH" ;;
    python3:debian) echo "sudo apt-get install -y python3" ;;
    git:debian|git:wsl2) echo "sudo apt-get install -y git" ;;
    adb:debian) echo "sudo apt-get install -y adb" ;;
    curl:debian|curl:wsl2) echo "sudo apt-get install -y curl" ;;
    python3:wsl2) echo "sudo apt-get install -y python3" ;;
    adb:wsl2) echo "WSL2 does not see USB devices by default: use adb.exe on Windows (Android SDK Platform-Tools),
or attach the device with usbipd-win and: sudo apt-get install -y adb" ;;
    adb:*) echo "Install Android SDK Platform-Tools: https://developer.android.com/tools/releases/platform-tools" ;;
    *) echo "Install $1 with your distribution's package manager" ;;
  esac
}

# ---------------------------------------------------------------- 1. Docker
[ "$JSON" = 1 ] || printf 'kahlali-build doctor: read-only checks (installs nothing, changes nothing, accepts no license)\n'
# Supported build hosts: x86_64 Linux, macOS (Apple silicon emulates amd64 in its Docker VM, Intel is native),
# Windows WSL2. Linux on ARM is not (README, "Supported build hosts").
case "$OS:$HOST_ARCH" in
  debian:arm64|linux:arm64)
    rec host.support "Host" fail "supported build host" "Linux on ARM ($HOST_ARCH${PAGESIZE:+, ${PAGESIZE}-byte pages}) is not supported as a build machine: the builder is linux/amd64 only (Google ships the Linux SDK build tools for x86_64 only) and Gradle/the JVM under qemu-user emulation is not verified" \
"Build on x86_64 Linux, a Mac (Apple silicon or Intel) or Windows with WSL2, then copy the APK over.
(This ARM machine can still run kahlali-port-check and install the APK with adb.)" ;;
  *) rec host.support "Host" ok "supported build host" "$OS_LABEL, $HOST_ARCH" ;;
esac
G_DOCKER="Docker"
DOCKER_OK=0 DOCKER_CTX="" DOCKER_SOCK="" DOCKER_ROOT="" DOCKER_RUNTIME="" DOCKER_VM=0 IMAGE_PRESENT=0 IMAGE_STALE=0
progress "checking Docker"
if ! command -v docker >/dev/null 2>&1; then
  rec docker.cli "$G_DOCKER" fail "docker installed" "docker command not found on PATH" "$(fix_install_docker)"
else
  DOCKER_CTX="$(docker context show 2>/dev/null || true)"
  run_t 20 docker version --format '{{.Client.Version}}|{{.Server.Version}}|{{.Server.Arch}}'
  ver_rc=$RC; ver_out="$(cat "$T/out")"; ver_err="$(tr -d '\r' <"$T/err")"
  client_ver="$(printf '%s' "$ver_out" | cut -d'|' -f1)"
  server_ver="$(printf '%s' "$ver_out" | cut -d'|' -f2)"
  DOCKER_SOCK="$(printf '%s' "$ver_err" | sed -n 's/.*\(unix:\/\/[^ "]*\).*/\1/p' | head -n 1 | sed 's/[.:,]*$//')"
  case "$ver_err" in
    *"could not be found in this WSL"*|*"WSL integration"*)
      rec docker.cli "$G_DOCKER" fail "docker installed" "the docker command here is Docker Desktop's stub: WSL integration is off for this distro" "$(fix_install_docker)" ;;
    *)
      rec docker.cli "$G_DOCKER" ok "docker installed" "Docker CLI ${client_ver:-?} ($(command -v docker))${DOCKER_CTX:+, context $DOCKER_CTX}"
      if [ "$ver_rc" = 0 ] && [ -n "$server_ver" ]; then
        DOCKER_OK=1
        rec docker.daemon "$G_DOCKER" ok "daemon running" "Docker Engine $server_ver"
        rec docker.access "$G_DOCKER" ok "usable without sudo" "user $(id -un 2>/dev/null || echo ?) can talk to the daemon"
      else
        case "$ver_err" in
          *"ermission denied"*)
            if command -v systemctl >/dev/null 2>&1 && [ "$(systemctl is-active docker 2>/dev/null)" = active ]; then
              rec docker.daemon "$G_DOCKER" ok "daemon running" "systemd: docker.service is active"
            else
              rec docker.daemon "$G_DOCKER" skip "daemon running" "cannot tell: no access to the socket (see next line)"
            fi
            rec docker.access "$G_DOCKER" fail "usable without sudo" "permission denied on ${DOCKER_SOCK:-the Docker socket} for user $(id -un 2>/dev/null || echo ?)" "$(fix_docker_perm)" ;;
          *)
            if [ "$ver_rc" = 124 ]; then why="the daemon did not answer within 20 s"
            else why="$(printf '%s\n' "$ver_err" | grep -v '^[[:space:]]*$' | tail -n 1 | cut -c1-200)"; why="${why:-docker version failed (exit $ver_rc)}"; fi
            rec docker.daemon "$G_DOCKER" fail "daemon running" "$why" "$(fix_start_daemon)"
            rec docker.access "$G_DOCKER" skip "usable without sudo" "needs a running daemon" ;;
        esac
      fi ;;
  esac
fi

if [ "$DOCKER_OK" = 1 ]; then
  run_t 20 docker info --format '{{.DockerRootDir}}|{{.OperatingSystem}}|{{.Architecture}}|{{.HTTPProxy}}|{{.HTTPSProxy}}|{{.MemTotal}}|{{.NCPU}}'
  info="$(cat "$T/out")"
  DOCKER_ROOT="$(printf '%s' "$info" | cut -d'|' -f1)"
  docker_os="$(printf '%s' "$info" | cut -d'|' -f2)"
  DAEMON_ARCH="$(printf '%s' "$info" | cut -d'|' -f3)"
  DAEMON_PROXY="$(printf '%s' "$info" | cut -d'|' -f4-5 | tr '|' ' ' | sed 's/^ *//; s/ *$//')"
  DAEMON_MEM="$(printf '%s' "$info" | cut -d'|' -f6)"; DAEMON_CPU="$(printf '%s' "$info" | cut -d'|' -f7)"
  case "$docker_os $DOCKER_CTX" in
    *"Docker Desktop"*) DOCKER_RUNTIME="Docker Desktop"; DOCKER_VM=1 ;;
    *OrbStack*|*orbstack*) DOCKER_RUNTIME="OrbStack"; DOCKER_VM=1 ;;
    *colima*) DOCKER_RUNTIME="Colima"; DOCKER_VM=1 ;;
    *) DOCKER_RUNTIME="Docker Engine${docker_os:+ on $docker_os}"; case "$OS" in macos-*|wsl2) DOCKER_VM=1 ;; esac ;;
  esac
  # Gradle runs with -Xmx2048m plus d8/Chaquopy/pip next to it: under ~4 GB the build gets OOM-killed.
  case "$DAEMON_MEM" in ''|*[!0-9]*) ;; *)
    mem_mb=$((DAEMON_MEM / 1000000))
    if [ "$mem_mb" -lt 3800 ]; then
      case "$DOCKER_CTX" in
        colima*) p=""; [ "$DOCKER_CTX" = colima ] || p=" -p ${DOCKER_CTX#colima-}"
                 mfix="colima stop$p && colima start$p --memory 6     (Colima's default VM has 2 GiB)" ;;
        *) case "$OS" in
             macos-*|wsl2) mfix="Docker Desktop: Settings > Resources > Memory: 6 GB or more (WSL2: memory= in %UserProfile%\\.wslconfig)" ;;
             *) mfix="Add RAM/swap, or build on a machine with at least 4 GB free for Docker" ;;
           esac ;;
      esac
      rec docker.memory "$G_DOCKER" warn "memory" "$(awk -v m="$mem_mb" 'BEGIN{printf "%.1f GB", m/1000}') available to Docker${DAEMON_CPU:+, $DAEMON_CPU CPUs}: the Gradle build needs about 4 GB and may be killed" "$mfix"
    else
      rec docker.memory "$G_DOCKER" ok "memory" "$(awk -v m="$mem_mb" 'BEGIN{printf "%.1f GB", m/1000}') available to Docker${DAEMON_CPU:+, $DAEMON_CPU CPUs}"
    fi ;;
  esac
  docker image inspect "$IMAGE" >/dev/null 2>&1 && IMAGE_PRESENT=1
  if [ "$IMAGE_PRESENT" = 1 ]; then
    case "$(builder_image_state "$IMAGE" "$(builder_inputs_id "$KIT")")" in other|unlabelled) IMAGE_STALE=1 ;; esac
  fi
  if [ "$IMAGE_PRESENT$IMAGE_STALE" = 10 ]; then
    rec docker.image "$G_DOCKER" ok "builder image" "$IMAGE is built"
    rec docker.buildx "$G_DOCKER" skip "buildx" "not needed: the image is already built"
  else
    if [ "$IMAGE_STALE" = 1 ]; then
      rec docker.image "$G_DOCKER" ok "builder image" "$IMAGE was not built from this kit's current files: the next kahlali-build rebuilds it (offline: kahlali-build --keep-image)"
    else
      rec docker.image "$G_DOCKER" ok "builder image" "$IMAGE not built yet: the first kahlali-build builds it (~${IMAGE_MB} MB, a few minutes; much longer under emulation)"
    fi
    if docker buildx version >/dev/null 2>&1; then
      rec docker.buildx "$G_DOCKER" ok "buildx" "$(docker buildx version 2>/dev/null | head -n 1 | cut -c1-80)"
    else
      rec docker.buildx "$G_DOCKER" warn "buildx" "docker buildx not found: the image is built with Docker's legacy builder (deprecated, slower)" "$(fix_buildx)"
    fi
  fi
fi

# ---------------------------------------------------------------- probe containers (results used by 2, 3, 5)
G_AMD="linux/amd64 (the builder is x86_64)"
G_DISK="Disk"
G_NET="Network (HTTPS HEAD, 5 s each, from this host)"
G_LIC="Android SDK licenses"
G_TOOLS="Optional tools"
G_PROJ="Project"
ROOT_FREE_KB="" VOL_FREE_KB="" CACHE_KB="" VOL_EXISTS=0 PROBE_OK=0 PROBE_WHY="" PROBE_NOPULL=0
HAS_LICENSE=0 HAS_SDKMANAGER=0 HAS_GRADLE=0 HAS_PLATFORM=0 HAS_BT=0
AMD_OK=0 AMD_WHY="" AMD_KIND=""
PROBE_SCRIPT='uname -m; echo ROOT $(df -Pk / | tail -n 1); if [ -d /x ]; then echo VOL $(df -Pk /x | tail -n 1); echo DU $(du -sk /x 2>/dev/null | tail -n 1); for f in "$@"; do [ -e "/x/$f" ] && echo HAS "$f"; done; fi; exit 0'
classify_run_err() {   # stderr file -> kind|text
  local e; e="$(tr -d '\r' <"$1")"
  case "$e" in
    *"exec format error"*) echo "noexec|the kernel cannot run x86_64 binaries (exec format error): no amd64 emulation registered" ;;
    *"cannot overwrite digest"*|*"does not match the specified platform"*)
      echo "conflict|your local $PROBE is the native variant and this Docker keeps one platform per image; doctor does not replace it (docker image rm it to let doctor test)" ;;
    *"no matching manifest"*) echo "manifest|$(lastline "$1")" ;;
    *"toomanyrequests"*|*"rate limit"*) echo "pull|Docker Hub rate limit while pulling $PROBE" ;;
    *"dial tcp"*|*"no such host"*|*"lookup "*|*"TLS handshake"*|*"timeout"*|*"i/o timeout"*|*"connection refused"*|*"network is unreachable"*|*"failed to resolve"*|*"proxyconnect"*)
      echo "pull|could not pull $PROBE from Docker Hub (network): $(lastline "$1")" ;;
    nopull) echo "nopull|the test image ${PROBE%%@*} is not on this machine and doctor did not download it" ;;
    *) echo "other|$(lastline "$1")" ;;
  esac
}
PULL_FIX="./kahlali-build doctor --pull-probe ${PROJ:+$PROJ }  (pulls the official ${PROBE%%@*} once: ~2 MB, pinned by digest, from Docker Hub)"
# may_pull: may doctor pull $PROBE now? --pull-probe: yes; --offline: no; else ask once, in a terminal only.
may_pull() {
  [ "$OFFLINE" = 1 ] && PULL=no
  case "$PULL" in yes) return 0 ;; no) return 1 ;; esac
  PULL=no
  if [ "$JSON" = 0 ] && [ -t 0 ] && [ -t 2 ]; then
    printf '\n  doctor needs a tiny test image for some checks (disk space, cache volume, x86_64 emulation):\n  the official %s (~2 MB, pinned by digest%s), from Docker Hub, kept as %s.\n  Pull it now? [y/N] ' \
      "${PROBE%%@*}" "$([ "$HOST_ARCH" = x86_64 ] || echo '; also its linux/amd64 variant on this ARM host')" "$PROBE_TAG" >&2
    ans=""; read -r ans || ans=""
    case "$ans" in y|Y|yes|YES|Yes) PULL=yes ;; esac
  fi
  [ "$PULL" = yes ]
}
# ensure_probe TAG [PLATFORM]: make sure our kept copy exists (pull $PROBE by digest once, tag it, drop the
# busybox@digest name again if doctor created it). RC=0 ok; else stderr in $T/err.
PROBE_REF_AT_START=0 PROBE_PULLS=""
ensure_probe() {
  local tag=$1 plat=${2:-}
  RC=0
  docker image inspect "$tag" >/dev/null 2>&1 && return 0
  if ! may_pull; then RC=1; echo nopull >"$T/err"; return 0; fi
  progress "pulling $PROBE${plat:+ ($plat)} once (~2 MB), kept as $tag"
  run_t 120 docker pull -q ${plat:+--platform "$plat"} "$PROBE"
  [ "$RC" = 0 ] || return 0
  docker tag "$PROBE" "$tag" >"$T/out" 2>"$T/err" || { RC=1; return 0; }
  PROBE_PULLS="${PROBE_PULLS:+$PROBE_PULLS }$tag"
  # Drop the busybox@sha256 name doctor just created (the image stays under $tag). Classic store: this also lets the
  # next pull of the other platform through ("cannot overwrite digest" otherwise). A copy you had before stays.
  [ "$PROBE_REF_AT_START" = 1 ] || docker image rm "$PROBE" >/dev/null 2>&1
  return 0
}
if [ "$DOCKER_OK" = 1 ]; then
  docker image inspect "$PROBE" >/dev/null 2>&1 && PROBE_REF_AT_START=1
  if docker volume inspect "$CACHE_VOL" >/dev/null 2>&1; then VOL_EXISTS=1; fi
  ensure_probe "$PROBE_TAG"
  if [ "$RC" = 0 ]; then
    progress "running a throw-away busybox container (native)"
    mnt=()
    [ "$VOL_EXISTS" = 1 ] && mnt=(-v "$CACHE_VOL:/x:ro")
    run_t 120 docker run --rm --network none ${mnt[@]+"${mnt[@]}"} "$PROBE_TAG" sh -c "$PROBE_SCRIPT" probe \
      android-sdk/licenses/android-sdk-license android-sdk/cmdline-tools/latest/bin/sdkmanager \
      "android-sdk/platforms/android-$COMPILE_SDK" "android-sdk/build-tools/$BUILD_TOOLS" gradle/caches
  fi
  if [ "$RC" = 0 ] && grep -q '^ROOT ' "$T/out"; then
    PROBE_OK=1
    native_arch="$(head -n 1 "$T/out")"
    ROOT_FREE_KB="$(awk '$1=="ROOT"{print $5}' "$T/out")"
    VOL_FREE_KB="$(awk '$1=="VOL"{print $5}' "$T/out")"
    CACHE_KB="$(awk '$1=="DU"{print $2}' "$T/out")"
    grep -q '^HAS android-sdk/licenses/android-sdk-license$' "$T/out" && HAS_LICENSE=1
    grep -q '^HAS android-sdk/cmdline-tools/latest/bin/sdkmanager$' "$T/out" && HAS_SDKMANAGER=1
    grep -q "^HAS android-sdk/platforms/" "$T/out" && HAS_PLATFORM=1
    grep -q "^HAS android-sdk/build-tools/" "$T/out" && HAS_BT=1
    grep -q '^HAS gradle/caches$' "$T/out" && HAS_GRADLE=1
    if [ "$native_arch" = x86_64 ]; then AMD_OK=1; AMD_KIND=native; fi
  else
    if [ "$RC" = 124 ]; then PROBE_WHY="test container did not finish within 120 s"
    else PROBE_WHY="$(classify_run_err "$T/err" | cut -d'|' -f2-)"; PROBE_WHY="${PROBE_WHY:-docker run failed (exit $RC)}"; fi
    [ "$(cat "$T/err" 2>/dev/null)" = nopull ] && PROBE_NOPULL=1
  fi
  if [ "$AMD_OK" = 0 ] && [ "$PROBE_OK" = 0 ] && [ "$DAEMON_ARCH" = x86_64 ]; then
    AMD_OK=1; AMD_KIND=native               # no test container (not pulled): Docker itself runs on x86_64
  fi
  if [ "$AMD_OK" = 0 ]; then
    ensure_probe "$PROBE_TAG_AMD" linux/amd64
    if [ "$RC" = 0 ]; then
      progress "running a throw-away busybox container (linux/amd64)"
      run_t 180 docker run --rm --network none --platform linux/amd64 "$PROBE_TAG_AMD" uname -m
    fi
    got="$(head -n 1 "$T/out" | tr -d '\r')"
    if [ "$RC" = 0 ] && [ "$got" = x86_64 ]; then AMD_OK=1; AMD_KIND=emulated
    elif [ "$RC" = 124 ]; then AMD_KIND=other; AMD_WHY="the amd64 test container did not finish within 180 s"
    elif [ "$RC" = 0 ]; then AMD_KIND=other; AMD_WHY="the amd64 test container reported '$got', not x86_64"
    else c="$(classify_run_err "$T/err")"; AMD_KIND="${c%%|*}"; AMD_WHY="${c#*|}"; [ -n "$AMD_WHY" ] || AMD_WHY="docker run failed (exit $RC)"; fi
  fi
fi

# ---------------------------------------------------------------- 2. amd64
if [ "$DOCKER_OK" = 0 ]; then
  rec amd64.run "$G_AMD" skip "runs amd64 containers" "needs a working Docker"
elif [ "$AMD_OK" = 1 ] && [ "$AMD_KIND" = native ]; then
  rec amd64.run "$G_AMD" ok "runs amd64 containers" "native x86_64 (Docker reports ${DAEMON_ARCH:-x86_64})"
elif [ "$AMD_OK" = 1 ]; then
  if [ "$HOST_ARCH" = arm64 ] && [ "$PAGESIZE" != 4096 ] && [ "$DOCKER_VM" = 0 ]; then
    rec amd64.run "$G_AMD" warn "runs amd64 containers" "emulated on a ${PAGESIZE}-byte-page kernel: busybox runs, but Java/Gradle under x86_64 emulation on non-4K pages is not verified" \
      "If the build crashes in the JVM: boot a 4K-page kernel or build on an x86_64 machine."
  else
    rec amd64.run "$G_AMD" ok "runs amd64 containers" "emulated x86_64 on this ${HOST_ARCH} host (${DOCKER_RUNTIME})"
  fi
  note "Emulation is slower: expect the first image build and each APK build to take several times longer than on x86_64."
elif [ "$AMD_KIND" = pull ] || [ "$AMD_KIND" = conflict ] || [ "$AMD_KIND" = nopull ]; then
  if [ "$AMD_KIND" = pull ]; then f="Check the network section below; doctor needs to pull $PROBE once (about 2 MB)."
  elif [ "$AMD_KIND" = nopull ]; then f="$PULL_FIX"
  else f="docker image rm $PROBE   (then run doctor again)"; fi
  rec amd64.run "$G_AMD" warn "runs amd64 containers" "not verified: $AMD_WHY" "$f"
else
  rec amd64.run "$G_AMD" fail "runs amd64 containers" "$AMD_WHY" "$(fix_amd64)"
  [ "$HOST_ARCH" = arm64 ] && note "Emulation is slower: builds will take several times longer than on x86_64."
  if [ "$HOST_ARCH" = arm64 ] && [ "$PAGESIZE" != 4096 ] && [ "$DOCKER_VM" = 0 ]; then
    note "This kernel uses ${PAGESIZE}-byte pages; Java/Gradle under x86_64 emulation on non-4K pages is not verified."
  fi
fi

[ -n "$PROBE_PULLS" ] && note "Pulled $PROBE once and kept it as $PROBE_PULLS for the next runs (remove: docker image rm $PROBE_PULLS)."

# ---------------------------------------------------------------- 3. Disk
mb() { echo $(( ${1:-0} * 1024 / 1000000 )); }     # KiB (df -k, du -k) -> MB, the unit Docker reports sizes in
gb() { awk -v m="$1" 'BEGIN{printf "%.1f GB", m/1000}'; }
if [ "$DOCKER_OK" = 0 ]; then
  rec disk.free "$G_DISK" skip "free space" "needs a working Docker"
  rec disk.cache "$G_DISK" skip "cache volume" "needs a working Docker"
else
  free_kb="$ROOT_FREE_KB" where="inside Docker (data-root ${DOCKER_ROOT:-?}, seen from a container)"
  if [ -n "$VOL_FREE_KB" ] && [ "$VOL_FREE_KB" -lt "${free_kb:-0}" ] 2>/dev/null; then free_kb="$VOL_FREE_KB"; fi
  if [ -z "$free_kb" ] && [ "$DOCKER_VM" = 0 ] && [ -n "$DOCKER_ROOT" ]; then
    free_kb="$(df -Pk "$DOCKER_ROOT" 2>/dev/null | tail -n 1 | awk '{print $4}')"; where="on the partition of $DOCKER_ROOT"
  fi
  cache_mb=0; [ -n "$CACHE_KB" ] && cache_mb="$(mb "$CACHE_KB")"
  need=$WORK_MB
  [ "$IMAGE_PRESENT" = 1 ] || need=$((need + IMAGE_MB))
  [ "$cache_mb" -lt "$CACHE_MB" ] && need=$((need + CACHE_MB - cache_mb))
  if [ -z "$free_kb" ]; then
    rec disk.free "$G_DISK" warn "free space" "could not measure (${PROBE_WHY:-no probe}); need about $(gb $((need + SPARE_MB)))" \
      "$([ "$PROBE_NOPULL" = 1 ] && echo "To measure it: $PULL_FIX" || fix_disk)"
  else
    free_mb="$(mb "$free_kb")"
    if [ "$free_mb" -lt "$need" ]; then
      rec disk.free "$G_DISK" fail "free space" "$(gb "$free_mb") free $where; this build needs at least $(gb "$need")" "$(fix_disk)"
    elif [ "$free_mb" -lt $((need + SPARE_MB)) ]; then
      rec disk.free "$G_DISK" warn "free space" "$(gb "$free_mb") free $where; enough for now (needs $(gb "$need")), but under $(gb $((need + SPARE_MB))) recommended" "$(fix_disk)"
    else
      rec disk.free "$G_DISK" ok "free space" "$(gb "$free_mb") free $where; needs $(gb "$need")"
    fi
  fi
  if [ "$VOL_EXISTS" = 0 ]; then
    rec disk.cache "$G_DISK" ok "cache volume" "$CACHE_VOL not created yet (the first build fills it: ~$(gb "$CACHE_MB"))"
  elif [ -n "$CACHE_KB" ]; then
    parts=""; [ "$HAS_SDKMANAGER" = 1 ] && parts="sdk tools"; [ "$HAS_PLATFORM$HAS_BT" = 11 ] && parts="$parts, android-$COMPILE_SDK + build-tools $BUILD_TOOLS"
    [ "$HAS_GRADLE" = 1 ] && parts="$parts, gradle cache"
    rec disk.cache "$G_DISK" ok "cache volume" "$CACHE_VOL uses $(gb "$cache_mb")${parts:+ (${parts#, })}"
  else
    rec disk.cache "$G_DISK" warn "cache volume" "$CACHE_VOL exists but could not be read: ${PROBE_WHY:-unknown}" \
      "$([ "$PROBE_NOPULL" = 1 ] && echo "$PULL_FIX")"
  fi
fi

# ---------------------------------------------------------------- 4. Network
[ "$OFFLINE" = 1 ] || progress "testing HTTPS endpoints"
# id|url|label|required-when (sdk = no SDK in cache, gradle = no Gradle cache, image = builder not built, never)
ENDPOINTS="google-sdk|$CMDLINE_URL|Android SDK|sdk
google-maven|https://dl.google.com/dl/android/maven2/com/android/tools/build/gradle/$AGP/gradle-$AGP.pom|Google Maven|gradle
maven-central|https://repo1.maven.org/maven2/com/chaquo/python/com.chaquo.python.gradle.plugin/$CHAQUOPY/com.chaquo.python.gradle.plugin-$CHAQUOPY.pom|Maven Central|gradle
gradle-plugins|https://plugins.gradle.org/m2/|Gradle Plugin Portal|never
chaquopy-pypi|https://chaquo.com/pypi-13.1/|Chaquopy packages|never
pypi|https://pypi.org/simple/|PyPI|never
pypi-files|https://files.pythonhosted.org/|PyPI downloads|never"
if [ "$IMAGE_PRESENT" = 0 ] || [ "$IMAGE_STALE" = 1 ]; then
  ENDPOINTS="$ENDPOINTS
docker-hub|https://registry-1.docker.io/v2/|Docker Hub|image
ubuntu-archive|https://archive.ubuntu.com/ubuntu/|Ubuntu archive|image
gradle-dist|https://services.gradle.org/distributions/gradle-$GRADLE_VERSION-bin.zip|Gradle download|image"
fi
# Proxy: kahlali-build passes HTTP(S)_PROXY / NO_PROXY (either case) to docker build (build args) and docker run (env);
# inside, they become Gradle systemProp.*, sdkmanager --proxy, and pip/Chaquopy env. Credentials are never printed.
mask() { printf '%s' "$1" | sed 's#//[^/@]*@#//***@#'; }
pval() { eval "printf '%s' \"\${$1:-\${$2:-}}\""; }
P_HTTPS="$(pval HTTPS_PROXY https_proxy)"; P_HTTP="$(pval HTTP_PROXY http_proxy)"; P_NO="$(pval NO_PROXY no_proxy)"
P_ANY="${P_HTTPS:-$P_HTTP}"
if [ -n "$P_ANY" ] && [ "$OFFLINE" = 0 ]; then
  pshow="${P_HTTPS:+HTTPS_PROXY=$(mask "$P_HTTPS") }${P_HTTP:+HTTP_PROXY=$(mask "$P_HTTP") }${P_NO:+NO_PROXY=$P_NO}"
  pshow="${pshow% }"
  phostport="$(printf '%s' "$P_ANY" | sed 's#^[A-Za-z]*://##; s#^[^@/]*@##; s#/.*$##')"
  phost="${phostport%:*}"; phost="${phost#[}"; phost="${phost%]}"
  # 1) host side, HTTPS through the proxy explicitly (not subject to NO_PROXY)
  hst="" cst="" pfix=""
  if command -v curl >/dev/null 2>&1; then
    code="$(curl -sS -I -o /dev/null --max-time 8 -x "$P_ANY" -w '%{http_code}' "$CMDLINE_URL" 2>"$T/px.err")"; crc=$?
    if [ "$crc" = 0 ] && [ "$code" != 000 ]; then hst=ok
    else hst="curl exit $crc$(grep -q 407 "$T/px.err" && echo ', HTTP 407: proxy wants credentials')"; fi
  else hst=untested; fi
  # 2) container side: can a container (default Docker network) reach the proxy? plain-HTTP request through it.
  if [ "$DOCKER_OK" = 1 ] && [ "$PROBE_OK" = 1 ]; then
    ( export http_proxy="${P_HTTP:-$P_ANY}"
      run_t 30 docker run --rm -e http_proxy "$PROBE_TAG" wget -q -O /dev/null http://connectivitycheck.gstatic.com/generate_204
      echo "$RC" >"$T/pxc.rc" )
    crc="$(cat "$T/pxc.rc" 2>/dev/null)"; cerr="$(tr -d '\r' <"$T/err" | sed 's#//[^/@]*@#//***@#g' | tail -n 1 | cut -c1-160)"
    if [ "$crc" = 0 ]; then cst=ok
    else
      case "$cerr" in
        *"407"*) cst="the proxy answered HTTP 407 (wants a user name/password)"
                 pfix="Put the credentials in the proxy URL: http://USER:PASSWORD@$phostport  (doctor and kahlali-build never print them)" ;;
        *"HTTP/"*|*"server returned error"*) cst=reached ;;
        *) cst="a container cannot reach the proxy $phostport (${cerr:-exit $crc})"
           case "$phost" in
             localhost|127.*|::1) pfix="127.0.0.1/localhost inside a container is the container itself. Use an address containers can reach:
the host's LAN IP$(case "$OS" in (macos-*|wsl2) echo ", or host.docker.internal" ;; esac) (e.g. HTTPS_PROXY=http://<host-ip>:${phostport##*:}); the proxy must accept connections from Docker's network." ;;
             *) pfix="Check that $phostport is reachable from Docker's network (firewall, proxy ACL allowing Docker's subnet)." ;;
           esac ;;
      esac
    fi
  else cst=untested; fi
  pdet="$pshow; host HTTPS via proxy: $([ "$hst" = ok ] && echo works || echo "$hst"); container via proxy: $(case "$cst" in (ok) echo works ;; (reached) echo "proxy reached (it refused the test URL)" ;; (*) echo "$cst" ;; esac)"
  if [ "$hst" = ok ] && [ "$cst" = ok ]; then
    rec net.proxy "$G_NET" ok "proxy" "$pdet; kahlali-build passes it to the build (Gradle, sdkmanager, pip)"
  elif [ "$hst" = ok ] && { [ "$cst" = reached ] || [ "$cst" = untested ]; }; then
    rec net.proxy "$G_NET" warn "proxy" "$pdet" "${pfix:-Check that the proxy allows dl.google.com, Maven and PyPI for this machine.}"
  else
    [ -n "$pfix" ] || pfix="Check the proxy address/port and that it allows HTTPS CONNECT. Test: curl -I -x <proxy> $CMDLINE_URL"
    rec net.proxy "$G_NET" fail "proxy" "$pdet" "$pfix"
  fi
fi
[ -n "${DAEMON_PROXY:-}" ] && note "Docker daemon proxy (used for pulls): $(printf "%s" "$DAEMON_PROXY" | sed "s#//[^/@ ]*@#//***@#g")"
if [ "$OFFLINE" = 1 ]; then
  if [ "$HAS_SDKMANAGER$HAS_GRADLE$IMAGE_PRESENT$IMAGE_STALE" = 1110 ]; then
    rec net.offline "$G_NET" skip "network" "not tested (--offline); the image and the caches are here, so a build needs it only for new components"
  else
    rec net.offline "$G_NET" warn "network" "not tested (--offline)${P_ANY:+, the proxy neither}; the first build downloads the Android SDK, Gradle plugins and Python packages" \
      "Run doctor without --offline to test the hosts the build needs (README, Requirements)."
  fi
elif ! command -v curl >/dev/null 2>&1; then
  rec net.curl "$G_NET" warn "curl" "curl not found: network not tested" "$(fix_tool curl)"
else
  i=0; pids=""
  while IFS='|' read -r id url label when; do
    [ -n "$id" ] || continue
    i=$((i + 1))
    ( code="$(curl -sS -I -o /dev/null --max-time 5 -w '%{http_code}' "$url" 2>"$T/net$i.err")"; echo "$?|$code" >"$T/net$i" ) &
    pids="$pids $!"
  done <<EOF
$ENDPOINTS
EOF
  for p in $pids; do wait "$p" 2>/dev/null; done
  i=0
  while IFS='|' read -r id url label when; do
    [ -n "$id" ] || continue
    i=$((i + 1))
    r="$(cat "$T/net$i" 2>/dev/null)"; crc="${r%%|*}"; code="${r#*|}"
    host="$(printf '%s' "$url" | sed 's#^https*://\([^/]*\).*#\1#')"
    case "$id" in
      google-sdk) what="SDK command-line tools" ;; google-maven) what="AGP $AGP" ;;
      maven-central) what="Chaquopy $CHAQUOPY plugin" ;; gradle-plugins) what="plugin fallback" ;;
      chaquopy-pypi) what="prebuilt native wheels" ;; pypi|pypi-files) what="pure-Python packages" ;;
      docker-hub) what="ubuntu base image" ;; ubuntu-archive) what="JDK + Python packages" ;;
      gradle-dist) what="Gradle $GRADLE_VERSION" ;; *) what="" ;;
    esac
    needed=0
    case "$when" in
      sdk) [ "$HAS_SDKMANAGER" = 1 ] || needed=1 ;;
      gradle) [ "$HAS_GRADLE" = 1 ] || needed=1 ;;
      image) [ "$IMAGE_PRESENT" = 1 ] || needed=1 ;;
    esac
    if [ "$crc" = 0 ] && [ -n "$code" ] && [ "$code" != 000 ]; then
      case "$id:$code" in
        google-sdk:404|google-maven:404|maven-central:404|gradle-dist:404)
          rec "net.$id" "$G_NET" warn "$label" "$host reachable, but the pinned file is gone (HTTP 404): $url" "builder/versions.env pins a version the server no longer has; update the kit." ;;
        *) rec "net.$id" "$G_NET" ok "$label" "$host (HTTP $code)${what:+: $what}" ;;
      esac
    else
      case "$crc" in
        5|6) why="cannot resolve the name" ;; 7) why="connection refused or no route" ;; 28) why="no answer within 5 s" ;;
        35|51|53|58|59|60|77|83|90|91) why="TLS/certificate problem (a proxy or firewall inspecting HTTPS?)" ;;
        56) why="connection reset (proxy/firewall?)" ;; *) why="curl exit $crc" ;;
      esac
      fixn="Allow HTTPS to $host (firewall / proxy), or set HTTPS_PROXY. Check: curl -I $url"
      if [ "$needed" = 1 ]; then
        case "$when" in
          sdk) rec "net.$id" "$G_NET" fail "$label" "$host: $why; needed once to download the Android SDK" "$fixn" ;;
          gradle) rec "net.$id" "$G_NET" fail "$label" "$host: $why; needed for the first build (Gradle plugins)" "$fixn" ;;
          image) rec "net.$id" "$G_NET" fail "$label" "$host: $why; needed to build the builder image" "$fixn" ;;
        esac
      else
        case "$when" in
          never) extra="needed only if your requirements.txt lists packages" ;;
          image) extra="needed to rebuild the builder image unless Docker's build cache still has that layer; without it: kahlali-build --keep-image" ;;
          *) extra="already in the cache, but new components would need it" ;;
        esac
        case "$id" in gradle-plugins) extra="fallback plugin repository" ;; esac
        rec "net.$id" "$G_NET" warn "$label" "$host: $why ($extra)" "$fixn"
      fi
    fi
  done <<EOF
$ENDPOINTS
EOF
fi

# ---------------------------------------------------------------- 5. SDK licenses
LIC_FIX="Run once, in a terminal, and answer Google's license prompts yourself:
./kahlali-build --accept-android-sdk-licenses <your-project>"
if [ "$DOCKER_OK" = 0 ]; then
  rec licenses.sdk "$G_LIC" skip "accepted in cache" "needs a working Docker"
elif [ "$VOL_EXISTS" = 0 ]; then
  rec licenses.sdk "$G_LIC" warn "accepted in cache" "not yet: the cache volume $CACHE_VOL does not exist (first run)" "$LIC_FIX"
elif [ "$PROBE_OK" = 0 ]; then
  rec licenses.sdk "$G_LIC" warn "accepted in cache" "could not look into $CACHE_VOL: $PROBE_WHY" \
    "$([ "$PROBE_NOPULL" = 1 ] && echo "To check: $PULL_FIX"; echo "$LIC_FIX")"
elif [ "$HAS_LICENSE" = 1 ]; then
  rec licenses.sdk "$G_LIC" ok "accepted in cache" "android-sdk-license acceptance record found in $CACHE_VOL (accepted earlier by you)"
else
  rec licenses.sdk "$G_LIC" warn "accepted in cache" "no acceptance record in $CACHE_VOL" "$LIC_FIX"
fi

# ---------------------------------------------------------------- 6. optional tools
PY_OK=0
if command -v python3 >/dev/null 2>&1; then
  pyv="$(python3 -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])' 2>/dev/null)"
  if python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' 2>/dev/null; then
    PY_OK=1; rec tools.python3 "$G_TOOLS" ok "python3 >= 3.8" "Python ${pyv} (for kahlali-port-check)"
  else
    rec tools.python3 "$G_TOOLS" warn "python3 >= 3.8" "Python ${pyv:-?} is too old for kahlali-port-check" "$(fix_tool python3)"
  fi
else
  rec tools.python3 "$G_TOOLS" warn "python3 >= 3.8" "python3 not found: kahlali-port-check will not run (building does not need it)" "$(fix_tool python3)"
fi
if command -v git >/dev/null 2>&1; then rec tools.git "$G_TOOLS" ok "git" "$(git --version 2>/dev/null | head -n 1)"
else rec tools.git "$G_TOOLS" warn "git" "git not found (handy for versioning your project; not needed to build)" "$(fix_tool git)"; fi
if command -v adb >/dev/null 2>&1; then rec tools.adb "$G_TOOLS" ok "adb" "$(adb version 2>/dev/null | head -n 1)"
else rec tools.adb "$G_TOOLS" warn "adb" "adb not found (to install the APK over USB/network; the web console upload works without it)" "$(fix_tool adb)"; fi

# ---------------------------------------------------------------- 7. project
if [ -n "$PROJ" ]; then
  if [ ! -d "$PROJ" ]; then
    rec project.dir "$G_PROJ" fail "project directory" "$PROJ is not a directory" "Pass the directory that holds $APP_CONFIG (or create one: ./kahlali-build --init myapp)"
  else
    PROJ_ABS="$(cd "$PROJ" && pwd)"
    case "$OS:$PROJ_ABS" in
      wsl2:/mnt/*) rec project.dir "$G_PROJ" warn "project directory" "$PROJ_ABS is on the Windows drive: Docker file access is slow there" "Move the project into the Linux file system, e.g. ~/projects/" ;;
    esac
    CFG="$PROJ_ABS/$APP_CONFIG"
    # Can Docker see this folder? (Docker Desktop file sharing; Colima mounts; snap Docker: home only). --mount fails instead of creating an empty directory; read-only, no network.
    if [ -f "$CFG" ] && [ "$DOCKER_OK" = 1 ] && [ "$PROBE_OK" = 1 ]; then
      case "$PROJ_ABS" in *,*|*\"*) ;; *)
        run_t 60 docker run --rm --network none --mount "type=bind,src=$PROJ_ABS,dst=/p,readonly" "$PROBE_TAG" \
          sh -c 'test -f "/p/$1" && echo SEEN' probe "$APP_CONFIG"
        if [ "$RC" = 0 ] && grep -q '^SEEN$' "$T/out"; then
          rec project.mount "$G_PROJ" ok "visible to Docker" "$PROJ_ABS"
        else
          case "$DOCKER_CTX" in
            colima*) sfix="$(fix_colima_mount "$PROJ_ABS")" ;;
            *) case "$OS" in
                 macos-*) sfix="Docker Desktop: Settings > Resources > File sharing: add this folder (or keep projects under your home directory)." ;;
                 wsl2) sfix="Keep the project inside the WSL file system (e.g. ~/projects) with WSL integration on for this distro." ;;
                 *) sfix="Your Docker cannot bind-mount this path (snap Docker only sees your home directory; rootless/remote Docker see their own file system). Move the project under ~ or use Docker from docs.docker.com/engine/install." ;;
               esac ;;
          esac
          rec project.mount "$G_PROJ" fail "visible to Docker" "Docker cannot see $PROJ_ABS ($(lastline "$T/err" | sed 's/^docker: //'))" "$sfix"
        fi ;;
      esac
    fi
    if [ ! -f "$CFG" ]; then
      rec project.config "$G_PROJ" fail "$APP_CONFIG" "not found in $PROJ_ABS" "Add $APP_CONFIG (copy from template/python-chaquopy/starter/, or start fresh: ./kahlali-build --init myapp)"
    elif [ "$PY_OK" = 0 ]; then
      rec project.config "$G_PROJ" warn "$APP_CONFIG" "found; not parsed (needs python3 >= 3.8)" "$(fix_tool python3)"
      rec project.portcheck "$G_PROJ" skip "kahlali-port-check" "needs python3 >= 3.8"
    else
      python3 - "$CFG" "$BUILD_PY" >"$T/cfg" 2>&1 <<'PY'
import re, sys
path, want = sys.argv[1], sys.argv[2]
txt = open(path, encoding="utf-8").read()
mod = None
for name in ("tomllib", "tomli"):
    try:
        mod = __import__(name)
        break
    except ImportError:
        pass
def fallback(t):   # minimal [section] / key = "value" | number reader, for Python < 3.11 without tomli
    c, cur = {}, None
    for line in t.splitlines():
        s = line.split("#", 1)[0].strip() if '"' not in line else line.strip()
        m = re.match(r"^\[([A-Za-z0-9_.-]+)\]\s*(#.*)?$", s)
        if m:
            cur = c.setdefault(m.group(1), {}); continue
        m = re.match(r'^([A-Za-z0-9_-]+)\s*=\s*(?:"([^"]*)"|([0-9.]+))', s)
        if m and cur is not None:
            cur[m.group(1)] = m.group(2) if m.group(2) is not None else m.group(3)
    return c
try:
    c = mod.loads(txt) if mod else fallback(txt)
except Exception as e:
    print("ERROR " + str(e).replace("\n", " ")); sys.exit(0)
print("PARSER " + (mod.__name__ if mod else "fallback"))
app, py, an = c.get("app", {}), c.get("python", {}), c.get("android", {})
problems = []
for k in ("id", "name"):
    if k not in app:
        problems.append("[app].%s is required" % k)
if "id" in app and not re.fullmatch(r"[a-zA-Z][\w]*(\.[a-zA-Z][\w]*)+", str(app["id"])):
    problems.append("[app].id %r is not a valid Android application id (like com.example.myapp)" % app["id"])
entry = str(py.get("entry", "main:main"))
if ":" not in entry:
    problems.append("[python].entry must look like module:function")
ver = str(py.get("version", "3.10"))
print("ID %s" % app.get("id", "?"))
print("VER %s" % ver)
print("SRC %s" % py.get("source", "src"))
abis = an.get("abis", ["arm64-v8a", "x86_64"])
print("ABIS %s" % " ".join(abis if isinstance(abis, list) else [str(abis)]))
for p in problems:
    print("PROBLEM " + p)
PY
      perr="$(sed -n 's/^ERROR //p' "$T/cfg")"
      parser="$(sed -n 's/^PARSER //p' "$T/cfg")"
      if [ -n "$perr" ] || [ -z "$parser" ]; then
        rec project.config "$G_PROJ" fail "$APP_CONFIG" "cannot parse: ${perr:-$(lastline "$T/cfg")}" "Fix the TOML syntax in $CFG"
      else
        problems="$(sed -n 's/^PROBLEM //p' "$T/cfg" | awk 'NR>1{printf "; "} {printf "%s", $0}')"
        pid="$(sed -n 's/^ID //p' "$T/cfg")"; pver="$(sed -n 's/^VER //p' "$T/cfg")"; psrc="$(sed -n 's/^SRC //p' "$T/cfg")"
        pabis="$(sed -n 's/^ABIS //p' "$T/cfg")"
        how="parsed"; [ "$parser" = fallback ] && how="read with a simple parser (Python < 3.11 without tomli: syntax not fully checked)"
        if [ -n "$problems" ]; then
          rec project.config "$G_PROJ" fail "$APP_CONFIG" "$problems" "Edit $CFG (see template/python-chaquopy/starter/$APP_CONFIG)"
        elif [ "$parser" = fallback ]; then
          rec project.config "$G_PROJ" warn "$APP_CONFIG" "$pid: $how" "Optional: pip install tomli  (or use Python 3.11+) for a full syntax check"
        else
          rec project.config "$G_PROJ" ok "$APP_CONFIG" "$pid: $how"
        fi
        if [ "$pver" = "$BUILD_PY" ]; then
          rec project.python "$G_PROJ" ok "[python].version" "$pver (= the builder's Chaquopy build interpreter)"
        else
          rec project.python "$G_PROJ" fail "[python].version" "$pver, but this builder image builds Python $BUILD_PY apps" "Set [python].version = \"$BUILD_PY\" in $APP_CONFIG (other versions: README, section on changing the Python version)"
        fi
        if [ ! -d "$PROJ_ABS/$psrc" ]; then
          rec project.source "$G_PROJ" fail "[python].source" "'$psrc' is not a directory in the project" "Point [python].source at the folder with your .py files"
        fi
        progress "running kahlali-port-check"
        abiargs=""; for a in $pabis; do abiargs="$abiargs --abi $a"; done
        # shellcheck disable=SC2086
        python3 "$KIT/bin/kahlali-port-check" "$PROJ_ABS" --json - --fail-on never --python "$BUILD_PY" $abiargs >"$T/pc.json" 2>"$T/pc.err"
        pcrc=$?
        if [ "$pcrc" != 0 ]; then
          rec project.portcheck "$G_PROJ" warn "kahlali-port-check" "did not run: $(lastline "$T/pc.err")"
        else
          python3 - "$T/pc.json" >"$T/pc.sum" 2>/dev/null <<'PY'
import json, sys
r = json.load(open(sys.argv[1], encoding="utf-8"))
n = {"blocker": 0, "change": 0, "info": 0}
rules = {}
for f in r.get("findings", []) + r.get("dependencies", []):
    n[f.get("severity", "info")] = n.get(f.get("severity", "info"), 0) + 1
    if f.get("severity") == "blocker":
        k = f.get("rule") or ("dep:" + str(f.get("name", "?")))
        rules[k] = rules.get(k, 0) + 1
top = ", ".join("%s x%d" % kv for kv in sorted(rules.items(), key=lambda kv: -kv[1])[:4])
print("%d %d %d %d %s" % (n["blocker"], n["change"], n["info"], r.get("files_scanned", 0), top))
PY
          read -r nb nc ni nf top <"$T/pc.sum" || true
          summary="${nf:-?} files: ${nb:-?} blocker, ${nc:-?} change, ${ni:-?} info"
          if [ "${nb:-0}" -gt 0 ] 2>/dev/null; then
            rec project.portcheck "$G_PROJ" warn "kahlali-port-check" "$summary (${top})" "The APK builds, but these lines will not work on Android as is. Details:
./bin/kahlali-port-check $PROJ"
          else
            rec project.portcheck "$G_PROJ" ok "kahlali-port-check" "$summary"
          fi
        fi
      fi
    fi
  fi
fi

# ---------------------------------------------------------------- verdict
if [ "$NFAIL" -gt 0 ]; then EXIT=2 VERDICT=not_ready VTEXT="NOT READY: fix the ✗ items above first"
elif [ "$NWARN" -gt 0 ]; then EXIT=1 VERDICT=ready_with_reminders VTEXT="READY, with reminders (!) above"
else EXIT=0 VERDICT=ready VTEXT="READY"; fi

if [ "$JSON" = 1 ]; then
  printf '{"tool":"kahlali-build doctor","verdict":"%s","exit_code":%d,"host":{"os":"%s","os_label":"%s","arch":"%s","page_size":%s,"docker_runtime":"%s","docker_context":"%s","docker_root":"%s"},"image":"%s","image_present":%s,"cache_volume":"%s","app_config":"%s","project":"%s","fails":%d,"warnings":%d,"checks":[%s]}\n' \
    "$VERDICT" "$EXIT" "$OS" "$(jesc "$OS_LABEL")" "$HOST_ARCH" "${PAGESIZE:-0}" "$(jesc "$DOCKER_RUNTIME")" "$(jesc "$DOCKER_CTX")" \
    "$(jesc "$DOCKER_ROOT")" "$(jesc "$IMAGE")" "$([ "$IMAGE_PRESENT" = 1 ] && echo true || echo false)" "$(jesc "$CACHE_VOL")" \
    "$(jesc "$APP_CONFIG")" "$(jesc "$PROJ")" "$NFAIL" "$NWARN" "$JCHECKS"
else
  printf '\nhost: %s, %s%s\n' "$OS_LABEL" "$HOST_ARCH" "${DOCKER_RUNTIME:+, $DOCKER_RUNTIME}"
  printf 'result: %s  (exit %d: %d ✗, %d !)\n' "$VTEXT" "$EXIT" "$NFAIL" "$NWARN"
fi
exit "$EXIT"
