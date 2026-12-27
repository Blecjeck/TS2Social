param([string]$Objects=$env:TS2_OBJECTS,[string]$Game=$env:TS4_GAME,[string]$Python="python")
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
if (!$Objects) {
    $base=(Get-ItemProperty 'HKLM:\SOFTWARE\WOW6432Node\EA GAMES\The Sims 2 Mansion and Garden Stuff').'Install Dir'
    $Objects=Join-Path $base 'TSData\Res\Objects\objects.package'
}
if (!$Game) {
    $Game=(Get-ItemProperty 'HKLM:\SOFTWARE\WOW6432Node\Maxis\The Sims 4').'Install Dir'
}
$env:TS2_OBJECTS=(Resolve-Path -LiteralPath $Objects).Path
$env:TS4_GAME=(Resolve-Path -LiteralPath $Game).Path
if (!(Test-Path -LiteralPath "$env:TS4_GAME\Game\Bin\python37_x64.dll")) {throw 'Python 3.7 game library missing'}
& $python extract.py
if ($LASTEXITCODE) {throw 'Extraction failed'}
pwsh -NoProfile -File build37.ps1 "exec(open('test_build.txt').read())"
if ($LASTEXITCODE) {throw 'Tests failed'}
& $python -c "import zipfile as z; f=z.ZipFile('TS2Social.ts4script','w'); f.write('ts2social.pyc'); f.close(); f=z.ZipFile('TS2Social.ts4script'); assert f.testzip() is None and f.namelist()==['ts2social.pyc']; print('Archive OK')"
if ($LASTEXITCODE) {throw 'Archive failed'}
pwsh -NoProfile -File build37.ps1 "exec(open('verify.txt').read())"
if ($LASTEXITCODE) {throw 'Game bytecode check failed'}
