if ($PSCommandPath -notlike '*\install.ps1') {
    & {
        $ErrorActionPreference = 'Stop'
        $ProgressPreference = 'SilentlyContinue'
        $repo = 'https://github.com/dimitritholen/fuselier'
        $ref = if ($env:FUSELIER_REF) { $env:FUSELIER_REF } else { 'main' }
        if ($ref -notmatch '^[A-Za-z0-9._][A-Za-z0-9._/-]*$' -or $ref -match '\.\.|//|/$') {
            throw "FUSELIER_REF is not a branch name: $ref. Nothing changed."
        }
        if ([Console]::IsInputRedirected) {
            throw 'fuselier asks its questions in a terminal, and input here is redirected. Run the command in a PowerShell window. Nothing changed.'
        }
        $shell = Join-Path $PSHOME $(if ($PSVersionTable.PSEdition -eq 'Core') { 'pwsh.exe' } else { 'powershell.exe' })
        $archive = "$repo/archive/refs/heads/$ref.zip"
        $tmp = Join-Path ([IO.Path]::GetTempPath()) "fuselier-$([Guid]::NewGuid().ToString('N').Substring(0, 12))"
        $protocols = [Net.ServicePointManager]::SecurityProtocol
        $marker = $env:FUSELIER_ARCHIVE_REF, $env:FUSELIER_ARCHIVE_START, $env:FUSELIER_ARCHIVE_POLICY
        try {
            [void][IO.Directory]::CreateDirectory($tmp)
            Write-Host "Downloading fuselier ($ref) from $repo"
            [Net.ServicePointManager]::SecurityProtocol = $protocols -bor [Net.SecurityProtocolType]::Tls12
            try { Invoke-WebRequest -UseBasicParsing -Uri $archive -OutFile "$tmp\fuselier.zip" }
            catch { throw "Download failed: $archive. $($_.Exception.Message) Nothing changed." }
            try {
                Add-Type -AssemblyName System.IO.Compression.FileSystem
                [IO.Compression.ZipFile]::ExtractToDirectory("$tmp\fuselier.zip", "$tmp\src")
            } catch { throw "Could not unpack the download. $($_.Exception.Message) Nothing changed." }
            $dir = @(Get-ChildItem -LiteralPath "$tmp\src" -Directory) | Select-Object -First 1
            if (!$dir -or !(Test-Path -LiteralPath "$($dir.FullName)\install.ps1") -or !(Test-Path -LiteralPath "$($dir.FullName)\tools.py")) {
                throw 'The download is incomplete. Nothing changed.'
            }
            $env:FUSELIER_ARCHIVE_REF = $ref
            $env:FUSELIER_ARCHIVE_START = if ($PWD.Provider.Name -eq 'FileSystem') { $PWD.ProviderPath }
            $env:FUSELIER_ARCHIVE_POLICY = $env:PSExecutionPolicyPreference
            & $shell -NoProfile -ExecutionPolicy Bypass -File "$($dir.FullName)\install.ps1" @args
            if ($LASTEXITCODE) { throw "fuselier setup stopped with exit code $LASTEXITCODE." }
        } finally {
            $env:FUSELIER_ARCHIVE_REF, $env:FUSELIER_ARCHIVE_START, $env:FUSELIER_ARCHIVE_POLICY = $marker
            [Net.ServicePointManager]::SecurityProtocol = $protocols
            Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
        }
    } @args
    return
}
$ErrorActionPreference = 'Stop'
$ui = $null
$styled = $false
$wrap = $false
$dim = $bold = ''
$tints = @{}
$used = 0
$pinned = $false
$paging = $false
$written = $false
$declined = $false
$esc = [char]27
$off = "$esc[0m"
$downloaded = $env:FUSELIER_ARCHIVE_REF
if ($downloaded -and $env:FUSELIER_ARCHIVE_START) { Set-Location -LiteralPath $env:FUSELIER_ARCHIVE_START }
if ($downloaded) { $env:PSExecutionPolicyPreference = $env:FUSELIER_ARCHIVE_POLICY }
$env:FUSELIER_ARCHIVE_REF = $env:FUSELIER_ARCHIVE_START = $env:FUSELIER_ARCHIVE_POLICY = $null

function Update-FuselierSize {
    $script:cols = [Console]::WindowWidth
    $script:rows = [Console]::WindowHeight
    $script:width = [Math]::Max($cols - 1, 20)
    $script:pad = ''
    if ($cols -lt 60 -or $rows -lt 18) { return $false }
    $script:width = [Math]::Min($cols - 2, 72)
    $script:pad = ' ' * [Math]::Floor(($cols - $width) / 2)
    $true
}

function Initialize-FuselierUi {
    if ([Console]::IsInputRedirected -or [Console]::IsOutputRedirected) { return }
    $script:wrap = $true
    if (!(Update-FuselierSize) -or $env:NO_COLOR -or $env:TERM -eq 'dumb' -or !$Host.UI.SupportsVirtualTerminal) {
        $script:width = [Math]::Max($cols - 1, 20)
        $script:pad = ''
        return
    }
    $script:ui = if ($env:WT_SESSION -or $env:TERM_PROGRAM) { 'unicode' } else { 'ascii' }
    $script:styled = $true
    $script:dim = "$esc[38;2;140;140;150m"
    $script:bold = "$esc[1m"
    $script:bar = "$esc[48;2;58;58;66m"
    $script:tints = @{ n = "$esc[38;2;92;108;184m"; g = "$esc[38;2;227;177;64m"; o = "$esc[38;2;243;137;29m"; r = "$esc[38;2;219;37;46m" }
    $script:marker, $script:check, $script:arrows = if ($ui -eq 'unicode') { [char]0x25B6, [char]0x2713, "$([char]0x2191)/$([char]0x2193) k/j" }
        else { '>', 'x', 'Up/Down k/j' }
}

function Write-FuselierRaw([string]$Text) { Write-Host $Text -NoNewline }

function Write-FuselierOut([string]$Text, [string]$Style) {
    if ($paging -and $used -ge $rows - 3) {
        $script:paging = $false
        Write-FuselierRaw "$pad${bold}Enter shows more, q cancels $off"
        if ([Console]::ReadLine() -in 'q', 'n', $null) {
            if (!$written) { Write-FuselierLine ''; Write-FuselierLine 'Cancelled. Nothing changed.'; exit 0 }
            Write-Host ''
            $script:declined = $true
        } else {
            Write-FuselierRaw "$esc[H$esc[J"
            $script:used = 0
            $script:paging = $true
        }
    }
    if ($declined) { return }
    if ($ui) { Write-FuselierRaw "$pad$Style$Text$off$esc[K`n" } else { Write-Host $Text }
    $script:used++
}

function Write-FuselierLine([string]$Text, [string]$Style = '', [string]$Split = ' ') {
    if (!$wrap -or $Text.Contains($esc) -or $Text.Length -le $width) { Write-FuselierOut $Text $Style; return }
    $indent = ' ' * ($Text.Length - $Text.TrimStart(' ').Length)
    $room = $width - $indent.Length
    $line = ''
    foreach ($word in $Text.Split([char[]]$Split, [StringSplitOptions]::RemoveEmptyEntries)) {
        if ($word.Length -gt $room -and $word.StartsWith("$env:USERPROFILE\", [StringComparison]::OrdinalIgnoreCase)) {
            $word = '~' + $word.Substring($env:USERPROFILE.Length)
        }
        if ($word.Length -gt $room) {
            if ($line) { Write-FuselierOut "$indent$line" $Style }
            $line = ''
            foreach ($part in [regex]::Matches($word, '[^\\/]+[\\/]?|[\\/]') | ForEach-Object Value) {
                if ($line -and $line.Length + $part.Length -gt $room) { Write-FuselierOut "$indent$line" $Style; $line = '' }
                $line += $part
            }
        } elseif ($line -and $line.Length + 1 + $word.Length -gt $room) {
            Write-FuselierOut "$indent$line" $Style
            $line = $word
        } else { $line = if ($line) { "$line $word" } else { $word } }
    }
    Write-FuselierOut "$indent$line" $Style
}

function Write-FuselierNote([string]$Text) { Write-FuselierLine $Text $dim }

function Write-FuselierCenter([string]$Text, [string]$Style) {
    Write-FuselierRaw "$(' ' * [Math]::Max(0, [Math]::Floor(($cols - $Text.Length) / 2)))$Style$Text$off$esc[K`n"
    $script:used++
}

function Show-FuselierFrame([string]$Prompt, [int]$Body, [switch]$Again, [string]$Detail) {
    if (!$ui) { return }
    if (!(Update-FuselierSize)) { $script:ui = $null; return }
    if ($Again) { Write-FuselierRaw "$esc[H" }
    else { Write-FuselierRaw "$esc[$rows;1H$("`n" * $rows)$esc[H" }
    $script:used = 0
    Write-FuselierCenter '' ''
    $logo = $null
    if ($Body + 14 -le $rows -and $Body + 21 -gt $rows -and $script:logoSmall) {
        $logo = '........f6........|     g    ', '......c03fc0......|    ngn   ', '..f4ff3fe43fffe6..|  nnngnnn ',
            'b0ffcffffffff9ff46| nnngggnnn', 'f8fffff61bf6ffffe7| nnnngnnnn', '..c70909090909f801|  gnnnnngg',
            '..0854e4e4e4c201..|  gorrrog '
    }
    if ($Body + 21 -le $rows) {
        $logo = '................e4|         g', '..............b0ff46|        ggg', '..............38ff07|        ggg',
            '..........c0e41a1b13e4c0|      nngggnn', '......f4ffffffffc0ffffffffe6|    nnnnngnnnnn',
            '....fcffffb2e4e0ffc4e054fffff7|   nnngggggggnnn', '..b8ffffc0e0ffffffffffc4c0ffff47|  nnngggggggggnnn',
            '..fcffff0919ffffffffff0b09fffff7|  nnngggggggggnnn', '..ffffffff3c1b19ff0b1b27ffffffff|  nnnngggggggnnnn',
            '38ffffffffffffff09ffffffffffffff27| nnnnnnnngnnnnnnnn', '..b84709191b3b3f3f3f1f1b0b09b847|  ggnnnnnnnnnnngg',
            '....bf40..................807e|   gg         gg', '....0833c4c0..........c0e05e01|   gggo     oggg',
            '........323b36e6e4f4361f16|     orrrrrrro'
    }
    if ($logo) {
        $art = ($logo | ForEach-Object { $_.Split('|')[0].Length / 2 } | Measure-Object -Maximum).Maximum
        foreach ($row in $logo) {
            $cells, $tones = $row.Split('|')
            $line = ' ' * [Math]::Floor(($cols - $art) / 2)
            for ($i = 0; $i -lt $cells.Length / 2; $i++) {
                $cell = $cells.Substring($i * 2, 2)
                if ($cell -eq '..') { $line += ' '; continue }
                $dots = [Convert]::ToInt32($cell, 16)
                $glyph = if ($ui -eq 'unicode') { [char](0x2800 + $dots) }
                    else { ' .:#'[[Math]::Floor(([Convert]::ToString($dots, 2) -replace '0').Length / 3 + 1)] }
                $line += "$($tints[[string]$tones[$i + 1]])$glyph$off"
            }
            Write-FuselierRaw "$line$esc[K`n"
        }
        $script:used += $logo.Count
    }
    Write-FuselierCenter 'fuselier' $bold
    Write-FuselierCenter "v$release" $dim
    Write-FuselierCenter '' ''
    Write-FuselierCenter $Prompt $dim
    if ($Detail) { Write-FuselierCenter $Detail $dim }
    Write-FuselierCenter '' ''
}

function Show-FuselierFooter([string[]]$Hints) {
    if (!$Hints) { return }
    $line = (0..($Hints.Count / 2 - 1) | ForEach-Object { "$($Hints[$_ * 2]) $dim$($Hints[$_ * 2 + 1])$off" }) -join " $dim|$off "
    if ($used + 1 -lt $rows) {
        Write-FuselierRaw "${esc}7$esc[$rows;1H$pad$line$esc[K${esc}8"
        $script:pinned = $true
    } else {
        Write-FuselierRaw "`n$pad$line$esc[K"
        $script:used++
    }
}

function Clear-FuselierFooter([switch]$Leave) {
    if (!$pinned) { return }
    if ($Leave) { Write-FuselierRaw "$esc[$rows;1H$esc[2K" }
    else { Write-FuselierRaw "${esc}7$esc[$rows;1H$esc[2K${esc}8" }
    $script:pinned = $false
}

function Read-FuselierAnswer([string]$Lead, [string]$Prompt, [string[]]$Hints) {
    if (!$ui) {
        if ($wrap -and $Lead) { Write-FuselierLine $Lead.TrimEnd(); $Lead = '' }
        Write-Host "$Lead$Prompt" -NoNewline
        return [Console]::ReadLine()
    }
    if ($Lead) { Write-FuselierLine $Lead.TrimEnd() }
    Write-FuselierRaw "$pad$bold$Prompt$off"
    $script:used++
    Show-FuselierFooter $Hints
    if ($Hints -and !$pinned) { Write-FuselierRaw "$esc[1A$esc[$($pad.Length + $Prompt.Length + 1)G" }
    try { [Console]::ReadLine() } finally { Clear-FuselierFooter }
}

function Write-FuselierChange([string]$Change, [string]$Path, [string]$Separator = ': ') {
    if (!$ui) { Write-FuselierLine "$Change$Separator$Path"; return }
    if ($Change.Length + $Path.Length + 4 -gt $width -and $Path.StartsWith("$env:USERPROFILE\", [StringComparison]::OrdinalIgnoreCase)) {
        $Path = '~' + $Path.Substring($env:USERPROFILE.Length)
    }
    if ($Change.Length + $Path.Length + 4 -le $width) { Write-FuselierOut "  $dim$Change$off  $Path" ''; return }
    Write-FuselierOut "  $Change" $dim
    Write-FuselierLine "    $Path"
}

function Show-FuselierChoice([bool]$Focus, [int]$Number, [string]$Label, [string]$Text) {
    $base, $lead, $soft = if ($Focus) { "$off$bar$bold", "$marker ", "$bar$dim" } elseif ($Number -eq 4) { "$off$dim", '  ', $dim } else { $off, '  ', $dim }
    $room = $width - 15
    $shown = if ($Text.Length -gt $room) { '' } else { $Text }
    Write-FuselierRaw "$pad$base$lead$Number $($Label.PadRight(10)) $soft$($shown.PadRight($room))$off$esc[K`n"
    $script:used++
    if (!$shown) {
        Write-FuselierRaw "$pad$base$(' ' * 15)$soft$($Text.PadRight($room))$off$esc[K`n"
        $script:used++
    }
}

function Show-FuselierRow([bool]$Focus, [bool]$Checked, [int]$Number, [string]$Label, [string]$Status) {
    $base, $lead, $soft = if ($Focus) { "$off$bar$bold", "$marker ", "$bar$dim" } else { $off, '  ', $dim }
    $mark = if ($Checked) { "[$($tints.g)$check$base]" } else { '[ ]' }
    $room = $width - 42
    $text, $desc = if ($Status.Length -gt $room) { '', $Status } else { $Status, '' }
    Write-FuselierRaw "$pad$base$lead$Number  $mark  $($Label.PadRight(32))$off$soft$($text.PadRight($room))$off$esc[K`n"
    $script:used++
    if ($desc) {
        Write-FuselierRaw "$pad$base$(' ' * 10)$soft$($desc.PadRight($width - 10))$off$esc[K`n"
        $script:used++
    }
}

function Read-FuselierKey {
    $ctrlC = [Console]::TreatControlCAsInput
    [Console]::TreatControlCAsInput = $true
    try { [Console]::ReadKey($true) } finally { [Console]::TreatControlCAsInput = $ctrlC }
}

function Restore-FuselierTerminal {
    if (!$styled) { return }
    Clear-FuselierFooter -Leave
    Write-FuselierRaw "$off$esc[?25h"
}

function Find-FuselierPython([string]$Root) {
    foreach ($exe in (Get-Command python.exe,python3.exe -All -CommandType Application -ErrorAction SilentlyContinue)) {
        if ($exe.Source.StartsWith("$Root\", [StringComparison]::OrdinalIgnoreCase) -or
            $exe.Source -like '*\WindowsApps\python*.exe') { continue }
        & $exe.Source -I -S -c 'import sys; sys.exit(sys.version_info < (3, 11))'
        if ($LASTEXITCODE -eq 0) { return $exe.Source }
    }
}

function Start-FuselierTools([string]$Project) {
    $root = if (!$Project -or $Project -eq ':commands') { $PSScriptRoot } else { (Get-Item -LiteralPath $Project -Force).FullName }
    if (![IO.Directory]::Exists($root)) { throw 'Choose a Git project directory.' }
    Push-Location -LiteralPath $env:SystemRoot
    try {
        foreach ($attempt in 1,2) {
            $found = Find-FuselierPython $root
            if ($found) {
                if (!$Project) {
                    Write-FuselierLine "Verified Python 3.11+ at $found"
                    $wizard = '-I','-S','-B','-X','utf8',"$PSScriptRoot\tools.py"
                    if ([Console]::IsInputRedirected) {
                        $OutputEncoding = [Text.UTF8Encoding]::new($false)
                        [Console]::In.ReadToEnd() | & $found @wizard
                    } else { & $found @wizard }
                } elseif ($Project -eq ':commands') { & $found -I -S "$PSScriptRoot\checks.py" commands }
                else { & $found -I -S -B "$PSScriptRoot\tools.py" $root }
                if ($LASTEXITCODE) { throw 'Check tool setup results above and retry.' }
                return
            }
            $manager = Get-Command winget.exe -CommandType Application -ErrorAction SilentlyContinue
            if ($attempt -eq 2 -or !$manager -or $manager.Source.StartsWith("$root\", [StringComparison]::OrdinalIgnoreCase)) {
                if ($Project) { throw 'Need Python 3.11+ for checks. Install it or refresh PATH and retry.' }
                Write-FuselierLine 'Optional setup skipped.'
                Write-FuselierNote 'Install Python 3.11+ or refresh PATH, then reopen PowerShell.'
                Write-FuselierNote 'Rerun the installer and leave the profiles blank.'
                return
            }
            $options = 'install','--exact','--source','winget','--id','Python.Python.3.13','--no-upgrade','--scope','user'
            Show-FuselierFrame 'Optional setup' 8
            Write-FuselierLine 'Optional setup needs Python 3.11+.'
            Write-FuselierNote 'Install it for this user with:'
            Write-FuselierLine ''
            Write-FuselierLine "$($manager.Source) $options"
            Write-FuselierLine ''
            if ((Read-FuselierAnswer '' 'Type yes to install: ' 'Install','yes Enter','Decline','Enter') -cne 'yes') {
                Write-FuselierLine 'Python installation declined.'; Write-FuselierLine 'Optional setup skipped.'
                return
            }
            & $manager.Source @options
            if ($LASTEXITCODE) { throw 'Python installation failed. Optional setup skipped. Review WinGet output.' }
        }
    } finally { Pop-Location }
}
if ($args.Count -eq 2 -and $args[0] -eq '--tools') {
    if ($downloaded) { throw '--tools needs a fuselier clone. Clone the repository and run .\install.ps1 --tools from it.' }
    Start-FuselierTools $args[1]; return
}
$customize = $args.Count -eq 1 -and $args[0] -eq '--customize'
$action = if ($args.Count -eq 1 -and $args[0] -eq '--uninstall') { 'Uninstall' }
    elseif ($args.Count -and !$customize -and $downloaded) { throw 'Global setup takes --customize, --uninstall or no arguments.' }
    elseif ($args.Count -and !$customize) { throw 'Global setup takes --customize or no arguments. Run .\install.ps1 or .\uninstall.ps1.' }
    else { 'Install' }
$startDir = (Get-Location).ProviderPath
if (!$env:USERPROFILE) { throw 'Run this installer from Windows PowerShell or PowerShell on Windows.' }
Initialize-FuselierUi
try {

$profileHome = $env:USERPROFILE
$claude = if ($env:CLAUDE_CONFIG_DIR) { $env:CLAUDE_CONFIG_DIR } else { "$profileHome\.claude" }
$codex = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { "$profileHome\.codex" }
$pi = if ($env:PI_CODING_AGENT_DIR) { $env:PI_CODING_AGENT_DIR } else { "$profileHome\.pi\agent" }
$openCode = if ($env:OPENCODE_CONFIG_DIR) { $env:OPENCODE_CONFIG_DIR }
    elseif ($env:XDG_CONFIG_HOME) { "$env:XDG_CONFIG_HOME\opencode" } else { "$profileHome\.config\opencode" }
$utf8 = [Text.UTF8Encoding]::new($false, $true)

function Get-FuselierDigest([string]$Text) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { [BitConverter]::ToString($sha.ComputeHash($utf8.GetBytes($Text))).Replace('-', '').ToLowerInvariant() }
    finally { $sha.Dispose() }
}

function Assert-FuselierPath([string]$Path) {
    if ($Path -notmatch '^[a-z]:[\\/]') { throw "Expected an absolute local path: $Path" }
    $leaf = $Path
    while ($Path) {
        $item = Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
        if ($item -and $item.PSIsContainer -eq ($Path -eq $leaf)) { throw "Unexpected path type: $Path" }
        if ($item -and ($item.LinkType -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint))) {
            throw "Refusing link: $Path"
        }
        $Path = [IO.Path]::GetDirectoryName($Path)
    }
}

$codexFile = if ((Get-Item -LiteralPath "$codex\AGENTS.override.md" -Force -ErrorAction SilentlyContinue).Length) { 'AGENTS.override.md' } else { 'AGENTS.md' }
$piFile = 'AGENTS.md'
foreach ($candidate in 'AGENTS.override.md','AGENTS.md','AGENTS.MD','CLAUDE.md','CLAUDE.MD') {
    if (Test-Path -LiteralPath "$pi\$candidate" -PathType Leaf) { $piFile = $candidate; break }
}
$labels = 'Claude Code','Codex','Google Antigravity','Pi coding agent','OpenCode','Orca mode (check agents above)'
$roots = $claude,$codex,"$profileHome\.gemini",$pi,$openCode
$files = 'CLAUDE.md',$codexFile,'AGENTS.md',$piFile,'AGENTS.md'
foreach ($root in $roots + "$profileHome\.agents") {
    if ($root -match '\p{Cc}') {
        throw "fuselier does not accept line breaks, tabs or other control characters in profile paths: $($root -replace '\p{Cc}', '?'). Nothing changed."
    }
}
$targets = foreach ($i in 1..5) {
    $root = $roots[$i-1]
    $skills = if ($i -eq 2) { "$profileHome\.agents\skills" } elseif ($i -eq 3) { "$root\config\skills" } else { "$root\skills" }
    @{
        Owner = "$i-$(Get-FuselierDigest $root)"
        Paths = @("$root\$($files[$i-1])", "$skills\fuselier-correct\SKILL.md", "$skills\fuselier-verify\SKILL.md")
    }
}
$sources = "$PSScriptRoot\AGENTS.md","$PSScriptRoot\.agents\skills\fuselier-correct\SKILL.md","$PSScriptRoot\.agents\skills\fuselier-verify\SKILL.md"

$release = [int]([regex]::Match([IO.File]::ReadAllText($sources[0]), '## fuselier coding rules \(v(\d+)\)').Groups[1].Value)
if (!$release) { throw 'Missing fuselier version.' }
$revision = ''
if ($action -eq 'Install' -and !$downloaded) {
    $git = (Get-Command git -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source
    if (!$git -or $env:GIT_DIR -or $env:GIT_WORK_TREE -or !(Test-Path -LiteralPath "$PSScriptRoot\.git")) {
        Write-FuselierNote 'No native fuselier Git checkout. Using bundled files offline.'
    } else {
        $refs = @(& $git -C $PSScriptRoot for-each-ref '--format=%(objectname) %(refname)' refs/fuselier/releases refs/tags)
        $url = if ('origin' -in @(& $git -C $PSScriptRoot remote)) { & $git -C $PSScriptRoot remote get-url origin }
        if (!$url) { Write-FuselierNote 'No origin. Checking local fuselier release tags only.' }
        elseif ($url -notmatch '^(https://|[a-z]:[\\/])' -or $url -match '^https://[^/]*@') {
            Write-FuselierNote 'Use an HTTPS or absolute local origin. Checking local releases only.'
        } else {
            Write-FuselierNote "Checking fuselier origin $url"
            $promptSetting = $env:GIT_TERMINAL_PROMPT
            try {
                $env:GIT_TERMINAL_PROMPT = '0'
                $remote = & { $ErrorActionPreference = 'Continue'; & $git -C $PSScriptRoot ls-remote --refs origin 'refs/tags/fuselier-v*' 2>$null }
                if ($LASTEXITCODE) { Write-FuselierNote 'Origin unavailable. Checking local releases only.' }
                else { $refs += $remote }
            } finally { $env:GIT_TERMINAL_PROMPT = $promptSetting }
        }
        $latest = $release
        foreach ($ref in $refs) {
            if ($ref -cmatch '^([0-9a-f]{40,64})\s+refs/(?:fuselier/releases|tags)/fuselier-v([1-9][0-9]{0,8})$' -and [int]$Matches[2] -gt $latest) {
                $latest = [int]$Matches[2]
                $candidate = $Matches[1]
            }
        }
        if ($latest -gt $release) {
            & { $ErrorActionPreference = 'Continue'; & $git -C $PSScriptRoot cat-file -e "$candidate^{commit}" 2>$null }
            $fetch = $LASTEXITCODE -ne 0
            Show-FuselierFrame 'New release' 6
            Write-FuselierLine "fuselier v$latest is available $(if ($fetch) { 'from origin' } else { 'locally' })."
            Write-FuselierNote "Commit $candidate"
            Write-FuselierLine ''
            $answer = Read-FuselierAnswer "$(if ($fetch) { 'Fetch and use it?' } else { 'Use it?' }) " 'Type yes, n for bundled files or q to cancel: ' 'Use','yes Enter','Bundled','n Enter','Cancel','q Enter'
            if ($answer -ceq 'yes') {
                if ($fetch) {
                    & $git -C $PSScriptRoot fetch --no-tags --no-write-fetch-head --no-recurse-submodules origin "${candidate}:refs/fuselier/releases/fuselier-v$latest"
                    if ($LASTEXITCODE) { throw 'Fetch failed. No profile changes. Run again offline with n.' }
                }
                $revision = $candidate
                $release = $latest
            } elseif ($answer -notin 'n','no') { return }
        }
    }
}
if ($downloaded) { Write-FuselierNote "fuselier v$release from GitHub ($downloaded), in a temporary folder removed after setup" }
else { Write-FuselierNote "fuselier v$release from $PSScriptRoot $revision" }
$contents = foreach ($source in $sources) {
    if (!$revision) { $utf8.GetString([IO.File]::ReadAllBytes($source)) }
    else {
        $relative = $source.Substring($PSScriptRoot.Length + 1).Replace('\','/')
        $info = [Diagnostics.ProcessStartInfo]::new($git, "-C `"$PSScriptRoot`" cat-file blob ${revision}:$relative")
        $info.UseShellExecute = $false
        $info.RedirectStandardOutput = $true
        $info.StandardOutputEncoding = $utf8
        $info.CreateNoWindow = $true
        $process = [Diagnostics.Process]::Start($info)
        $process.StandardOutput.ReadToEnd()
        $process.WaitForExit()
        if ($process.ExitCode) { throw "Cannot read $relative from release." }
        $process.Dispose()
    }
}
if (!$contents[0].StartsWith("<!-- fuselier:start -->`n## fuselier coding rules (v$release)`n") -or
    !$contents[0].EndsWith("<!-- fuselier:end -->`n") -or !$contents[1].StartsWith("---`nname: fuselier-correct`n") -or
    !$contents[2].StartsWith("---`nname: fuselier-verify`n")) { throw 'Invalid fuselier release files.' }

function Update-FuselierFile($Path, $index, $Owner) {
    $destination = $Path
    $legacy = $Path -creplace '\\fuselier-(correct|verify)\\SKILL.md$', '\qcode-$1\SKILL.md'
    $brand = 'fuselier'
    Assert-FuselierPath $Path
    Assert-FuselierPath "$Path.fuselier"
    if ([IO.File]::Exists("$legacy.qcode")) {
        if ([IO.File]::Exists("$Path.fuselier") -or ($index -and [IO.File]::Exists($Path))) { throw 'Conflicting profile files' }
        $Path = $legacy
        $brand = 'qcode'
        Assert-FuselierPath $Path
    }
    $receipt = "$Path.$brand"
    Assert-FuselierPath $receipt
    $payload = $contents[$index]
    $kind = 'new'
    $owners = ':'
    $before = $after = ''
    if ([IO.File]::Exists($receipt)) {
        $record = $utf8.GetString([IO.File]::ReadAllBytes($receipt))
        if ($record -cnotmatch ("\A$brand" + '-v1 (new|append) (:[a-z0-9:-]+) ([1-9][0-9]{0,8}) ([0-9a-f]{64})\n\z')) { throw 'Invalid receipt' }
        $kind, $owners, $installed, $signature = $Matches[1], $Matches[2], [int]$Matches[3], $Matches[4]
        if ($kind -eq 'append') { $payload = "`n`n$payload" }
        if (![IO.File]::Exists($Path)) { throw 'Missing managed file' }
    } elseif ($action -eq 'Uninstall') {
        if ($phase -ne 'scan') { Write-FuselierLine "Keep $Path (no receipt)" }
        return
    }

    if ([IO.File]::Exists($Path)) {
        $text = $utf8.GetString([IO.File]::ReadAllBytes($Path))
        $current = $text
        if ($index -eq 0) {
            if ($text.Contains("`0")) { throw 'Binary file' }
            $start = "<!-- ${brand}:start -->"
            if ($kind -eq 'append') { $start = "`n`n$start" }
            $end = "<!-- ${brand}:end -->`n"
            $pos = $text.IndexOf($start, [StringComparison]::Ordinal)
            $last = $text.IndexOf($end, [StringComparison]::Ordinal)
            if ($pos -ge 0 -and $last -gt $pos) {
                $before = $text.Substring(0,$pos)
                $after = $text.Substring($last + $end.Length)
                $current = $text.Substring($pos,$last + $end.Length - $pos)
                if (($before + $after) -cmatch '<!-- (fuselier|qcode):') { throw 'Duplicate fuselier markers' }
            } elseif ($text -cmatch '<!-- (fuselier|qcode):' -or $owners -ne ':') { throw 'Changed or malformed fuselier block' }
            else {
                $kind = 'append'
                $payload = "`n`n$payload"
            }
        }
        if ($owners -eq ':' -and $kind -eq 'new') {
            if (!$current.Equals($payload)) { throw 'Conflicting skill or rules' }
            if ($phase -ne 'scan') { Write-FuselierLine "Keep pre-existing $Path" }
            return
        }
    }
    if ($owners -eq ':' -and $phase -eq 'scan') { 'missing'; return }

    $token = ":${Owner}:"
    $change = 'Install'
    if ($owners -ne ':') {
        if ($signature -cne (Get-FuselierDigest "$Path $kind $owners $installed $current")) { throw 'Edited content or receipt' }
        $change = if ($current.Equals($payload) -and $installed -eq $release) { 'Up to date' } else { "Update v$installed to v$release" }
        if ($phase -eq 'scan') {
            if ($owners.Contains($token)) { 'direct' }
            if ($owners.Contains(":o${Owner}:")) { 'Orca' }
            if ($installed -gt $release) { 'newer' }
            elseif ($change -ne 'Up to date') { 'update' }
            return
        }
        if ($action -eq 'Install' -and $installed -gt $release) { throw 'Newer release installed' }
    }
    if ($action -eq 'Install') {
        if ($brand -eq 'qcode') { $change = "Update previous profile and receipt to v$release" }
        if ($owners.Contains($token) -and $change -eq 'Up to date') { Write-FuselierChange 'Up to date' $Path; return }
        if ($owners -ne ':' -and $owners -ne $token) {
            if (!$owners.Contains($token)) { $change = "Add registration / $change" }
            $change += ' (shared with other registrations)'
        }
        if ($phase -eq 'review') { Write-FuselierChange $change $destination; return }
        if ($owners -eq ':' -or $Path -ne $destination) {
            $Path = $destination
            [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($Path))
            if ($kind -eq 'new') {
                $stream = [IO.File]::Open($Path, 'CreateNew')
                try { $bytes = $utf8.GetBytes($payload); $stream.Write($bytes, 0, $bytes.Length) }
                finally { $stream.Dispose() }
            } else { [IO.File]::AppendAllText($Path, $payload, $utf8) }
        } elseif (!$current.Equals($payload)) {
            [IO.File]::WriteAllText($Path, "$before$payload$after", $utf8)
        }
        if (!$owners.Contains($token)) { $owners += "${Owner}:" }
        $installed = $release
    } else {
        $rest = $before + $after
        $payload = $current
        if (!$owners.Contains($token)) { Write-FuselierLine "Keep $Path (another integration)"; return }
        foreach ($id in $releaseIds) { $owners = $owners.Replace(":${id}:", ':') }
        if ($owners -eq ':') {
            if ($kind -eq 'new' -and !$rest.Length) {
                Write-FuselierChange 'Remove file' $Path ' '
                if ($phase -eq 'write') { [IO.File]::Delete($Path) }
            } else {
                Write-FuselierChange 'Remove fuselier block from' $Path ' '
                if ($phase -eq 'write') { [IO.File]::WriteAllText($Path, $rest, $utf8) }
            }
            if ($phase -eq 'write') { [IO.File]::Delete($receipt) }
            return
        }
        Write-FuselierChange 'Release ownership, keep shared' $Path ' '
    }
    if ($phase -eq 'write') {
        $hash = Get-FuselierDigest "$Path $kind $owners $installed $payload"
        if ($action -eq 'Install') { $brand = 'fuselier' }
        [IO.File]::WriteAllText("$Path.$brand", "$brand-v1 $kind $owners $installed $hash`n", $utf8)
        if ($receipt -ne "$Path.$brand") {
            if ($index) { [IO.File]::Delete($legacy) }
            [IO.File]::Delete($receipt)
        }
        if ($action -eq 'Install') { Write-FuselierChange "Applied $change" $Path ' - ' }
    }
}

if ($action -eq 'Install') {
    $detected = foreach ($tool in 'claude','codex','agy','pi','opencode','orca') {
        $cmd = Get-Command $tool -CommandType Application,ExternalScript -ErrorAction SilentlyContinue | Select-Object -First 1
        if (!$cmd) { 'not detected'; continue }
        if ($tool -eq 'orca' -and $cmd.FileVersionInfo.FileDescription -notlike 'Orca CLI*' -and $cmd.Source -notlike '*\orca\resources\bin\orca.exe') {
            'not detected'
            continue
        }
        if ($tool -eq 'pi' -and !(Test-Path -LiteralPath (Join-Path (Split-Path $cmd.Source) 'pi-launcher.js')) -and
            ($cmd.Source -notmatch '\.(ps1|cmd)$' -or !(Select-String -LiteralPath $cmd.Source -SimpleMatch 'pi-coding-agent' -Quiet))) {
            'not detected'
            continue
        }
        'detected'
    }
} else { $detected = @('no receipt') * 6 }

$found = @($detected)
$phase = 'scan'
$scanned = @{}
foreach ($i in 1..5) {
    $target = $targets[$i-1]
    $state = foreach ($index in 0..2) {
        try { Update-FuselierFile $target.Paths[$index] $index $target.Owner }
        catch { 'conflict' }
    }
    $scanned[$i-1] = @($state) -join ' '
    $scope = ''
    if ($state -contains 'direct') { $scope = 'direct' }
    if ($state -contains 'Orca') { $scope += ' Orca'; $detected[5] = 'Orca installed' }
    if ($state -contains 'conflict') { $detected[$i-1] = 'conflict - review required' }
    elseif ($scope) {
        if ($action -eq 'Uninstall') { $detected[$i-1] = "installed $scope" }
        else {
            $status = if ($state -contains 'newer') { 'newer installed' } elseif ($state -contains 'update' -or $state -contains 'missing') { 'update available' } else { 'up to date' }
            $detected[$i-1] += " / $scope $status"
        }
    }
}

function ConvertTo-FuselierQuote([string]$Text) { "'$($Text -replace '([''\u2018\u2019\u201A\u201B])', '$1$1')'" }

function ConvertTo-FuselierCd([string]$Path) { "Set-Location -LiteralPath $(ConvertTo-FuselierQuote $Path) -ErrorAction Stop; " }

function ConvertTo-FuselierShellQuote([string]$Text) { "'$($Text.Replace("'", "'\''"))'" }

$rerun = "& $(ConvertTo-FuselierQuote "$PSScriptRoot\install.ps1")"
$rerunCustomize = "$rerun --customize"
if ($downloaded) {
    $raw = 'https://raw.githubusercontent.com/dimitritholen/fuselier/main/install.ps1'
    $rerun = "irm $raw | iex"
    $rerunCustomize = "& ([scriptblock]::Create((irm $raw))) --customize"
}
$env:FUSELIER_REVIEW = $rerun

function ConvertTo-FuselierShort([string]$Path) {
    if ($Path.StartsWith("$profileHome\", [StringComparison]::OrdinalIgnoreCase)) { return '~' + $Path.Substring($profileHome.Length) }
    $Path
}

function Get-FuselierRemovals($Target, [string]$Label) {
    $skills = Split-Path (Split-Path $Target.Paths[1])
    $gone = @()
    if ([IO.File]::Exists("$($Target.Paths[0]).qcode") -and [IO.File]::Exists($Target.Paths[0])) { $gone += "$(ConvertTo-FuselierShort $Target.Paths[0]).qcode" }
    foreach ($skill in 'correct', 'verify') {
        if ([IO.File]::Exists("$skills\qcode-$skill\SKILL.md.qcode") -and [IO.File]::Exists("$skills\qcode-$skill\SKILL.md")) { $gone += "$(ConvertTo-FuselierShort $skills)\qcode-$skill\SKILL.md and SKILL.md.qcode" }
    }
    if ($gone) { (@($Label) + $gone) -join "`t" }
}

function Write-FuselierRemoval([string]$Removal) {
    $parts = $Removal.Split("`t")
    $units = @("Removes the old QCode skills and receipts for $($parts[0]):".Split(' '))
    for ($k = 1; $k -lt $parts.Count; $k++) { $units += $parts[$k] + $(if ($k -lt $parts.Count - 1) { ',' } else { '.' }) }
    $text = $units -join ' '
    if ($wrap -and $text.Length -gt $width) { Write-FuselierLine ($units -join "`t") $dim "`t" } else { Write-FuselierNote $text }
}

function Show-FuselierScreen([string]$Title, [int]$Body) {
    $script:lastLabel = ''
    Show-FuselierFrame $Title $Body
    if (!$ui) { Write-Host ''; Write-Host $Title; Write-Host '' }
}

function Write-FuselierFact([string]$Label, [string]$Text) {
    $lines = @($Text)
    if ($wrap -and 10 + $Text.Length -gt $width) {
        $lines = @()
        $line = ''
        $room = $width - 10
        foreach ($word in $Text.Split([char[]]' ', [StringSplitOptions]::RemoveEmptyEntries)) {
            if ($word.Length -gt $room -and $word.StartsWith("$env:USERPROFILE\", [StringComparison]::OrdinalIgnoreCase)) {
                $word = '~' + $word.Substring($env:USERPROFILE.Length)
            }
            if ($word.Length -gt $room) {
                if ($line) { $line += ' ' }
                foreach ($part in [regex]::Matches($word, '[^\\/]+[\\/]?|[\\/]') | ForEach-Object Value) {
                    if ($line -and $line.Length + $part.Length -gt $room) { $lines += $line; $line = '' }
                    $line += $part
                }
            } elseif ($line -and $line.Length + 1 + $word.Length -gt $room) { $lines += $line; $line = $word }
            else { $line = if ($line) { "$line $word" } else { $word } }
        }
        $lines += $line
    }
    if ($Label -eq $script:lastLabel) { $Label = '' } else { $script:lastLabel = $Label }
    foreach ($line in $lines) {
        if ($ui) { Write-FuselierOut "$bold$($Label.PadRight(10))$off$line" '' } else { Write-FuselierOut "$($Label.PadRight(10))$line" '' }
        $Label = ''
    }
}

function Write-FuselierPlan([string[]]$Lines, [string]$Part) {
    foreach ($line in $Lines) {
        $kind, $first, $second = $line.Split("`t", 3)
        if ($kind -eq 'row') {
            if (!$Part -or $first -ne 'Writes') { Write-FuselierFact $first $second }
        } elseif ($kind -eq 'note') { if (!$Part) { Write-FuselierNote $first } }
        elseif ($kind -eq 'trust') { if (!$Part) { Write-FuselierLine ''; Write-FuselierFact 'Trust' $first } }
        elseif ($kind -ne 'digest' -and !$Part) { Write-FuselierLine $line }
    }
}

function Write-FuselierWrites($Writes, [bool]$Receipts) {
    $column = 0
    foreach ($write in $Writes) { $column = [Math]::Max($column, $write.Folder.Length) }
    if ($column -gt 24) { $column = 0 }
    $shown = @()
    foreach ($write in $Writes) {
        if ($shown -ccontains $write.Folder) { continue }
        $shown += $write.Folder
        $group = @($Writes | Where-Object { $_.Folder -ceq $write.Folder })
        $names = ($group | ForEach-Object {
            $what = $_.What
            if ($group.Count -gt 1 -and $what -clike '* completion hook') { $what = if ($what -clike 'updated *') { 'updated completion hook' } else { 'completion hook' } }
            if ($what) { "$($_.Name) ($what)" } else { $_.Name }
        }) -join ', '
        Write-FuselierFact 'Writes' "$($write.Folder.PadRight($column))  $names"
    }
    $hooks = @($Writes | Where-Object { $_.What -clike '* completion hook' }).Count
    if ($Receipts -and $hooks) { Write-FuselierFact 'Writes' 'receipts: .fuselier per guidance and skill, .hook per hook' }
    elseif ($Receipts) { Write-FuselierFact 'Writes' 'a .fuselier receipt beside each guidance and skill file' }
    elseif ($hooks) { Write-FuselierFact 'Writes' 'a .hook receipt per completion hook' }
}

function Get-FuselierGitRoot([string]$Folder) {
    if (!(Get-Command git.exe -CommandType Application -ErrorAction SilentlyContinue)) { return }
    $ErrorActionPreference = 'Continue'
    $encoding = [Console]::OutputEncoding
    try { [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false) } catch { }
    try { $top = & git.exe -C $Folder rev-parse --show-toplevel 2>$null }
    finally { try { [Console]::OutputEncoding = $encoding } catch { } }
    if ($LASTEXITCODE -eq 0 -and $top) { (Get-Item -LiteralPath $top -Force).FullName }
}

function Invoke-FuselierTools([string[]]$Arguments) {
    $ErrorActionPreference = 'Continue'
    $encoding = [Console]::OutputEncoding
    try { [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false) } catch { }
    Push-Location -LiteralPath $env:SystemRoot
    try {
        & $python -I -S -B -X utf8 "$PSScriptRoot\tools.py" @Arguments 2>&1 | ForEach-Object { "$_" }
    } finally {
        Pop-Location
        try { [Console]::OutputEncoding = $encoding } catch { }
    }
}

function Invoke-FuselierPlan {
    $names = if ($clients) { $clients -join ',' } else { '-' }
    $script:plan = @(Invoke-FuselierTools 'plan',$level,$(if ($project) { $project } else { '-' }),$names)
    $failed = $LASTEXITCODE
    $script:digest = @($plan | Where-Object { $_.StartsWith("digest`t") } | ForEach-Object { $_.Substring(7) }) -join ''
    !$failed
}

function Test-FuselierProfiles {
    $phase = 'scan'
    foreach ($i in $picks) {
        $state = foreach ($index in 0..2) {
            try { Update-FuselierFile $targets[$i].Paths[$index] $index $targets[$i].Owner } catch { 'conflict' }
        }
        if ((@($state) -join ' ') -ne $scanned[$i]) { return $false }
    }
    $true
}

function Add-FuselierTodo([string]$Why, [string]$Command) {
    $script:left.Add(@($Why, $Command))
    if ($Command.EndsWith($rerun)) { $script:covered = $true }
}

function Select-FuselierProject {
    while ($true) {
        Show-FuselierScreen 'Which project should fuselier check?' 7
        Write-FuselierLine 'fuselier checks one Git project at a time.'
        Write-FuselierNote 'Leave empty for global setup only.'
        if ($script:problem) { Write-FuselierLine ''; Write-FuselierLine $script:problem $tints.r }
        Write-FuselierLine ''
        $answer = Read-FuselierAnswer '' 'Project folder: ' 'Choose','Enter','Skip','empty Enter'
        if ($null -eq $answer) { return $null }
        $script:problem = ''
        $path = $answer.Trim().Trim('"', "'")
        if (!$path) { return '' }
        if ($path -eq '~') { $path = $profileHome }
        elseif ($path -match '^~[\\/]') { $path = Join-Path $profileHome $path.Substring(2) }
        elseif (![IO.Path]::IsPathRooted($path)) { $path = Join-Path $startDir $path }
        if (!(Test-Path -LiteralPath $path -PathType Container)) { $script:problem = "No folder at $path."; continue }
        $root = Get-FuselierGitRoot $path
        if (!$root) { $script:problem = "$path is not in a Git project."; continue }
        if ($root -eq $PSScriptRoot) { $script:problem = 'Choose your project, not the fuselier checkout.'; continue }
        return $root
    }
}

if ($action -eq 'Install' -and !$customize) {
    $current = 'Balanced'
    foreach ($file in "$profileHome\.fuselier\level","$profileHome\.qcode\level") {
        if ([IO.File]::Exists($file)) { $current = [IO.File]::ReadAllText($file); break }
    }
    if ($current -cnotin 'Guided','Balanced','Strict') { $current = 'Balanced' }
    $level = ''
    $levels = ('Guided','Guidance and on-demand checks, no automatic checks'),
        ('Balanced','Warn at completion, block failed commits'),
        ('Strict','Also request a stop on failure in supported agents')
    if ($ui) {
        $cursor = [array]::IndexOf(@('Guided', 'Balanced', 'Strict'), $current) + 1
        $script:logoSmall = $true
        $again = $false
        try {
            while (!$level -and !$customize) {
                Write-FuselierRaw "$esc[?25l"
                Show-FuselierFrame 'How should fuselier work with you?' 8 -Again:$again
                $again = $true
                for ($i = 0; $i -lt 3; $i++) { Show-FuselierChoice ($cursor -eq $i + 1) ($i + 1) $levels[$i][0] $levels[$i][1] }
                Show-FuselierChoice ($cursor -eq 4) 4 'Customize' 'Choose agents, checks and optional steps yourself'
                Write-FuselierRaw "$esc[J"
                Show-FuselierFooter 'Move',$arrows,'Pick','1-4','Select','Enter','Cancel','q'
                $press = Read-FuselierKey
                $key = switch ($press.Key) { UpArrow { 'k' } DownArrow { 'j' } Enter { 'enter' } Escape { 'q' } default { [string]$press.KeyChar } }
                if ($key -eq 'k') { $cursor = ($cursor + 2) % 4 + 1 }
                elseif ($key -eq 'j') { $cursor = $cursor % 4 + 1 }
                elseif ($key -match '^[q\x03\x04\x1a]$') { Clear-FuselierFooter -Leave; Write-FuselierRaw "$esc[?25h"; Write-FuselierLine 'Cancelled. Nothing changed.'; return }
                elseif ($key -match '^[1-4]$' -or $key -eq 'enter') {
                    if ($key -ne 'enter') { $cursor = [int]$key }
                    if ($cursor -eq 4) { $customize = $true } else { $level = $levels[$cursor - 1][0] }
                }
            }
        } finally {
            $script:logoSmall = $false
            Clear-FuselierFooter -Leave
            Write-FuselierRaw "$esc[?25h"
        }
    }
    while (!$level -and !$customize) {
        Show-FuselierScreen 'How should fuselier work with you?' 8
        for ($i = 0; $i -lt 3; $i++) {
            $style = if ($levels[$i][0] -eq $current) { $bold } else { '' }
            Write-FuselierLine "$($i + 1) $($levels[$i][0].PadRight(10)) $($levels[$i][1])" $style
        }
        Write-FuselierLine '4 Customize  Choose agents, checks and optional steps yourself' $dim
        Write-FuselierLine ''
        $answer = Read-FuselierAnswer '' "Choose 1-4 (Enter keeps $current): " 'Choose','1-4','Keep','Enter'
        if ($null -eq $answer) { Clear-FuselierFooter -Leave; Write-FuselierLine 'Cancelled. Nothing changed.'; return }
        if ($answer -eq '') { $level = $current }
        elseif ($answer -match '^[1-3]$') { $level = $levels[[int]$answer - 1][0] }
        elseif ($answer -eq '4') { $customize = $true; break }
    }
}
if ($action -eq 'Install' -and !$customize) {
    $picks = @(foreach ($i in 0,1) { if ($found[$i] -eq 'detected') { $i } })
    if (!$picks.Count) {
        while ($true) {
            Show-FuselierScreen 'Which agent do you use?' 7
            Write-FuselierLine 'No Claude Code or Codex found.'
            Write-FuselierLine ''
            Write-FuselierLine '1 Claude Code'
            Write-FuselierLine '2 Codex'
            Write-FuselierLine '3 Both'
            Write-FuselierLine ''
            $answer = Read-FuselierAnswer '' 'Choose 1-3 (Enter for none): ' 'Choose','1-3','None','Enter'
            if ($null -eq $answer) { Clear-FuselierFooter -Leave; Write-FuselierLine 'Cancelled. Nothing changed.'; return }
            if ($answer -eq '') { break }
            if ($answer -eq '1') { $picks = @(0); break }
            if ($answer -eq '2') { $picks = @(1); break }
            if ($answer -eq '3') { $picks = @(0, 1); break }
        }
    }
    $left = [Collections.Generic.List[object]]::new()
    $finished = [Collections.Generic.List[string]]::new()
    $covered = $false
    $clients = @()
    $agents = @()
    foreach ($i in @($picks)) {
        if ($detected[$i] -match 'conflict|newer') {
            $picks = @($picks | Where-Object { $_ -ne $i })
            Add-FuselierTodo "$($labels[$i]) guidance was skipped: its files changed outside fuselier. Review them with:" "$rerunCustomize"
        }
        $clients += @('claude', 'codex')[$i]
        $agents += $labels[$i]
    }
    $agents = $agents -join ', '
    $problem = ''
    $asked = $false
    $project = Get-FuselierGitRoot $startDir
    if (!$project -or $project -eq $PSScriptRoot -or "$startDir\".StartsWith("$PSScriptRoot\", [StringComparison]::OrdinalIgnoreCase)) {
        $asked = $true
        $project = Select-FuselierProject
        if ($null -eq $project) { Clear-FuselierFooter -Leave; Write-FuselierLine 'Cancelled. Nothing changed.'; return }
    }
    $python = $null
    $manager = $null
    $plan = @()
    $digest = ''
    $pythonCommand = 'winget install --exact --source winget --id Python.Python.3.13 --no-upgrade --scope user'
    while ($project -or $level -ne $current) {
        $python = Find-FuselierPython $(if ($project) { $project } else { $PSScriptRoot })
        if ($python) {
            if (Invoke-FuselierPlan) { break }
            $problem = @($plan | Where-Object { $_.StartsWith('fuselier: ') } | ForEach-Object { $_.Substring(10) })[-1]
            if (!$problem) { $problem = $plan[-1] }
            $plan = @()
            if (!$project) { Clear-FuselierFooter -Leave; throw "$problem Nothing changed." }
            if ($asked) {
                $project = Select-FuselierProject
                if ($null -eq $project) { Clear-FuselierFooter -Leave; Write-FuselierLine 'Cancelled. Nothing changed.'; return }
                continue
            }
            Add-FuselierTodo "Project $(ConvertTo-FuselierShort $project) was skipped: $problem Fix it, then run:" "$(ConvertTo-FuselierCd $project)$rerun"
            $project = ''
            $problem = ''
            continue
        }
        $manager = Get-Command winget.exe -CommandType Application -ErrorAction SilentlyContinue
        if ($manager -and !($project -and $manager.Source.StartsWith("$project\", [StringComparison]::OrdinalIgnoreCase))) { break }
        $manager = $null
        Add-FuselierTodo 'Python 3.11+ is needed for levels and project checks. Install it with:' $pythonCommand
        Add-FuselierTodo 'Then open a new PowerShell window and run:' "$(if ($project) { ConvertTo-FuselierCd $project })$rerun"
        $project = ''
        $level = $current
        break
    }
    Show-FuselierScreen 'Review and confirm' 18
    $paging = [bool]$ui
    Write-FuselierFact 'Agents' $(if ($agents) { $agents } else { 'none' })
    if ($plan.Count) { Write-FuselierPlan $plan 'facts' }
    else {
        Write-FuselierFact 'Level' $level
        if ($project) { Write-FuselierFact 'Project' (ConvertTo-FuselierShort $project) }
    }
    if ($manager) { Write-FuselierFact 'Install' 'Python 3.11+ with:'; Write-FuselierOut "          $pythonCommand" '' }
    $writes = [Collections.Generic.List[object]]::new()
    $receipts = $false
    $removes = @()
    foreach ($i in $picks) {
        $how = ''
        if ($detected[$i] -like '*update available*') { $how = " (update to v$release)" }
        elseif ($detected[$i] -like '*direct*up to date*') { Write-FuselierFact 'Guidance' "$($labels[$i]) is up to date"; continue }
        $rules = ConvertTo-FuselierShort $targets[$i].Paths[0]
        $cut = $rules.LastIndexOf('\') + 1
        $writes.Add([pscustomobject]@{ Folder = $rules.Substring(0, $cut); Name = $rules.Substring($cut) + $how; What = '' })
        $skills = (ConvertTo-FuselierShort (Split-Path (Split-Path $targets[$i].Paths[1]))) + '\'
        foreach ($skill in 'fuselier-correct', 'fuselier-verify') { $writes.Add([pscustomobject]@{ Folder = $skills; Name = $skill; What = '' }) }
        $receipts = $true
        $removes += @(Get-FuselierRemovals $targets[$i] $labels[$i])
    }
    foreach ($line in @($plan | Where-Object { $_.StartsWith("row`tWrites`t") })) {
        $text = $line.Substring(11)
        $at = $text.LastIndexOf(' (')
        $path = $text.Substring(0, $at)
        $cut = [Math]::Max($path.LastIndexOf('\'), $path.LastIndexOf('/')) + 1
        $writes.Add([pscustomobject]@{ Folder = $path.Substring(0, $cut); Name = $path.Substring($cut); What = $text.Substring($at + 2).TrimEnd(')') })
    }
    Write-FuselierWrites $writes $receipts
    if ($removes) {
        Write-FuselierLine ''
        foreach ($removal in $removes) { Write-FuselierRemoval $removal }
    }
    if ($manager) {
        Write-FuselierLine ''
        Write-FuselierNote 'WinGet may ask for permission to install.'
        if ($project) { Write-FuselierNote 'Project tools and checks are listed for approval after Python is installed.' }
        if ($level -ne $current) {
            $effect = if ($current -eq 'Guided') { 'Their existing hooks become active again.' }
                elseif ($level -eq 'Guided') { 'Their existing hooks stop checking automatically.' }
                else { "Their existing hooks switch to $level at once." }
            Write-FuselierNote "$level applies to every project that follows the global level. $effect"
        }
    }
    if ($plan.Count) {
        $notes = @($plan | Where-Object { $_.StartsWith("note`t") })
        if ($notes.Count) { Write-FuselierLine ''; foreach ($note in $notes) { Write-FuselierNote $note.Substring(5) } }
        foreach ($trust in @($plan | Where-Object { $_.StartsWith("trust`t") })) { Write-FuselierLine ''; Write-FuselierFact 'Trust' $trust.Substring(6) }
    }
    $paging = $false
    Write-FuselierLine ''
    $answer = Read-FuselierAnswer '' 'Continue? [Y/n] ' 'Continue','Y Enter','Cancel','n'
    if ($null -eq $answer -or $answer -notin '','y','yes') { Clear-FuselierFooter -Leave; Write-FuselierLine 'Cancelled. Nothing changed.'; return }
    Show-FuselierScreen 'Setting up' 20
    if ($plan.Count) {
        $confirmed = $digest
        if (!(Invoke-FuselierPlan) -or $digest -ne $confirmed) { throw 'The project changed after the summary. Nothing written. Rerun the installer.' }
    }
    if (!(Test-FuselierProfiles)) {
        throw 'Agent guidance files changed after the summary. Nothing written. Rerun the installer to review them again.'
    }
    $written = $true
    foreach ($phase in 'write','scan') {
        foreach ($i in $picks) {
            foreach ($index in 0..2) {
                $null = Update-FuselierFile $targets[$i].Paths[$index] $index $targets[$i].Owner
            }
        }
    }
    if ($picks.Count) { $finished.Add("Guidance and skills v$release for $($agents -replace ', ', ' and ').") }
    if ($manager) {
        Write-FuselierLine "Installing Python: $pythonCommand"
        & $manager.Source install --exact --source winget --id Python.Python.3.13 --no-upgrade --scope user
        $env:Path = "$env:Path;$([Environment]::GetEnvironmentVariable('Path', 'User'));$([Environment]::GetEnvironmentVariable('Path', 'Machine'))"
        $python = if (!$LASTEXITCODE) { Find-FuselierPython $(if ($project) { $project } else { $PSScriptRoot }) }
        if (!$python) {
            Add-FuselierTodo 'Python 3.11+ could not be installed. Install it with:' $pythonCommand
            Add-FuselierTodo 'Then open a new PowerShell window and run:' "$(if ($project) { ConvertTo-FuselierCd $project })$rerun"
            $project = ''
            $level = $current
        } elseif (!(Invoke-FuselierPlan)) {
            Add-FuselierTodo "Project setup failed: $($plan[-1]) Fix it, then run:" "$(if ($project) { ConvertTo-FuselierCd $project })$rerun"
            $plan = @()
            $project = ''
        } elseif ($project) {
            Show-FuselierScreen 'Review the project setup' 14
            $paging = [bool]$ui
            Write-FuselierPlan $plan ''
            $paging = $false
            if ($declined) { $declined = $false; $answer = 'n' }
            else {
                Write-FuselierLine ''
                $answer = Read-FuselierAnswer '' 'Continue? [Y/n] ' 'Continue','Y Enter','Cancel','n'
            }
            if ($null -ne $answer -and $answer -in '','y','yes') { Show-FuselierScreen 'Setting up' 20 }
            else {
                $plan = @()
                Add-FuselierTodo 'Project setup was skipped. To set it up, run:' "$(ConvertTo-FuselierCd $project)$rerun"
                $project = ''
                if ($level -ne $current -and !(Invoke-FuselierPlan)) { $plan = @() }
            }
        }
    }
    if ($plan.Count) {
        $results = [Collections.Generic.List[string]]::new()
        $names = if ($clients) { $clients -join ',' } else { '-' }
        Invoke-FuselierTools 'apply',$level,$(if ($project) { $project } else { '-' }),$names,$(if ($digest) { $digest } else { '-' }) | ForEach-Object {
            if ($_ -match "^(done|todo)`t") { $results.Add($_) } else { Write-FuselierPlan @($_) '' }
        }
        if ($LASTEXITCODE) { throw "Setup stopped. $(if ($finished.Count) { $finished -join ' ' } else { 'Nothing else changed.' }) Review the lines above and rerun." }
        $cd = ConvertTo-FuselierCd $project
        foreach ($result in $results) {
            $kind, $first, $second = $result.Split("`t", 3)
            if ($kind -eq 'done') { $finished.Add($first) }
            elseif ($first -eq 'hook') { Add-FuselierTodo 'Your own pre-commit hook was kept. To run the checks, add this line after its own checks:' "$(ConvertTo-FuselierShellQuote $second) || exit 1" }
            elseif ($first -eq 'checks') { Add-FuselierTodo 'No checks were detected. To add one, run:' "$cd$rerunCustomize" }
            elseif ($first -eq 'client') {
                $name, $reason = $second.Split("`t", 2)
                Add-FuselierTodo "The $name completion hook was not added: $reason To add it, run:" "$cd$rerunCustomize"
            } elseif ($first -eq 'tool') {
                $tool, $command = $second.Split("`t", 2)
                Add-FuselierTodo "$tool could not be installed. Install it with:" $command
            }
            elseif ($first -eq 'blocked') { Add-FuselierTodo "Project setup waits for $second. After installing it, run:" "$cd$rerun" }
            elseif ($first -eq 'missing') { Add-FuselierTodo "Project setup waits for $second. Install it yourself, then run:" "$cd$rerun" }
            elseif ($first -eq 'partial') {
                $name, $path, $aside = $second.Split("`t", 3)
                Add-FuselierTodo "The $name install stopped halfway. Its files were kept at $path. To move them aside and retry, run:" `
                    "Move-Item -LiteralPath $(ConvertTo-FuselierQuote $path) -Destination $(ConvertTo-FuselierQuote $aside) -ErrorAction Stop; $cd$rerun"
            }
            elseif ($first -eq 'kept') { Add-FuselierTodo 'The existing project approval was kept. To change it, run:' "$cd$rerunCustomize" }
        }
    }
    if (!$project -and !$covered) { Add-FuselierTodo 'No project was set up. To set one up, run this inside it:' $rerun }
    Show-FuselierScreen 'Setup finished' 18
    Write-FuselierOut 'Done' $bold
    if ($finished.Count) { foreach ($line in $finished) { Write-FuselierLine "  $line" } }
    else { Write-FuselierLine '  Nothing changed.' }
    if ($left.Count) {
        Write-FuselierLine ''
        Write-FuselierOut 'Left for you' $bold
        foreach ($item in $left) {
            Write-FuselierLine "  $($item[0])" $dim
            Write-FuselierOut "  $($item[1])" ''
        }
    }
    Write-FuselierLine ''
    Write-FuselierOut 'Next' $bold
    if ($agents) {
        if ($project) {
            Write-FuselierLine "  Open the project and start $($clients -join ' or '):"
            Write-FuselierOut "  Set-Location -LiteralPath $(ConvertTo-FuselierQuote $project)" ''
        } else { Write-FuselierLine "  Restart $($clients -join ' or ') to load the guidance." }
        Write-FuselierLine '  Then try: "Use fuselier-verify on my latest change. What could break for a user, and what can you check here?"'
    } else {
        Write-FuselierLine '  Rerun the installer after you install Claude Code or Codex:'
        Write-FuselierOut "  $rerun" ''
    }
    Write-FuselierLine ''
    Write-FuselierNote 'More options: rerun the installer and choose 4 Customize.'
    return
}

$selected = @{}
$cursor = 1
$interactive = ![Console]::IsInputRedirected -and ![Console]::IsOutputRedirected
$heading = "$action fuselier v$release for this user, across projects."
$again = $false
while ($true) {
    if ($ui) {
        Write-FuselierRaw "$esc[?25l"
        Show-FuselierFrame $heading 9 -Again:$again -Detail 'Guidance and skills only.'
        $again = $true
    } else {
        if ($interactive) { Clear-Host }
        Write-Host $heading
        Write-Host 'Guidance and skills only.'
    }
    foreach ($i in 1..6) {
        if ($ui) { Show-FuselierRow ($cursor -eq $i) ([bool]$selected[$i]) $i $labels[$i-1] $detected[$i-1]; continue }
        $pointer = if ($cursor -eq $i) { '>' } else { ' ' }
        $mark = if ($selected[$i]) { 'x' } else { ' ' }
        Write-Host ('{0} {1} [{2}] {3,-36} {4}' -f $pointer, $i, $mark, $labels[$i-1], $detected[$i-1])
    }
    if ($ui) { Write-FuselierLine '' }
    if ($selected[6] -and $selected.Count -eq 1) { Write-FuselierLine 'Choose an Orca agent too.' $tints.g }
    if ($action -eq 'Install') { Write-FuselierNote 'Leave all blank to skip profiles and go to optional setup.' }
    if ($ui) {
        Write-FuselierRaw "$esc[J"
        Show-FuselierFooter 'Move',$arrows,'Toggle','Space 1-6','Review','Enter','Cancel','q'
    } else { Write-Host 'Up/Down or k/j move | Space or 1-6 toggle | Enter review | q cancel' }
    if ($interactive) {
        $press = Read-FuselierKey
        $key = switch ($press.Key) {
            UpArrow { 'k' }
            DownArrow { 'j' }
            Enter { '' }
            Escape { 'q' }
            default { [string]$press.KeyChar }
        }
    } else {
        $key = [Console]::ReadLine()
    }
    if ($null -eq $key -or $key -match '^[q\x03\x04\x1a]$') { Clear-FuselierFooter -Leave; Write-FuselierLine 'Cancelled. Profiles unchanged.'; return }
    if ($key.Length -eq 0) {
        if (!$selected.Count -and $action -eq 'Uninstall') { Clear-FuselierFooter -Leave; Write-FuselierLine 'No profiles selected. Nothing changed.'; return }
        if (!$selected[6] -or $selected.Count -gt 1) { break }
    } elseif ($key -eq 'k') { $cursor = ($cursor + 4) % 6 + 1 }
    elseif ($key -eq 'j') { $cursor = $cursor % 6 + 1 }
    elseif ($key -match '^[1-6 x]$') {
        if ($key -match '[1-6]') { $cursor = [int]$key }
        if ($selected[$cursor]) { $selected.Remove($cursor) } else { $selected[$cursor] = $true }
    }
}
if ($ui) { Write-FuselierRaw "$esc[?25h" }

$releaseIds = foreach ($i in 1..5) {
    if (!$selected[$i]) { continue }
    if ($selected[6]) { $targets[$i-1].Owner = "o$($targets[$i-1].Owner)" }
    $targets[$i-1].Owner
}
function Get-FuselierProfileRemovals {
    foreach ($target in $targets) {
        if ($target.Owner -in $releaseIds) { Get-FuselierRemovals $target $labels[[array]::IndexOf($targets, $target)] }
    }
}

foreach ($phase in 'review','write') {
    if (!$selected.Count) { break }
    if ($phase -eq 'write' -and $action -eq 'Install' -and (@(Get-FuselierProfileRemovals) -join "`n") -ne ($removes -join "`n")) {
        throw 'Old QCode files changed after the review. Nothing written. Rerun the installer to review them again.'
    }
    if ($phase -eq 'review') { Show-FuselierFrame 'Review the profile changes below' 30 }
    elseif ($ui) { Show-FuselierFrame 'Profile summary (unselected profiles skipped)' 30 }
    else { Write-Host 'Profile summary (unselected profiles skipped)' }
    foreach ($target in $targets) {
        if ($target.Owner -notin $releaseIds) { continue }
        $i = [array]::IndexOf($targets,$target)
        if ($ui) { Write-FuselierLine "$($labels[$i])$off$dim  $($detected[$i]) before setup" $bold }
        else { Write-Host "$($labels[$i]) - $($detected[$i]) before setup" }
        foreach ($index in 0..2) {
            $path = $target.Paths[$index]
            try { Update-FuselierFile $path $index $target.Owner }
            catch {
                if ($action -eq 'Install') { throw "$phase failed for ${path}: $_. Review any applied changes above before retrying." }
                Write-Warning "Skip ${path}: $_"
            }
        }
    }
    if ($phase -eq 'review') {
        Write-FuselierLine ''
        $removes = if ($action -eq 'Install') { @(Get-FuselierProfileRemovals) } else { @() }
        foreach ($removal in $removes) { Write-FuselierRemoval $removal }
        if ($selected[6]) {
            Write-FuselierNote 'Orca mode only: uses the selected agent profiles.'
            Write-FuselierNote 'Those profiles are also visible outside Orca.'
        }
        if ($selected[2]) { Write-FuselierNote 'Codex skills are also visible to Pi, Antigravity and OpenCode.' }
        if ($selected[3]) { Write-FuselierNote 'Antigravity uses the shared .gemini profile across its local clients.' }
        if ($selected[1] -or $selected[5]) {
            Write-FuselierNote 'OpenCode can read Claude skills.'
            Write-FuselierNote 'Without rules of its own, OpenCode falls back to Claude rules.'
        }
        $ask = if ($action -eq 'Install') { "Apply listed installs and updates to v$release, including shared changes?" } else { 'Remove listed registrations and owned content?' }
        Write-FuselierLine ''
        $answer = Read-FuselierAnswer "$ask " 'Type yes to apply: ' 'Apply','yes Enter','Cancel','Enter'
        if (![string]::Equals($answer, 'yes', [StringComparison]::Ordinal)) { Write-FuselierLine 'Cancelled. Profiles unchanged.'; return }
    }
}
if ($action -eq 'Install') {
    $phase = 'scan'
    foreach ($target in $targets) {
        if ($target.Owner -notin $releaseIds) { continue }
        foreach ($index in 0..2) {
            $null = Update-FuselierFile $target.Paths[$index] $index $target.Owner
        }
    }
    $result = if ($selected.Count) { 'Selected profiles verified on disk' } else { 'Profiles skipped' }
    if (!$selected.Count) { Show-FuselierFrame 'Optional setup' 6 }
    else { Write-FuselierLine '' }
    Write-FuselierLine "$result." $tints.g
    Write-FuselierNote 'Agent loading is untested.'
    Write-FuselierLine ''
    Write-FuselierLine 'Optional setup: session controls, levels, project tools, checks and launching a session.'
    Write-FuselierNote 'It needs Python 3.11+.'
    Write-FuselierLine ''
    if ((Read-FuselierAnswer '' '1 Continue | Enter finish: ' 'Continue','1 Enter','Finish','Enter') -eq '1') { Start-FuselierTools }
    else { Show-FuselierFrame 'Finished' 6; Write-FuselierLine 'Optional setup skipped.' }
    Write-FuselierLine ''
    Write-FuselierLine "$result." $tints.g
    Write-FuselierLine 'Restart your agent and review any hook approvals.'
    Write-FuselierLine 'Run claude or codex as usual.'
    Write-FuselierNote 'For session controls, rerun the installer and choose Launch a session.'
} else {
    Write-FuselierLine ''
    Write-FuselierLine 'Uninstall finished.'
    Write-FuselierNote 'Start a fresh agent session to load changes.'
}
} finally { Restore-FuselierTerminal }
