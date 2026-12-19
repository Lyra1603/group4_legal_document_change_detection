# No network requests or demo runtime writes. Run after creating .venv.
$ErrorActionPreference = 'Stop'
$launcher = Join-Path (Split-Path -Parent $PSScriptRoot) 'scripts/start-shared-demo.ps1'
$tokens = $null
$errors = $null
[System.Management.Automation.Language.Parser]::ParseFile($launcher, [ref]$tokens, [ref]$errors) | Out-Null
if ($errors) { throw ($errors -join [Environment]::NewLine) }

function Assert-Refused([hashtable] $Arguments, [string] $Expected) {
    try { & $launcher @Arguments }
    catch {
        if ($_.Exception.Message -notlike "*$Expected*") { throw }
        return
    }
    throw "Expected refusal: $Expected"
}

Assert-Refused @{ CheckProviders = $true } 'requires -ProviderEnvFile'
Assert-Refused @{ ProviderEnvFile = 'deploy/lightrag/.env.example' } 'must be an ignored'
Assert-Refused @{ DocumentGraphFile = ('missing-' + [Guid]::NewGuid() + '.json') } 'invalid input'
Assert-Refused @{ BuildGraph = $true; DocumentGraphFile = 'example.json' } 'builds both artifacts'
Assert-Refused @{ CheckProviders = $true; ProviderEnvFile = 'demo'; BuildGraph = $true } 'separately'
Assert-Refused @{ KnowledgeResults = 'test' } 'Incomplete -KnowledgeResults'
$listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
try {
    $listener.Start()
    Assert-Refused @{ Port = $listener.LocalEndpoint.Port } 'Cannot bind'
} finally { $listener.Stop() }
Write-Host 'Launcher syntax and 7 guard checks passed.'
