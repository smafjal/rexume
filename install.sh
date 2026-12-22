#!/bin/bash
set -euo pipefail

die() { printf 'Rexume: %s\n' "$*" >&2; exit 1; }

key=cmd+shift+k
width=0.65
height=0.8
remove=false
preview=false
while (($#)); do
  case "$1" in
    --uninstall) remove=true ;;
    --print) preview=true ;;
    --key|--width|--height)
      (($# >= 2)) || die "Missing value for $1"
      case "$1" in
        --key) key=$2 ;;
        --width) width=$2 ;;
        --height) height=$2 ;;
      esac
      shift ;;
    -h|--help)
      echo 'Usage: ./install.sh [--print | --uninstall] [--key cmd+shift+k] [--width 0.65] [--height 0.8]'
      exit 0 ;;
    *) die "Unknown option $1. Try --help" ;;
  esac
  shift
done

begin='-- >>> rexume >>>'
end='-- <<< rexume <<<'
root=$(CDPATH= cd -P -- "$(dirname -- "$0")" && pwd)
lua_string() {
  [[ ! $1 =~ [[:cntrl:]] ]] || die 'Control characters in paths are unsupported'
  local value=${1//\\/\\\\}
  printf '"%s"' "${value//\"/\\\"}"
}

if ! $remove; then
  [[ $key =~ ^[A-Za-z0-9_+-]+$ ]] || die 'Invalid shortcut'
  for size in "$width" "$height"; do
    [[ $size =~ ^(1([.]0+)?|0?[.][0-9]*[1-9][0-9]*)$ ]] || die 'Dimensions must be greater than 0 and at most 1'
  done
  [[ -f $root/rexume.lua && -f $root/rexume.py ]] || die 'Run the installer from a complete Rexume checkout'
  python=$(type -P python3) || die 'Python 3.10+ is required for the picker'
  [[ $python == /* ]] || python="$PWD/$python"
  version=$("$python" -I --version)
  [[ $version =~ ^Python\ 3\.([0-9]+) && ${BASH_REMATCH[1]} -ge 10 ]] || die 'Python 3.10+ is required for the picker'
  plugin=$(lua_string "$root/rexume.lua")
  interpreter=$(lua_string "$python")
  script=$(lua_string "$root/rexume.py")
fi

newline=$'\n'
emit_block() {
  if ! $remove; then
    printf '%s%s' "$begin" "$newline" "dofile($plugin)({" "$newline" \
      "  python = $interpreter," "$newline" "  script = $script," "$newline" \
      "  key = \"$key\", width = $width, height = $height," "$newline" \
      '})' "$newline" "$end" "$newline"
  fi
}
if $preview; then
  emit_block
  exit 0
fi

config=${REX_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/rex/init.lua}
case "$config" in '~/'*) config="$HOME/${config:2}" ;; esac
[[ $config == /* ]] || config="$PWD/$config"
# Follow dotfile symlinks before replacing the target atomically.
links=0
while [[ -L $config ]]; do
  ((links++ < 40)) || die 'Too many config symlinks'
  target=$(readlink "$config")
  [[ $target == /* ]] || target="$(dirname "$config")/$target"
  config=$target
done
if [[ ! -e $config ]] && $remove; then exit 0; fi
[[ ! -e $config || -f $config ]] || die "Not a regular file: $config"
dir=$(dirname "$config")
mkdir -p "$dir"
tmp=$(mktemp "$dir/.rexume.XXXXXXXX")
trap 'rm -f "$tmp"' EXIT

rewrite() {
  local state=before line text ending
  while true; do
    ending=$'\n'
    if ! IFS= read -r line; then
      [[ -n $line ]] || break
      ending=''
    fi
    text=${line%$'\r'}
    if [[ $line != "$text" ]]; then newline=$'\r\n'; fi
    if [[ $text == "$begin" ]]; then
      [[ $state == before ]] || die 'Duplicate Rexume block'
      state=inside
      emit_block
    elif [[ $text == "$end" ]]; then
      [[ $state == inside ]] || die 'Unexpected Rexume end marker'
      state=after
    elif [[ $text == *"$begin"* || $text == *"$end"* ]]; then
      die 'Malformed Rexume marker'
    elif [[ $state != inside ]]; then
      printf '%s%s' "$line" "$ending"
    fi
    [[ -n $ending ]] || break
  done
  [[ $state != inside ]] || die 'Missing Rexume end marker'
  if [[ $state == before ]] && ! $remove; then
    if [[ -s $config && -z $ending ]]; then printf '%s' "$newline"; fi
    emit_block
  fi
}

if [[ -f $config ]]; then
  cp -p "$config" "$tmp"
  rewrite < "$config" > "$tmp"
else
  emit_block > "$tmp"
fi
if ! cmp -s "$config" "$tmp"; then mv -f "$tmp" "$config"; fi
if $remove; then
  printf 'Rexume removed from %s\n' "$config"
else
  printf 'Rexume linked in %s\n' "$config"
fi
echo 'Run rex config check && rex config reload'
