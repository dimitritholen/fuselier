#!/bin/sh
{
set -eu

fuselier_install() {
fail() {
    printf '%s\n' "$*" >&2
    exit 1
}

ui=
styled=
wrap=
used=0
pinned=
paging=
written=
declined=
writes=
receipts=
removes=
fresh=
e=$(printf '\033')
off= dim= bold= n= g= o= r= bar= pad=
split= art= logo_small= last_label= problem=

ui_size() {
    size=$(stty size 2>/dev/null) || return 1
    rows=${size% *}
    cols=${size#* }
    case $rows$cols in ''|*[!0-9]*) return 1 ;; esac
    [ "$cols" -gt 20 ] || return 1
    wrap=1
    width=$((cols - 1))
    [ "$cols" -ge 60 ] && [ "$rows" -ge 18 ] || return 1
    width=$((cols - 2))
    if [ "$width" -gt 72 ]; then width=72; fi
    margin=$(((cols - width) / 2))
    pad=$(printf "%${margin}s" '')
}

ui_setup() {
    [ -t 0 ] && [ -t 1 ] || return 0
    ui_size && [ -z "${NO_COLOR-}" ] && [ "${TERM:-dumb}" != dumb ] || { pad=; return 0; }
    ui=ascii
    styled=1
    case ${LC_ALL:-${LC_CTYPE:-${LANG-}}} in *[Uu][Tt][Ff]-8*|*[Uu][Tt][Ff]8*) ui=unicode ;; esac
    depth=16
    case ${COLORTERM-} in truecolor|24bit) depth=24 ;; esac
    if [ -n "${WT_SESSION-}" ]; then depth=24; fi
    case $depth:${TERM-} in 16:*256color*) depth=256 ;; esac
    case $depth in
        24) dim="$e[38;2;140;140;150m" n="$e[38;2;92;108;184m" g="$e[38;2;227;177;64m"
            o="$e[38;2;243;137;29m" r="$e[38;2;219;37;46m" bar="$e[48;2;58;58;66m" ;;
        256) dim="$e[38;5;245m" n="$e[38;5;61m" g="$e[38;5;179m" o="$e[38;5;208m" r="$e[38;5;160m" bar="$e[48;5;237m" ;;
        *) dim="$e[90m" n="$e[34m" g="$e[33m" o="$e[33m" r="$e[31m" bar="$e[100m" ;;
    esac
    bold="$e[1m"
    off="$e[0m"
    marker='>'
    check=x
    if [ "$ui" = unicode ]; then marker='▶' check='✓'; fi
}

ui_restore() {
    if [ -n "$styled" ]; then
        if [ -n "$pinned" ]; then printf '%s[%s;1H%s[2K' "$e" "$rows" "$e"; fi
        printf '%s%s[?25h' "$off" "$e"
    fi
}

ui_more() {
    [ -n "$paging" ] && [ "$used" -ge $((rows - 3)) ] || return 0
    paging=
    printf '%s%sEnter shows more, q cancels %s' "$pad" "$bold" "$off"
    IFS= read -r more < /dev/tty || more=q
    case $more in q|Q|n|N)
        if [ -n "$written" ]; then declined=1; printf '\n'; return 0; fi
        ui_leave; say 'Cancelled. Nothing changed.'; exit 0 ;;
    esac
    printf '%s[H%s[J' "$e" "$e"
    used=0
    paging=1
}

ui_out() {
    ui_more
    [ -z "$declined" ] || return 0
    if [ -n "$ui" ]; then printf '%s%s%s%s%s[K\n' "$pad" "$1" "$2" "$off" "$e"
    else printf '%s\n' "$2"; fi
    used=$((used + 1))
}

ui_put() {
    case $2 in *"$e"*) ui_out "$1" "$2"; return ;; esac
    if [ -z "$wrap" ] || [ "${#2}" -le "$width" ]; then ui_out "$1" "$2"; return; fi
    indent=${2%%[! ]*}
    room=$((width - ${#indent}))
    line=
    set -f
    if [ -n "$split" ]; then IFS=$split; fi
    for word in $2; do
        if [ "${#word}" -gt "$room" ]; then
            case $word in "$HOME"/*) word="~${word#"$HOME"}" ;; esac
        fi
        if [ "${#word}" -gt "$room" ]; then
            if [ -n "$line" ]; then ui_out "$1" "$indent$line"; fi
            line=
            rest=$word
            while [ -n "$rest" ]; do
                case $rest in */*) part=${rest%%/*}/ ;; *) part=$rest ;; esac
                rest=${rest#"$part"}
                if [ -n "$line" ] && [ $((${#line} + ${#part})) -gt "$room" ]; then ui_out "$1" "$indent$line"; line=; fi
                line=$line$part
            done
        elif [ -n "$line" ] && [ $((${#line} + 1 + ${#word})) -gt "$room" ]; then
            ui_out "$1" "$indent$line"
            line=$word
        else
            line=${line:+$line }$word
        fi
    done
    if [ -n "$split" ]; then unset IFS; fi
    set +f
    ui_out "$1" "$indent$line"
}

ui_center() {
    text=$2
    gap=$(((cols - ${#text}) / 2))
    if [ "$gap" -lt 0 ]; then gap=0; fi
    printf "%${gap}s%s%s%s%s[K\n" '' "$1" "$text" "$off" "$e"
    used=$((used + 1))
}

ui_blank() {
    ui_more
    [ -z "$declined" ] || return 0
    if [ -n "$ui" ]; then printf '%s[K\n' "$e"; else printf '\n'; fi
    used=$((used + 1))
}

ui_logo() {
    if [ "${1-}" = small ]; then
        if [ "$ui" = unicode ]; then
            set -- '     |g⣶|' '    |n⣀|g⠿|n⣀|' '  |n⣴⣿⠿|g⣤|n⠿⣿⣦|' 'n⢰⣿⣏|g⣿⣿⣿|n⣹⣿⡆' 'n⣸⣿⣿⣶|g⠛|n⣶⣿⣿⣧' \
                '  |g⣇|n⠉⠉⠉⠉⠉|g⣸⠁' '  |g⠈|o⡔|r⣤⣤⣤|o⣂|g⠁|'
        else
            set -- '     |g#|' '    |n.|g#|n.|' '  |n:##|g:|n##:|' 'n:##|g###|n##:' 'n:###|g:|n####' \
                '  |g:|n.....|g:.' '  |g.|o:|r:::|o:|g.|'
        fi
        art=9
    elif [ "$ui" = unicode ]; then
        set -- '         |g⣤' '        |g⢰⣿⡆' '        |g⠸⣿⠇' '      |n⣀⣤|g⠚⠛⠓|n⣤⣀' \
            '    |n⣴⣿⣿⣿⣿|g⣀|n⣿⣿⣿⣿⣦' '   |n⣼⣿⣿|g⢲⣤⣠⣿⣄⣠⡔|n⣿⣿⣷' '  |n⢸⣿⣿|g⣀⣠⣿⣿⣿⣿⣿⣄⣀|n⣿⣿⡇' \
            '  |n⣼⣿⣿|g⠉⠙⣿⣿⣿⣿⣿⠋⠉|n⣿⣿⣷' '  |n⣿⣿⣿⣿|g⠼⠛⠙⣿⠋⠛⠧|n⣿⣿⣿⣿' 'n⠸⣿⣿⣿⣿⣿⣿⣿|g⠉|n⣿⣿⣿⣿⣿⣿⣿⠧' \
            '  |g⢸⡇|n⠉⠙⠛⠻⠿⠿⠿⠟⠛⠋⠉|g⢸⡇' '   |g⢿⡀|          |g⢀⡾' '   |g⠈⠳⣄|o⣀|      |o⣀|g⣠⡞⠁' \
            '     |o⠲|r⠻⠶⣦⣤⣴⠶⠟|o⠖'
    else
        set -- '         |g:' '        |g:#:' '        |g:#:' '      |n.:|g:::|n:.' \
            '    |n:####|g.|n####:' '   |n###|g:::#:::|n###' '  |n:##|g.:#####:.|n##:' \
            '  |n###|g.:#####:.|n###' '  |n####|g:::#:::|n####' 'n:#######|g.|n#######:' \
            '  |g::|n.:::###:::.|g::' '   |g#.|          |g.#' '   |g.::|o.|      |o.|g::.' \
            '     |o:|r:::::::|o:'
    fi
    gap=$(printf "%$(((cols - ${art:-17}) / 2))s" '')
    for row in "$@"; do
        line=$gap
        IFS='|'
        for run in $row; do
            code=${run%"${run#?}"}
            case $code in n) line=$line$n ;; g) line=$line$g ;; o) line=$line$o ;; r) line=$line$r ;; esac
            line=$line${run#?}$off
        done
        unset IFS
        printf '%s%s[K\n' "$line" "$e"
    done
    used=$((used + $#))
    art=
}

ui_frame() {
    ui_size || ui=
    [ -n "$ui" ] || return 0
    if [ "$1" = again ]; then printf '%s[H' "$e"
    else
        printf '%s[%s;1H' "$e" "$rows"
        i=0
        while [ "$i" -lt "$rows" ]; do printf '\n'; i=$((i + 1)); done
        printf '%s[H' "$e"
    fi
    used=0
    ui_blank
    if [ $(($3 + 21)) -le "$rows" ]; then ui_logo
    elif [ -n "${logo_small-}" ] && [ $(($3 + 14)) -le "$rows" ]; then ui_logo small; fi
    ui_center "$bold" fuselier
    ui_center "$dim" "v$release"
    ui_blank
    ui_center "$dim" "$2"
    if [ -n "${4-}" ]; then ui_center "$dim" "$4"; fi
    ui_blank
}

ui_footer() {
    [ "$#" -gt 1 ] || return 0
    line=
    sep=
    while [ "$#" -gt 1 ]; do
        line="$line$sep$1 $dim$2$off"
        sep=" $dim|$off "
        shift 2
    done
    if [ $((used + 1)) -lt "$rows" ]; then
        printf '%s7%s[%s;1H%s%s%s[K%s8' "$e" "$e" "$rows" "$pad" "$line" "$e" "$e"
        pinned=1
    else
        printf '\n%s%s%s[K' "$pad" "$line" "$e"
        used=$((used + 1))
    fi
}

ui_row() {
    base=$off
    lead='  '
    soft=$dim
    if [ -n "$1" ]; then base=$off$bar$bold lead="$marker " soft=$bar$dim; fi
    mark='[ ]'
    if [ -n "$2" ]; then mark="[$g$check$base]"; fi
    room=$((width - 42))
    desc=
    text=$5
    if [ "${#text}" -gt "$room" ]; then desc=$text text=; fi
    printf "%s%s%s%s  %s  %-32s%s%s%-${room}s%s%s[K\\n" "$pad" "$base" "$lead" "$3" "$mark" "$4" "$off" "$soft" "$text" "$off" "$e"
    used=$((used + 1))
    if [ -n "$desc" ]; then
        printf "%s%s%-10s%s%-$((width - 10))s%s%s[K\\n" "$pad" "$base" '' "$soft" "$desc" "$off" "$e"
        used=$((used + 1))
    fi
}

ui_choice() {
    base=$off
    lead='  '
    soft=$dim
    if [ "$2" = 4 ]; then base=$off$dim; fi
    if [ -n "$1" ]; then base=$off$bar$bold lead="$marker " soft=$bar$dim; fi
    room=$((width - 15))
    text=$4
    if [ "${#text}" -gt "$room" ]; then text=; fi
    printf "%s%s%s%s %-10s %s%-${room}s%s%s[K\\n" "$pad" "$base" "$lead" "$2" "$3" "$soft" "$text" "$off" "$e"
    used=$((used + 1))
    if [ -z "$text" ]; then
        printf "%s%s%-15s%s%-${room}s%s%s[K\\n" "$pad" "$base" '' "$soft" "$4" "$off" "$e"
        used=$((used + 1))
    fi
}

ui_leave() {
    if [ -n "$pinned" ]; then printf '%s[%s;1H%s[2K' "$e" "$rows" "$e"; pinned=; fi
}

say() {
    ui_put '' "$*"
}

note() {
    ui_put "$dim" "$*"
}

change() {
    if [ -z "$ui" ]; then ui_put '' "$1${3-: }$2"; return; fi
    shown=$2
    if [ $((${#1} + ${#shown} + 4)) -gt "$width" ]; then
        case $shown in "$HOME"/*) shown="~${shown#"$HOME"}" ;; esac
    fi
    if [ $((${#1} + ${#shown} + 4)) -le "$width" ]; then ui_out '' "  $dim$1$off  $shown"; return; fi
    ui_out "$dim" "  $1"
    ui_put '' "    $shown"
}

ask() {
    lead=$1
    tail=$2
    shift 2
    if [ -z "$ui" ]; then
        if [ -n "$wrap" ] && [ -n "$lead" ]; then say "$lead"; lead=; fi
        printf '%s%s' "$lead" "$tail"
        IFS= read -r answer
        return
    fi
    if [ -n "$lead" ]; then say "$lead"; fi
    printf '%s%s%s%s' "$pad" "$bold" "$tail" "$off"
    used=$((used + 1))
    ui_footer "$@"
    if [ "$#" -gt 1 ] && [ -z "$pinned" ]; then printf '%s[1A%s[%sG' "$e" "$e" $((${#pad} + ${#tail} + 1)); fi
    status=0
    IFS= read -r answer || status=$?
    if [ -n "$pinned" ]; then printf '%s7%s[%s;1H%s[2K%s8' "$e" "$e" "$rows" "$e" "$e"; pinned=; fi
    return "$status"
}

action=Install
customize=
downloaded=${FUSELIER_ARCHIVE_REF-}
unset CDPATH FUSELIER_ARCHIVE_REF
start_dir=$(pwd -P)
source_dir=$(cd -P "$(dirname "$0")" && pwd)

find_python() {
    for name in python3 python3.14 python3.13 python3.12 python3.11; do
        python=$(command -v "$name" || :)
        case $python in "$1"/*|/mnt/[a-zA-Z]/*) continue ;; /*) ;; *) continue ;; esac
        if "$python" -I -S -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then return 0; fi
    done
    python=
    return 1
}

trusted() {
    found=$(command -v "$2" || :)
    case $found in "$1"/*|/mnt/[a-zA-Z]/*) return 1 ;; /*) ;; *) return 1 ;; esac
}

python_manager() {
    case $(uname -s) in
        Darwin) set -- "$1" brew install python@3.13 ;;
        Linux) set -- "$1" apt-get install --no-remove python3 python3-venv ;;
        *) manager= manager_name=; return 1 ;;
    esac
    base=$1 manager_name=$2 sudo= elevate=
    shift 2
    manager_tail=$*
    trusted "$base" "$manager_name" || return 1
    manager=$found
    if [ "$manager_name" = apt-get ] && [ "$(id -u)" != 0 ]; then
        sudo=sudo
        trusted "$base" sudo || return 1
        elevate=$found
    fi
}

install_python() {
    set -f
    status=0
    if [ -n "$elevate" ]; then "$elevate" "$manager" $manager_tail || status=$?
    else "$manager" $manager_tail || status=$?; fi
    set +f
    return "$status"
}

setup_tools() (
    selection=${1-}
    if [ "$#" = 0 ] || [ "$selection" = :commands ]; then project=$source_dir
    else project=$(cd -P "$selection" && pwd) || exit 1; fi
    cd /
    if ! find_python "$project"; then
        ui_frame new 'Optional setup' 8
        say 'Optional setup needs Python 3.11+.'
        note 'Review this system package installation:'
        ui_blank
        if ! python_manager "$project"; then
            [ -n "$manager_name" ] || fail 'Install Python 3.11+ and retry.'
            say "No trusted $manager_name. Optional setup skipped."
            note 'Install Python 3.11+ and rerun.'
            [ -z "$selection" ] && exit 0
            exit 1
        fi
        say "${elevate:+$elevate }$manager $manager_tail"
        ui_blank
        ask '' 'Type yes to install: ' Install 'yes Enter' Decline Enter && [ "$answer" = yes ] ||
            { say 'Python installation declined.'; say 'Optional setup skipped.'; exit 0; }
        install_python || fail 'Python installation failed. Optional setup skipped. Check permissions and package availability.'
        find_python "$project" || fail 'Still missing Python 3.11+. Check PATH and the OS version, then retry.'
    fi
    if [ -z "$selection" ]; then
        say "Verified Python 3.11+ at $python"
        exec "$python" -I -S -B "$source_dir/tools.py"
    fi
    if [ "$selection" = :commands ]; then exec "$python" -I -S "$source_dir/checks.py" commands; fi
    exec "$python" -I -S -B "$source_dir/tools.py" "$project"
)

if [ "${1-}" = --tools ] && [ "$#" -eq 2 ]; then
    [ -z "$downloaded" ] || fail '--tools needs a fuselier clone. Clone the repository and run sh install.sh --tools from it.'
    setup_tools "$2"; exit
fi
if [ "${1-}" = --uninstall ]; then action=Uninstall; shift; fi
if [ "$action" = Install ] && [ "${1-}" = --customize ]; then customize=1; shift; fi
if [ -n "$downloaded" ]; then [ "$#" -eq 0 ] || fail 'Global setup takes --customize, --uninstall or no arguments.'
else [ "$#" -eq 0 ] || fail 'Global setup takes --customize or no arguments. Run sh install.sh or sh uninstall.sh.'; fi
: "${HOME:?Set HOME to your user home directory}"
ui_setup
if [ -n "$styled" ]; then
    trap ui_restore EXIT
    trap 'exit 130' HUP INT TERM
fi
os=$(uname -s)
orca=orca
if [ "$os" = Linux ]; then orca='orca-ide'; fi

controls() {
    printf '%s' "$1" | LC_ALL=C tr '[:cntrl:]' '?' | LC_ALL=C sed "s/$(printf '\302[\200-\237]')/?/g"
}

digest() {
    if command -v sha256sum >/dev/null; then sha256sum; else shasum -a 256; fi
}

target() {
    file=AGENTS.md
    case $1 in
        1) root=${CLAUDE_CONFIG_DIR:-"$HOME/.claude"}; file=CLAUDE.md ;;
        2) root=${CODEX_HOME:-"$HOME/.codex"}
           if [ -s "$root/AGENTS.override.md" ]; then file=AGENTS.override.md; fi ;;
        3) root="$HOME/.gemini" ;;
        4) root=${PI_CODING_AGENT_DIR:-"$HOME/.pi/agent"}
           for candidate in AGENTS.override.md AGENTS.md AGENTS.MD CLAUDE.md CLAUDE.MD; do
               if [ -f "$root/$candidate" ]; then file=$candidate; break; fi
           done ;;
        5) root=${OPENCODE_CONFIG_DIR:-"${XDG_CONFIG_HOME:-"$HOME/.config"}/opencode"} ;;
    esac
    rules=$root/$file
    [ -n "$fresh" ] || eval "rules=\${reviewed_$1:-\$rules}"
    skills=$root/skills
    case $1 in
        2) skills=$HOME/.agents/skills ;;
        3) skills=$root/config/skills ;;
    esac
    if [ "$(controls "$root$rules$skills")" != "$root$rules$skills" ]; then
        fail "fuselier does not accept line breaks, tabs or other control characters in profile paths: $(controls "$root"). Nothing changed."
    fi
    id=$(printf '%s' "$root" | digest)
    owner=$1-${id%% *}
}

safe_path() {
    case $1 in /*) ;; *) return 1 ;; esac
    case "$os:$1" in Linux:/mnt/[a-zA-Z]/*|*/../*|*/./*) return 1 ;; esac
    part=$1
    while [ -n "$part" ]; do
        [ ! -L "$part" ] || return 1
        if [ "$part" != "$1" ] && [ -e "$part" ] && [ ! -d "$part" ]; then return 1; fi
        part=${part%/*}
    done
    if [ -e "$1" ]; then
        [ -f "$1" ] && [ -z "$(find "$1" -links +1)" ] || return 1
    fi
}

checkout_git() {
    GIT_TERMINAL_PROMPT=0 git -C "$source_dir" "$@"
}

check_releases() {
    if [ ! -e "$source_dir/.git" ] || [ -n "${GIT_DIR-}${GIT_WORK_TREE-}" ] ||
       ! checkout_git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
        note 'No native fuselier Git checkout. Using bundled files offline.'
        return
    fi
    local_refs=$(checkout_git for-each-ref --format='%(objectname) %(refname)' refs/fuselier/releases refs/tags)
    remote=
    if checkout_git remote get-url origin >/dev/null 2>&1; then
        url=$(checkout_git remote get-url origin)
        case $url in
            https://*@*) note 'Use an origin without embedded credentials.' ;;
            https://*|/*)
                note "Checking fuselier origin $url"
                remote=$(checkout_git ls-remote --refs origin 'refs/tags/fuselier-v*' 2>/dev/null) ||
                    note 'Origin unavailable. Checking local releases only.' ;;
            *) note 'Use an HTTPS or absolute local origin. Checking local releases only.' ;;
        esac
    else
        note 'No origin. Checking local fuselier release tags only.'
    fi
    latest=$release
    while read -r sha ref; do
        case $ref in refs/fuselier/releases/fuselier-v*|refs/tags/fuselier-v*) ;; *) continue ;; esac
        n=${ref#*/fuselier-v}
        case $n in ''|0*|*[!0-9]*|??????????*) continue ;; esac
        if [ "$n" -gt "$latest" ]; then latest=$n; candidate=$sha; fi
    done <<EOF
$local_refs
$remote
EOF
    [ "$latest" -gt "$release" ] || return 0
    ui_frame new 'New release' 6
    if checkout_git cat-file -e "$candidate^{commit}" 2>/dev/null; then
        say "fuselier v$latest is available locally."
        offer='Use it? '
    else
        say "fuselier v$latest is available from origin."
        offer='Fetch and use it? '
    fi
    note "Commit $candidate"
    ui_blank
    ask "$offer" 'Type yes, n for bundled files or q to cancel: ' Use 'yes Enter' Bundled 'n Enter' Cancel 'q Enter' || exit 0
    case $answer in yes) ;; n|no) return ;; *) exit 0 ;; esac
    if ! checkout_git cat-file -e "$candidate^{commit}" 2>/dev/null; then
        checkout_git fetch --no-tags --no-write-fetch-head --no-recurse-submodules origin "$candidate:refs/fuselier/releases/fuselier-v$latest" ||
            fail 'Fetch failed. No profile changes. Run again offline with n.'
    fi
    revision=$candidate
    release=$latest
}

read_source() {
    if [ -n "$revision" ]; then checkout_git cat-file blob "$revision:$1"
    else cat "$source_dir/$1"; fi
}

release=$(sed -n 's/^## fuselier coding rules (v\([0-9]*\))$/\1/p' "$source_dir/AGENTS.md")
[ -n "$release" ] || fail 'Missing fuselier version.'
revision=
if [ -n "$downloaded" ]; then note "fuselier v$release from GitHub ($downloaded), in a temporary folder removed after setup"
else
    if [ "$action" = Install ]; then check_releases; fi
    note "fuselier v$release from ${revision:-$source_dir}"
fi
newline='
'
tab='	'
guidance=$(read_source AGENTS.md)
correct=$(read_source .agents/skills/fuselier-correct/SKILL.md)
verify=$(read_source .agents/skills/fuselier-verify/SKILL.md)
case $guidance in "<!-- fuselier:start -->$newline## fuselier coding rules (v$release)$newline"*'<!-- fuselier:end -->') ;; *) fail 'Invalid fuselier release rules' ;; esac
case $correct in "---${newline}name: fuselier-correct$newline"*) ;; *) fail 'Invalid correction skill' ;; esac
case $verify in "---${newline}name: fuselier-verify$newline"*) ;; *) fail 'Invalid verification skill' ;; esac

conflict() {
    if [ "$phase" = scan ]; then printf 'conflict '; exit 0; fi
    if [ "$action" = Install ]; then fail "$1: $path"; fi
    say "Skip $path: $1"
    exit 0
}

manage_file() (
    path=$1
    brand=fuselier
    legacy=${3:-$path}
    if [ -f "$legacy.qcode" ]; then
        if [ -e "$path.fuselier" ] || { [ "$path" != "$legacy" ] && [ -e "$path" ]; }; then conflict 'conflicting profile files'; fi
        if ! safe_path "$path" || ! safe_path "$path.fuselier"; then conflict 'unsafe path'; fi
        path=$legacy
        brand=qcode
    fi
    receipt=$path.$brand
    if ! safe_path "$path" || ! safe_path "$receipt"; then conflict 'unsafe path'; fi
    payload=$2$newline
    kind=new
    owners=:
    before=
    after=
    if [ -f "$receipt" ]; then
        IFS=' ' read -r version kind owners installed _ < "$receipt" || conflict 'invalid receipt'
        case $kind in new|append) ;; *) conflict 'invalid receipt' ;; esac
        [ "$version" = "$brand-v1" ] || conflict 'invalid receipt'
        [ -f "$path" ] || conflict 'missing managed file'
    elif [ "$action" = Uninstall ]; then
        if [ "$phase" != scan ]; then say "Keep $path (no receipt)"; fi
        exit 0
    fi
    if [ -f "$path" ]; then
        iconv -f UTF-8 -t UTF-8 "$path" >/dev/null || conflict 'expected UTF-8'
        [ "$(tr -d '\000' < "$path" | wc -c)" -eq "$(wc -c < "$path")" ] || conflict 'binary file'
        text=$(cat "$path"; printf .)
        text=${text%.}
        current=$text
        if [ "$path" = "$rules" ]; then
            start="<!-- $brand:start -->"
            end="<!-- $brand:end -->$newline"
            if [ "$kind" = append ]; then start=$newline$newline$start; payload=$newline$newline$payload; fi
            case $text in
                *"$start"*"$end"*)
                    before=${text%%"$start"*}
                    after=${text#*"$end"}
                    current=${text#"$before"}
                    current=${current%"$after"}
                    case $before$after in *'<!-- fuselier:'*|*'<!-- qcode:'*) conflict 'duplicate fuselier markers' ;; esac ;;
                *'<!-- fuselier:'*|*'<!-- qcode:'*) conflict 'changed or malformed fuselier block' ;;
                *) [ "$owners" = : ] || conflict 'missing fuselier block'
                   kind=append
                   payload=$newline$newline$payload ;;
            esac
        fi
        if [ "$owners" = : ] && [ "$kind" = new ]; then
            [ "$current" = "$payload" ] || conflict 'Conflicting skill or rules'
            if [ "$phase" != scan ]; then say "Keep pre-existing $path"; fi
            exit 0
        fi
    fi
    if [ "$owners" = : ] && [ "$phase" = scan ]; then printf 'missing '; exit 0; fi
    change=Install
    if [ "$owners" != : ]; then
        hash=$(printf '%s' "$path $kind $owners $installed $current" | digest)
        printf '%s-v1 %s %s %s %s\n' "$brand" "$kind" "$owners" "$installed" "${hash%% *}" | cmp -s - "$receipt" || conflict 'edited content or receipt'
        change='Up to date'
        if [ "$current" != "$payload" ] || [ "$installed" != "$release" ]; then change="Update v$installed to v$release"; fi
        if [ "$phase" = scan ]; then
            case $owners in *":$owner:"*) printf 'direct ' ;; esac
            case $owners in *":o$owner:"*) printf 'orca ' ;; esac
            if [ "$installed" -gt "$release" ]; then printf 'newer '
            elif [ "$change" != 'Up to date' ]; then printf 'update '; fi
            exit 0
        fi
        if [ "$action" = Install ] && [ "$installed" -gt "$release" ]; then conflict 'newer release installed'; fi
    fi
    if [ "$action" = Install ]; then
        if [ "$brand" = qcode ]; then change="Update previous profile and receipt to v$release"; fi
        case $owners in
            *":$owner:"*) if [ "$change" = 'Up to date' ]; then change 'Up to date' "$path"; exit 0; fi ;;
            *) if [ "$owners" != : ]; then change="Add registration / $change"; fi ;;
        esac
        case $owners in :|":$owner:") ;; *) change="$change (shared with other registrations)" ;; esac
        if [ "$phase" = review ]; then change "$change" "$1"; exit 0; fi
        if [ "$owners" = : ] || [ "$path" != "$1" ]; then
            path=$1
            mkdir -p "${path%/*}"
            if [ "$kind" = append ]; then printf '%s' "$payload" >> "$path"
            else (set -C; printf '%s' "$payload" > "$path"); fi
        elif [ "$current" != "$payload" ]; then
            printf '%s%s%s' "$before" "$payload" "$after" > "$path"
        fi
        case $owners in *":$owner:"*) ;; *) owners=$owners$owner: ;; esac
        installed=$release
    else
        case $owners in *":$owner:"*) ;; *) say "Keep $path (another integration)"; exit 0 ;; esac
        for token in $release_ids; do
            case $owners in *":$token:"*) owners=${owners%":$token:"*}:${owners#*":$token:"} ;; esac
        done
        if [ "$owners" = : ]; then
            if [ "$kind" = new ] && [ -z "$before$after" ]; then
                change 'Remove file' "$path" ' '
                if [ "$phase" = write ]; then rm "$path"; fi
            else
                change 'Remove fuselier block from' "$path" ' '
                if [ "$phase" = write ]; then printf '%s%s' "$before" "$after" > "$path"; fi
            fi
            if [ "$phase" = write ]; then rm "$receipt"; fi
            exit 0
        fi
        change 'Release ownership, keep shared' "$path" ' '
        payload=$current
    fi
    if [ "$phase" = write ]; then
        hash=$(printf '%s' "$path $kind $owners $installed $payload" | digest)
        if [ "$action" = Install ]; then brand=fuselier; fi
        printf '%s-v1 %s %s %s %s\n' "$brand" "$kind" "$owners" "$installed" "${hash%% *}" > "$path.$brand"
        if [ "$receipt" != "$path.$brand" ]; then
            if [ "$legacy" != "$path" ]; then rm "$legacy"; fi
            rm "$receipt"
        fi
        if [ "$action" = Install ]; then change "Applied $change" "$path" ' - '; fi
    fi
)

manage_target() {
    manage_file "$rules" "$guidance"
    manage_file "$skills/fuselier-correct/SKILL.md" "$correct" "$skills/qcode-correct/SKILL.md"
    manage_file "$skills/fuselier-verify/SKILL.md" "$verify" "$skills/qcode-verify/SKILL.md"
}

phase=scan
scanned=
updates=
newer=
conflicts=
detected=
managed=
via_orca=
i=0
for tool in claude codex agy pi opencode "$orca"; do
    i=$((i + 1))
    if [ "$i" != 6 ]; then
        target "$i"
        eval "reviewed_$i=\$rules"
        state=$(manage_target)
        scanned="$scanned$i $rules $state$newline"
        case $state in *direct*) managed=$managed$i ;; esac
        case $state in *orca*) via_orca=$via_orca$i ;; esac
        case $state in
            *conflict*) conflicts=$conflicts$i ;;
            *newer*) newer=$newer$i ;;
            *update*|*missing*direct*|*missing*orca*|*direct*missing*|*orca*missing*) updates=$updates$i ;;
        esac
    fi
    [ "$action" != Uninstall ] || continue
    path=$(command -v "$tool" || :)
    [ -f "$path" ] && [ -x "$path" ] || continue
    case "$os:$path" in Linux:/mnt/[a-zA-Z]/*) continue ;; esac
    if [ "$tool" = pi ]; then
        case "$path:$(readlink "$path" || :)" in
            */.pi/agent/bin/pi:*|*pi-coding-agent*) ;;
            *) [ -f "$(dirname "$path")/pi-launcher.js" ] || continue ;;
        esac
    fi
    detected=$detected$i
done

short() {
    case $1 in "$HOME"/*) printf '~%s' "${1#"$HOME"}" ;; *) printf '%s' "$1" ;; esac
}

qcode_removals() {
    gone=
    if [ -f "$rules.qcode" ] && [ -f "$rules" ]; then gone="$(short "$rules").qcode"; fi
    for skill in correct verify; do
        if [ -f "$skills/qcode-$skill/SKILL.md.qcode" ] && [ -f "$skills/qcode-$skill/SKILL.md" ]; then gone="${gone:+$gone$tab}$(short "$skills")/qcode-$skill/SKILL.md and SKILL.md.qcode"; fi
    done
    if [ -n "$gone" ]; then removes="$removes$1$tab$gone$newline"; fi
}

profile_removals() {
    removes=
    i=0
    for label in 'Claude Code' Codex 'Google Antigravity' 'Pi coding agent' OpenCode; do
        i=$((i + 1))
        case $selected in *"$i"*) target "$i"; qcode_removals "$label" ;; esac
    done
}

removal_notes() {
    while IFS= read -r removal; do
        [ -n "$removal" ] || continue
        text="Removes the old QCode skills and receipts for ${removal%%"$tab"*}:"
        units=$(printf '%s' "$text" | tr ' ' '\t')
        rest=${removal#*"$tab"}
        while [ -n "$rest" ]; do
            entry=${rest%%"$tab"*}
            case $rest in *"$tab"*) rest=${rest#*"$tab"}; entry=$entry, ;; *) rest=; entry=$entry. ;; esac
            text="$text $entry"
            units=$units$tab$entry
        done
        if [ -n "$wrap" ] && [ "${#text}" -gt "$width" ]; then split=$tab; note "$units"; split=
        else note "$text"; fi
    done <<EOF
$removes
EOF
}

fact() {
    label=$(printf '%-10s' "$1")
    if [ "$1" = "${last_label-}" ]; then label='          '; fi
    last_label=$1
    if [ -z "$wrap" ] || [ $((10 + ${#2})) -le "$width" ]; then ui_out '' "$bold$label$off$2"; return; fi
    room=$((width - 10))
    line=
    set -f
    for word in $2; do
        if [ "${#word}" -gt "$room" ]; then
            case $word in "$HOME"/*) word="~${word#"$HOME"}" ;; esac
        fi
        if [ "${#word}" -gt "$room" ]; then
            line=${line:+$line }
            rest=$word
            while [ -n "$rest" ]; do
                case $rest in */*) part=${rest%%/*}/ ;; *) part=$rest ;; esac
                rest=${rest#"$part"}
                if [ -n "$line" ] && [ $((${#line} + ${#part})) -gt "$room" ]; then
                    ui_out '' "$bold$label$off$line"
                    label='          '
                    line=
                fi
                line=$line$part
            done
        elif [ -n "$line" ] && [ $((${#line} + 1 + ${#word})) -gt "$room" ]; then
            ui_out '' "$bold$label$off$line"
            label='          '
            line=$word
        else line=${line:+$line }$word; fi
    done
    set +f
    ui_out '' "$bold$label$off$line"
}

plan_lines() {
    while IFS='	' read -r kind first second; do
        case $kind in
            row) if [ -z "${2-}" ] || [ "$first" != Writes ]; then fact "$first" "$second"; fi ;;
            note) [ "${2-}" != facts ] && note "$first" ;;
            trust) [ "${2-}" != facts ] && { ui_blank; fact Trust "$first"; } ;;
            digest) ;;
            exit) return "$first" ;;
            *) [ -z "${2-}" ] && say "$kind${first:+ $first}${second:+ $second}" ;;
        esac
    done <<EOF
$1
EOF
}

run_plan() {
    plan=$(cd / && "$python" -I -S -B "$source_dir/tools.py" plan "$level" "${project:--}" "${clients:--}" 2>&1) || return 1
    digest=$(printf '%s\n' "$plan" | sed -n 's/^digest	//p')
}

apply_plan() {
    { (cd / && "$python" -I -S -B "$source_dir/tools.py" apply "$level" "${project:--}" "${clients:--}" "${digest:--}" 2>&1)
      printf 'exit\t%s\n' "$?"; } | while IFS= read -r line; do
        case $line in done"	"*|todo"	"*) printf '%s\n' "$line" >> "$1"; continue ;; esac
        plan_lines "$line" || exit "$?"
    done
}

screen() {
    last_label=
    ui_frame new "$1" "$2"
    if [ -z "$ui" ]; then printf '\n%s\n\n' "$1"; fi
}

quote() {
    printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"
}

todo() {
    left="$left$1	$2$newline"
    case $2 in *"$rerun") covered=1 ;; esac
}

write_rows() {
    column=0
    while IFS='	' read -r folder _; do
        if [ -n "$folder" ] && [ "${#folder}" -gt "$column" ]; then column=${#folder}; fi
    done <<EOF
$writes
EOF
    if [ "$column" -gt 24 ]; then column=0; fi
    shown=$newline
    while IFS='	' read -r folder _; do
        case $shown in *"$newline$folder$newline"*) continue ;; esac
        [ -n "$folder" ] || continue
        shown=$shown$folder$newline
        count=0
        while IFS='	' read -r other _; do
            if [ "$other" = "$folder" ]; then count=$((count + 1)); fi
        done <<EOF
$writes
EOF
        names=
        while IFS='	' read -r other name what; do
            [ "$other" = "$folder" ] || continue
            what=${what%)}
            case $count:$what in 1:*) ;; 'updated '*' completion hook') what='updated completion hook' ;; *' completion hook') what='completion hook' ;; esac
            names=${names:+$names, }$name${what:+ ($what)}
        done <<EOF
$writes
EOF
        fact Writes "$(printf "%-${column}s" "$folder")  $names"
    done <<EOF
$writes
EOF
    case $receipts:$writes in
        1:*' completion hook)'*) fact Writes 'receipts: .fuselier per guidance and skill, .hook per hook' ;;
        1:*) fact Writes 'a .fuselier receipt beside each guidance and skill file' ;;
        *' completion hook)'*) fact Writes 'a .hook receipt per completion hook' ;;
    esac
}

profiles_unchanged() {
    fresh=1
    for i in 1 2; do
        case $picks in *"$i"*) ;; *) continue ;; esac
        target "$i"
        case $newline$scanned in *"$newline$i $rules $(manage_target)$newline"*) ;; *) fresh=; return 1 ;; esac
    done
    fresh=
}

python_command() {
    printf '%s%s %s' "${sudo:+sudo }" "$manager_name" "$manager_tail"
}

choose_project() {
    while :; do
        screen 'Which project should fuselier check?' 7
        say 'fuselier checks one Git project at a time.'
        note 'Leave empty for global setup only.'
        if [ -n "${problem-}" ]; then ui_blank; ui_put "$r" "$problem"; fi
        ui_blank
        ask '' 'Project folder: ' Choose Enter Skip 'empty Enter' || { ui_leave; say 'Cancelled. Nothing changed.'; exit 0; }
        problem=
        case $answer in
            '') project=; return ;;
            '~') answer=$HOME ;;
            '~/'*) answer=$HOME/${answer#'~/'} ;;
            /*) ;;
            *) answer=$start_dir/$answer ;;
        esac
        if ! folder=$(cd -P "$answer" 2>/dev/null && pwd); then problem="No folder at $answer."; continue; fi
        if ! project=$(git -C "$folder" rev-parse --show-toplevel 2>/dev/null); then problem="$folder is not in a Git project."; continue; fi
        if [ "$project" = "$source_dir" ]; then problem='Choose your project, not the fuselier checkout.'; continue; fi
        return
    done
}

if [ "$action" = Install ] && [ -z "$customize" ]; then
    current=
    for file in "$HOME/.fuselier/level" "$HOME/.qcode/level"; do
        if [ -f "$file" ]; then current=$(cat "$file"); break; fi
    done
    case $current in Guided|Balanced|Strict) ;; *) current=Balanced ;; esac
    level=
    if [ -n "$ui" ]; then
        tty=$(stty -g)
        trap 'stty "$tty"; ui_restore' EXIT
        trap 'exit 1' HUP INT TERM
        stty -echo -icanon min 1 time 0
        case $current in Guided) cursor=1 ;; Strict) cursor=3 ;; *) cursor=2 ;; esac
        arrows='Up/Down k/j'
        if [ "$ui" = unicode ]; then arrows='↑/↓ k/j'; fi
        frame=new
        logo_small=1
        picked=
        while [ -z "$picked" ]; do
            printf '%s[?25l' "$e"
            ui_frame "$frame" 'How should fuselier work with you?' 8
            frame=again
            ui_choice "$([ "$cursor" = 1 ] && echo 1)" 1 Guided 'Guidance and on-demand checks, no automatic checks'
            ui_choice "$([ "$cursor" = 2 ] && echo 1)" 2 Balanced 'Warn at completion, block failed commits'
            ui_choice "$([ "$cursor" = 3 ] && echo 1)" 3 Strict 'Also request a stop on failure in supported agents'
            ui_choice "$([ "$cursor" = 4 ] && echo 1)" 4 Customize 'Choose agents, checks and optional steps yourself'
            printf '%s[J' "$e"
            ui_footer Move "$arrows" Pick 1-4 Select Enter Cancel q
            key=$(dd bs=1 count=1 2>/dev/null)
            case $key in
                A|k) cursor=$(((cursor + 2) % 4 + 1)) ;;
                B|j) cursor=$((cursor % 4 + 1)) ;;
                [1-4]) cursor=$key picked=1 ;;
                '') picked=1 ;;
                q|Q|"$(printf '\004')") ui_leave; say 'Cancelled. Nothing changed.'; exit 0 ;;
            esac
        done
        logo_small=
        stty "$tty"
        trap ui_restore EXIT
        trap 'exit 130' HUP INT TERM
        printf '%s[?25h' "$e"
        ui_leave
        case $cursor in 1) level=Guided ;; 2) level=Balanced ;; 3) level=Strict ;; 4) customize=1 ;; esac
    fi
    while [ -z "$level$customize" ]; do
        screen 'How should fuselier work with you?' 8
        set -- Guided 'Guidance and on-demand checks, no automatic checks' \
            Balanced 'Warn at completion, block failed commits' \
            Strict 'Also request a stop on failure in supported agents'
        i=0
        while [ "$#" -gt 0 ]; do
            i=$((i + 1))
            style=
            if [ "$1" = "$current" ]; then style=$bold; fi
            ui_put "$style" "$i $(printf '%-10s' "$1") $2"
            shift 2
        done
        ui_put "$dim" "4 Customize  Choose agents, checks and optional steps yourself"
        ui_blank
        ask '' "Choose 1-4 (Enter keeps $current): " Choose 1-4 Keep Enter || { ui_leave; say 'Cancelled. Nothing changed.'; exit 0; }
        case $answer in
            '') level=$current ;;
            1) level=Guided ;;
            2) level=Balanced ;;
            3) level=Strict ;;
            4) customize=1; break ;;
        esac
    done
fi
if [ "$action" = Install ] && [ -z "$customize" ]; then
    picks=
    case $detected in *1*) picks=1 ;; esac
    case $detected in *2*) picks=${picks}2 ;; esac
    if [ -z "$picks" ]; then
        while :; do
            screen 'Which agent do you use?' 7
            say 'No Claude Code or Codex found.'
            ui_blank
            say '1 Claude Code'
            say '2 Codex'
            say '3 Both'
            ui_blank
            ask '' 'Choose 1-3 (Enter for none): ' Choose 1-3 None Enter || { ui_leave; say 'Cancelled. Nothing changed.'; exit 0; }
            case $answer in '') break ;; 1|2) picks=$answer; break ;; 3) picks=12; break ;; esac
        done
    fi
    clients=
    agents=
    left=
    covered=
    rerun="sh $(quote "$source_dir/install.sh")"
    rerun_customize="$rerun --customize"
    if [ -n "$downloaded" ]; then
        rerun='curl -fsSL https://raw.githubusercontent.com/dimitritholen/fuselier/main/install.sh'
        if ! command -v curl >/dev/null 2>&1; then
            rerun='wget -qO- https://raw.githubusercontent.com/dimitritholen/fuselier/main/install.sh'
            if wget --help 2>&1 | grep -q -e --no-hsts; then rerun='wget -q --no-hsts -O- https://raw.githubusercontent.com/dimitritholen/fuselier/main/install.sh'; fi
        fi
        rerun_customize="$rerun | sh -s -- --customize"
        rerun="$rerun | sh"
    fi
    for i in 1 2; do
        case $picks in *"$i"*) ;; *) continue ;; esac
        name=Claude\ Code
        if [ "$i" = 2 ]; then name=Codex; fi
        case $conflicts$newer in
            *"$i"*) picks=$(printf '%s' "$picks" | tr -d "$i")
                    todo "$name guidance was skipped: its files changed outside fuselier. Review them with:" "$rerun_customize" ;;
        esac
        clients=${clients:+$clients,}$(if [ "$i" = 1 ]; then echo claude; else echo codex; fi)
        agents=${agents:+$agents, }$name
    done
    project=
    asked=
    top=$(git -C "$start_dir" rev-parse --show-toplevel 2>/dev/null || :)
    case $start_dir/ in "$source_dir"/*) top= ;; esac
    if [ -n "$top" ] && [ "$top" != "$source_dir" ]; then project=$top; else asked=1; choose_project; fi
    pending_python=
    python=
    plan=
    while [ -n "$project" ] || [ "$level" != "$current" ]; do
        if find_python "${project:-$source_dir}"; then
            run_plan && break
            problem=$(printf '%s\n' "$plan" | sed -n 's/^fuselier: //p' | tail -n 1)
            problem=${problem:-$(printf '%s\n' "$plan" | tail -n 1)}
            plan=
            if [ -z "$project" ]; then ui_leave; fail "$problem Nothing changed."; fi
            if [ -n "$asked" ]; then choose_project; continue; fi
            todo "Project $(short "$project") was skipped: $problem Fix it, then run:" "cd $(quote "$project") && $rerun"
            project=
            problem=
            continue
        fi
        if python_manager "${project:-$source_dir}"; then pending_python=1; break; fi
        todo 'Python 3.11+ is needed for levels and project checks. Install it, then run:' \
            "$(python_command) && ${project:+cd $(quote "$project") && }$rerun"
        project=
        level=$current
        break
    done
    screen 'Review and confirm' 18
    paging=$ui
    fact Agents "${agents:-none}"
    if [ -n "$plan" ]; then plan_lines "$plan" facts
    else
        fact Level "$level"
        if [ -n "$project" ]; then fact Project "$(short "$project")"; fi
    fi
    if [ -n "$pending_python" ]; then fact Install 'Python 3.11+ with:'; ui_out '' "          $(python_command)"; fi
    for i in 1 2; do
        case $picks in *"$i"*) ;; *) continue ;; esac
        target "$i"
        name=Claude\ Code
        if [ "$i" = 2 ]; then name=Codex; fi
        case $managed:$updates in
            *:*"$i"*) how=" (update to v$release)" ;;
            *"$i"*:*) fact Guidance "$name is up to date"; continue ;;
            *) how= ;;
        esac
        writes="$writes$(short "${rules%/*}")/	${rules##*/}$how	$newline"
        writes="$writes$(short "$skills")/	fuselier-correct	$newline$(short "$skills")/	fuselier-verify	$newline"
        receipts=1
        qcode_removals "$name"
    done
    if [ -n "$plan" ]; then
        while IFS='	' read -r kind first second; do
            [ "$kind" = row ] && [ "$first" = Writes ] || continue
            path=${second% (*}
            writes="$writes${path%/*}/	${path##*/}	${second##* (}$newline"
        done <<EOF
$plan
EOF
    fi
    write_rows
    if [ -n "$removes" ]; then
        ui_blank
        removal_notes
    fi
    if [ -n "$pending_python" ]; then
        ui_blank
        note 'The package manager may ask for an administrator password.'
        if [ -n "$project" ]; then note 'Project tools and checks are listed for approval after Python is installed.'; fi
        if [ "$level" != "$current" ]; then
            case $current:$level in
                Guided:*) effect='Their existing hooks become active again.' ;;
                *:Guided) effect='Their existing hooks stop checking automatically.' ;;
                *) effect="Their existing hooks switch to $level at once." ;;
            esac
            note "$level applies to every project that follows the global level. $effect"
        fi
    fi
    if [ -n "$plan" ]; then
        printf '%s\n' "$plan" | grep -q '^note	' && ui_blank
        while IFS='	' read -r kind first _; do
            if [ "$kind" = note ]; then note "$first"; fi
        done <<EOF
$plan
EOF
        trust=$(printf '%s\n' "$plan" | sed -n 's/^trust	//p')
        if [ -n "$trust" ]; then ui_blank; fact Trust "$trust"; fi
    fi
    paging=
    ui_blank
    ask '' 'Continue? [Y/n] ' Continue 'Y Enter' Cancel n || { ui_leave; say 'Cancelled. Nothing changed.'; exit 0; }
    case $answer in ''|y|Y|yes|Yes) ;; *) say 'Cancelled. Nothing changed.'; exit 0 ;; esac
    screen 'Setting up' 20
    if [ -n "$plan" ]; then
        confirmed=$digest
        run_plan && [ "$digest" = "$confirmed" ] ||
            fail 'The project changed after the summary. Nothing written. Rerun the installer.'
    fi
    profiles_unchanged ||
        fail 'Agent guidance files changed after the summary. Nothing written. Rerun the installer to review them again.'
    written=1
    phase=write
    for i in 1 2; do
        case $picks in *"$i"*) ;; *) continue ;; esac
        target "$i"
        manage_target
    done
    phase=scan
    for i in 1 2; do
        case $picks in *"$i"*) ;; *) continue ;; esac
        target "$i"
        case $(manage_target) in *conflict*) fail "Profile verification failed under $root. Review files and receipts." ;; esac
    done
    finished=
    if [ -n "$picks" ]; then finished="Guidance and skills v$release for $(printf '%s' "$agents" | sed 's/, / and /').$newline"; fi
    if [ -n "$pending_python" ]; then
        say "Installing Python: $(python_command)"
        if install_python && find_python "${project:-$source_dir}"; then
            if run_plan; then
                if [ -n "$project" ]; then
                    screen 'Review the project setup' 14
                    paging=$ui
                    plan_lines "$plan"
                    paging=
                    if [ -n "$declined" ]; then declined= answer=n
                    else
                        ui_blank
                        ask '' 'Continue? [Y/n] ' Continue 'Y Enter' Cancel n || answer=n
                    fi
                    case $answer in ''|y|Y|yes|Yes) screen 'Setting up' 20 ;;
                        *) plan=; todo 'Project setup was skipped. To set it up, run:' "cd $(quote "$project") && $rerun"; project=
                           if [ "$level" != "$current" ]; then run_plan || plan=; fi ;;
                    esac
                fi
            else
                todo "Project setup failed: $(printf '%s\n' "$plan" | tail -n 1) Fix it, then run:" \
                    "${project:+cd $(quote "$project") && }$rerun"
                plan= project=
            fi
        else
            plan=
            todo 'Python 3.11+ could not be installed. Install it, then run:' \
                "$(python_command) && ${project:+cd $(quote "$project") && }$rerun"
            project=
            level=$current
        fi
    fi
    if [ -n "$plan" ]; then
        notes=$(mktemp)
        apply_plan "$notes" || { rm -f "$notes"; fail "Setup stopped. $(printf '%s' "${finished:-Nothing else changed.$newline}" | tr '\n' ' ')Review the lines above and rerun."; }
        while IFS='	' read -r kind first second; do
            case $kind in
                done) finished="$finished$first$newline" ;;
                todo) case $first in
                    hook) todo 'Your own pre-commit hook was kept. To run the checks, add this line after its own checks:' "$(quote "$second") || exit 1" ;;
                    checks) todo 'No checks were detected. To add one, run:' "cd $(quote "$project") && $rerun_customize" ;;
                    client) todo "The ${second%%	*} completion hook was not added: ${second#*	} To add it, run:" \
                              "cd $(quote "$project") && $rerun_customize" ;;
                    tool) todo "${second%%	*} could not be installed. Install it with:" "${second#*	}" ;;
                    blocked) todo "Project setup waits for $second. After installing it, run:" "cd $(quote "$project") && $rerun" ;;
                    missing) todo "Project setup waits for $second. Install it yourself, then run:" "cd $(quote "$project") && $rerun" ;;
                    partial) name=${second%%	*} rest=${second#*	}
                             todo "The $name install stopped halfway. Its files were kept at ${rest%%	*}. To move them aside and retry, run:" \
                                  "mv $(quote "${rest%%	*}") $(quote "${rest#*	}") && cd $(quote "$project") && $rerun" ;;
                    kept) todo 'The existing project approval was kept. To change it, run:' "cd $(quote "$project") && $rerun_customize" ;;
                    esac ;;
            esac
        done < "$notes"
        rm -f "$notes"
    fi
    if [ -z "$project" ] && [ -z "${covered-}" ]; then todo 'No project was set up. To set one up, run this inside it:' "$rerun"; fi
    screen 'Setup finished' 18
    ui_out "$bold" 'Done'
    if [ -n "$finished" ]; then printf '%s' "$finished" | while IFS= read -r line; do ui_put '' "  $line"; done
    else ui_put '' '  Nothing changed.'; fi
    if [ -n "$left" ]; then
        ui_blank
        ui_out "$bold" 'Left for you'
        printf '%s' "$left" | while IFS='	' read -r why command; do
            ui_put "$dim" "  $why"
            ui_out '' "  $command"
        done
    fi
    ui_blank
    ui_out "$bold" 'Next'
    if [ -n "$agents" ]; then
        start=$(printf '%s' "$clients" | sed 's/,/ or /')
        if [ -n "$project" ]; then
            ui_put '' "  Open the project and start $start:"
            ui_out '' "  cd $(quote "$project")"
        else ui_put '' "  Restart $start to load the guidance."; fi
        ui_put '' '  Then try: "Use fuselier-verify on my latest change. What could break for a user, and what can you check here?"'
    else
        ui_put '' '  Rerun the installer after you install Claude Code or Codex:'
        ui_out '' "  $rerun"
    fi
    ui_blank
    note 'More options: rerun the installer and choose 4 Customize.'
    exit 0
fi

selected=
cursor=1
tty=
if [ -t 0 ] && [ -t 1 ]; then
    tty=$(stty -g)
    trap 'stty "$tty"; ui_restore' EXIT
    trap 'exit 1' HUP INT TERM
    stty -echo -icanon min 1 time 0
fi
heading="$action fuselier v$release for this user, across projects."
frame=new
while :; do
    if [ -n "$ui" ]; then
        printf '%s[?25l' "$e"
        ui_frame "$frame" "$heading" 9 'Guidance and skills only.'
        frame=again
    else
        if [ -n "$tty" ]; then printf '\033[2J\033[H'; fi
        printf '%s\n%s\n' "$heading" 'Guidance and skills only.'
    fi
    i=0
    for label in 'Claude Code' Codex 'Google Antigravity' 'Pi coding agent' OpenCode 'Orca mode (check agents above)'; do
        i=$((i + 1))
        pointer=' '
        [ "$cursor" -ne "$i" ] || pointer='>'
        case $selected in *"$i"*) mark=x ;; *) mark=' ' ;; esac
        case $detected in *"$i"*) status=detected ;; *) status='not detected' ;; esac
        if [ "$action" = Uninstall ]; then status='no receipt'; fi
        scope=
        case $managed in *"$i"*) scope=direct ;; esac
        case $via_orca in *"$i"*) scope="$scope Orca" ;; esac
        if [ "$i" = 6 ] && [ -n "$via_orca" ]; then status='Orca installed'; fi
        if [ -n "$scope" ]; then
            if [ "$action" = Uninstall ]; then status="installed $scope"
            else
                status="$status / $scope"
                case $updates in *"$i"*) status="$status update available" ;; *) status="$status up to date" ;; esac
                case $newer in *"$i"*) status='newer version installed' ;; esac
            fi
        fi
        case $conflicts in *"$i"*) status='conflict - review required' ;; esac
        if [ -n "$ui" ]; then
            ui_row "${pointer#' '}" "${mark#' '}" "$i" "$label" "$status"
        else
            printf '%s %d [%s] %-34s %s\n' "$pointer" "$i" "$mark" "$label" "$status"
        fi
    done
    [ -z "$ui" ] || ui_blank
    if [ "$selected" = 6 ]; then
        if [ -n "$ui" ]; then ui_put "$g" 'Choose an Orca agent too.'; else printf 'Choose an Orca agent too.\n'; fi
    fi
    if [ "$action" = Install ]; then note 'Leave all blank to skip profiles and go to optional setup.'; fi
    if [ -n "$ui" ]; then
        printf '%s[J' "$e"
        arrows='Up/Down k/j'
        if [ "$ui" = unicode ]; then arrows='↑/↓ k/j'; fi
        ui_footer Move "$arrows" Toggle 'Space 1-6' Review Enter Cancel q
    else
        printf 'Up/Down or k/j move | Space or 1-6 toggle | Enter review | q cancel\n'
    fi
    if [ -n "$tty" ]; then
        key=$(dd bs=1 count=1 2>/dev/null)
    else
        IFS= read -r key || { printf 'Cancelled. Profiles unchanged.\n'; exit 0; }
    fi
    case $key in
        A|k) cursor=$(((cursor + 4) % 6 + 1)) ;;
        B|j) cursor=$((cursor % 6 + 1)) ;;
        [1-6]|' '|x)
            case $key in [1-6]) cursor=$key ;; esac
            case $selected in
                *"$cursor"*) selected=${selected%"$cursor"*}${selected#*"$cursor"} ;;
                *) selected=$selected$cursor ;;
            esac ;;
        '') if [ "$selected" != 6 ]; then break; fi ;;
        q|Q|"$(printf '\004')") ui_leave; say 'Cancelled. Profiles unchanged.'; exit 0 ;;
    esac
done
if [ -n "$tty" ]; then
    stty "$tty"
    trap - EXIT HUP INT TERM
    if [ -n "$styled" ]; then
        trap ui_restore EXIT
        trap 'exit 130' HUP INT TERM
        printf '%s[?25h' "$e"
    fi
fi
[ "$action" = Install ] || [ -n "$selected" ] || { ui_leave; say 'No profiles selected. Nothing changed.'; exit 0; }

release_ids=
for phase in owners review write; do
    [ -n "$selected" ] || break
    case $phase in
        review) ui_frame new 'Review the profile changes below' 30 ;;
        write) if [ "$action" = Install ]; then
                   reviewed=$removes
                   profile_removals
                   [ "$removes" = "$reviewed" ] ||
                       fail 'Old QCode files changed after the review. Nothing written. Rerun the installer to review them again.'
               fi
               if [ -n "$ui" ]; then ui_frame new 'Profile summary (unselected profiles skipped)' 30
               else printf 'Profile summary (unselected profiles skipped)\n'; fi ;;
    esac
    i=0
    for label in 'Claude Code' Codex 'Google Antigravity' 'Pi coding agent' OpenCode; do
        i=$((i + 1))
        case $selected in *"$i"*) ;; *) continue ;; esac
        target "$i"
        case $selected in *6*) owner=o$owner ;; esac
        if [ "$phase" = owners ]; then release_ids="$release_ids $owner"; continue; fi
        if [ "$action" = Install ]; then
            case $detected in *"$i"*) status=detected ;; *) status='not detected' ;; esac
            if [ -n "$ui" ]; then ui_put "$bold" "$label$off$dim  $status before setup"
            else printf '%s - %s before setup\n' "$label" "$status"; fi
        elif [ -n "$ui" ]; then ui_put "$bold" "$label"
        fi
        manage_target
    done
    if [ "$phase" = review ]; then
        ui_blank
        if [ "$action" = Install ]; then profile_removals; removal_notes; fi
        case $selected in *6*) note 'Orca mode only: uses the selected agent profiles.'
                               note 'Those profiles are also visible outside Orca.' ;; esac
        case $selected in *2*) note 'Codex skills are also visible to Pi, Antigravity and OpenCode.' ;; esac
        case $selected in *3*) note 'Antigravity uses the shared .gemini profile across its local clients.' ;; esac
        case $selected in *[15]*) note 'OpenCode can read Claude skills.'
                                  note 'Without rules of its own, OpenCode falls back to Claude rules.' ;; esac
        question='Remove listed registrations and owned content? '
        if [ "$action" = Install ]; then question="Apply listed installs and updates to v$release, including shared changes? "; fi
        ui_blank
        ask "$question" 'Type yes to apply: ' Apply 'yes Enter' Cancel Enter && [ "$answer" = yes ] ||
            { say 'Cancelled. Profiles unchanged.'; exit 0; }
    fi
done
if [ "$action" = Install ]; then
    phase=scan
    for i in 1 2 3 4 5; do
        case $selected in *"$i"*) ;; *) continue ;; esac
        target "$i"
        case $(manage_target) in *conflict*) fail "Profile verification failed under $root. Review files and receipts." ;; esac
    done
    result='Profiles skipped'
    if [ -n "$selected" ]; then
        result='Selected profiles verified on disk'
        ui_blank
    else
        ui_frame new 'Optional setup' 6
    fi
    ui_put "$g" "$result."
    note 'Agent loading is untested.'
    ui_blank
    say 'Optional setup: session controls, levels, project tools, checks and launching a session.'
    note 'It needs Python 3.11+.'
    ui_blank
    if ask '' '1 Continue | Enter finish: ' Continue '1 Enter' Finish Enter && [ "$answer" = 1 ]; then setup_tools
    else ui_frame new Finished 6; say 'Optional setup skipped.'; fi
    ui_blank
    ui_put "$g" "$result."
    say 'Restart your agent and review any hook approvals.'
    say 'Run claude or codex as usual.'
    note 'For session controls, rerun the installer and choose Launch a session.'
else
    ui_blank
    say 'Uninstall finished.'
    note 'Start a fresh agent session to load changes.'
fi
}

fuselier_download() {
    repo=https://github.com/dimitritholen/fuselier
    ref=${FUSELIER_REF:-main}
    stop() {
        printf '%s\n' "$1" "Nothing changed." >&2
        exit 1
    }
    case $ref in -*|/*|*..*|*//*|*/|*[!A-Za-z0-9._/-]*) stop "FUSELIER_REF is not a branch name: $ref" ;; esac
    if ! (: </dev/tty) 2>/dev/null; then
        stop 'fuselier asks its questions in a terminal, and none is available here. Run the command in a terminal window.'
    fi
    if command -v curl >/dev/null 2>&1; then fetch='curl -fsSL --proto =https --tlsv1.2 -o'
    elif command -v wget >/dev/null 2>&1; then
        fetch='wget -q -O'
        if wget --help 2>&1 | grep -q -e --no-hsts; then fetch='wget -q --no-hsts -O'; fi
    else stop 'fuselier needs curl or wget to download. Install one of them, or clone the repository and run install.sh.'
    fi
    command -v tar >/dev/null 2>&1 || stop 'fuselier needs tar to unpack the download. Install it and run the command again.'
    tmp=$(mktemp -d "${TMPDIR:-/tmp}/fuselier.XXXXXX") || stop 'Could not create a temporary folder.'
    trap 'rm -rf "$tmp"' EXIT
    trap 'exit 130' HUP INT TERM
    printf 'Downloading fuselier (%s) from %s\n' "$ref" "$repo"
    $fetch "$tmp/fuselier.tar.gz" "$repo/archive/refs/heads/$ref.tar.gz" ||
        stop "Download failed: $repo/archive/refs/heads/$ref.tar.gz"
    mkdir "$tmp/src"
    tar -xzf "$tmp/fuselier.tar.gz" -C "$tmp/src" || stop 'Could not unpack the download.'
    for dir in "$tmp/src"/*; do break; done
    [ -f "$dir/install.sh" ] && [ -f "$dir/tools.py" ] || stop 'The download is incomplete.'
    status=0
    FUSELIER_ARCHIVE_REF=$ref sh "$dir/install.sh" "$@" </dev/tty || status=$?
    exit "$status"
}

fuselier() {
    case $0 in install.sh|*/install.sh) if [ -f "$0" ]; then fuselier_install "$@"; return; fi ;; esac
    fuselier_download "$@"
}

fuselier "$@"
}
