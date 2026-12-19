# Starts the Windows shared demo; corpus artifacts can be built explicitly.
[CmdletBinding()]
param(
    [ValidateRange(0, 65535)][int] $Port = 8002,
    [string] $ProviderEnvFile,
    [string] $DocumentGraphFile,
    [string] $SemanticGraphCases,
    [string] $KnowledgeResults,
    [switch] $BuildGraph,
    [switch] $CheckProviders
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repo '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Missing .venv\Scripts\python.exe. Create a Windows virtual environment and install requirements-demo.txt first.'
}
if ($CheckProviders -and -not $ProviderEnvFile) {
    throw '-CheckProviders requires -ProviderEnvFile.'
}
if ($BuildGraph -and ($DocumentGraphFile -or $SemanticGraphCases -or $KnowledgeResults)) {
    throw '-BuildGraph builds both artifacts. Use it separately from existing graph data options.'
}
if ($CheckProviders -and ($BuildGraph -or $DocumentGraphFile -or $SemanticGraphCases -or $KnowledgeResults)) {
    throw 'Use -CheckProviders separately from demo data options.'
}

function Resolve-DemoPath([string] $Path, [string] $Type, [string] $Flag) {
    if (-not [IO.Path]::IsPathRooted($Path)) { $Path = Join-Path $repo $Path }
    if (-not (Test-Path -LiteralPath $Path -PathType $Type)) {
        throw "Missing or invalid input for $Flag."
    }
    return (Get-Item -LiteralPath $Path -Force).FullName
}

function Confirm-DemoDependencies {
    & $python -c 'import fastapi, uvicorn, multipart, docx, httpx'
    if ($LASTEXITCODE -ne 0) {
        throw 'Demo dependencies missing or broken. Install requirements-demo.txt in the project .venv.'
    }
}

$argv = @('-m', 'backend.shared_demo', '--host', '127.0.0.1')
if ($ProviderEnvFile) {
    $config = Resolve-DemoPath $ProviderEnvFile Leaf '-ProviderEnvFile'
    $configRoot = Join-Path $repo 'deploy\lightrag'
    $name = Split-Path -Leaf $config
    if ((Split-Path -Parent $config) -ne $configRoot -or $name -notlike '.env.*' -or $name -eq '.env.example') {
        throw 'Provider config must be an ignored deploy/lightrag/.env.* file, not .env.example.'
    }
    # Check the index as well as ignore rules: a tracked override is not private.
    & git -C $repo check-ignore -q -- "deploy/lightrag/$name"
    if ($LASTEXITCODE -ne 0) { throw 'Provider config is not ignored by Git.' }
    $argv += @('--provider-env-file', $config)
}
if ($CheckProviders) { Confirm-DemoDependencies; $argv += '--check-providers' }
if ($DocumentGraphFile) { $argv += @('--document-graph-file', (Resolve-DemoPath $DocumentGraphFile Leaf '-DocumentGraphFile')) }
if ($SemanticGraphCases) { $argv += @('--semantic-graph-cases', (Resolve-DemoPath $SemanticGraphCases Leaf '-SemanticGraphCases')) }
if ($KnowledgeResults) {
    $knowledgePath = Resolve-DemoPath $KnowledgeResults Container '-KnowledgeResults'
    foreach ($file in @('attribute-index.json', 'attributes.jsonl', 'nodes.json', 'relations.json')) {
        if (-not (Test-Path -LiteralPath (Join-Path $knowledgePath $file) -PathType Leaf)) {
            throw "Incomplete -KnowledgeResults folder: missing $file. Use the output of backend.civil_semantic_cli in corpus mode."
        }
    }
    $argv += @('--knowledge-results', $knowledgePath)
}

if (-not $CheckProviders) {
    # Catch an occupied port before creating runtime files; uvicorn still owns the bind.
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, $Port)
    try {
        $listener.Start()
        $Port = $listener.LocalEndpoint.Port
    }
    catch { throw "Cannot bind 127.0.0.1:${Port}. Choose a free -Port or use -Port 0; leave the other demo running." }
    finally { $listener.Stop() }

    $argv += @('--port', "$Port")
    Confirm-DemoDependencies
    if ($ProviderEnvFile) {
        if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
            throw 'Docker CLI is missing. Start the offline demo without -ProviderEnvFile, or install Docker Desktop for LightRAG.'
        }
        & docker info --format '{{.ServerVersion}}' 2>$null | Out-Null
        if ($LASTEXITCODE -ne 0) {
            throw 'Docker Engine is unavailable to this session. Start Docker Desktop and check docker info, or omit -ProviderEnvFile to run offline.'
        }
    }
    $runBase = Join-Path $repo 'runtime\lightrag'
    foreach ($dir in @((Split-Path -Parent $runBase), $runBase)) {
        if (Test-Path -LiteralPath $dir) {
            $item = Get-Item -LiteralPath $dir -Force
            if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                throw 'Runtime parent path must be a regular directory.'
            }
        } else {
            New-Item -ItemType Directory -Path $dir | Out-Null
        }
    }
    $run = Join-Path $runBase ('shared-windows-' + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $run | Out-Null
    $argv += @('--runtime-dir', $run)
}

# Provider settings are read from the opted-in file only. Restore the caller's
# environment even when the child exits unsuccessfully or Ctrl+C is pressed.
# LEGAL_DEADLINE_SECONDS is a non-credential application setting, not a provider override.
$saved = @{}
Push-Location -LiteralPath $repo
try {
    $prefix = '^(POCS_|HCI_|AI_|GROQ_|JINA_|OPENAI_|ANTHROPIC_|GEMINI_|LEGAL_|LIGHTRAG_)'
    Get-ChildItem Env: | Where-Object { $_.Name -match $prefix -and $_.Name -ne 'LEGAL_DEADLINE_SECONDS' } | ForEach-Object {
        $saved[$_.Name] = $_.Value
        Remove-Item -LiteralPath "Env:$($_.Name)"
    }
    if ($BuildGraph) {
        $direct = Join-Path $run 'direct-graph'
        $knowledge = Join-Path $run 'knowledge'
        Write-Host 'Building direct relations and semantic results from the checked-out DOCX corpus.'
        & $python -m backend.document_graph_cli --mode corpus --output-dir $direct
        if ($LASTEXITCODE -ne 0) { throw 'Direct graph build failed; the demo has not started.' }
        & $python -m backend.civil_semantic_cli --output-dir $knowledge
        if ($LASTEXITCODE -ne 0) { throw 'Semantic graph build failed; the demo has not started.' }
        $argv += @('--document-graph-file', (Join-Path $direct 'document-graph.json'), '--knowledge-results', $knowledge)
        Write-Host "Reuse for another launch: -DocumentGraphFile '$direct\document-graph.json' -KnowledgeResults '$knowledge'"
    }
    if (-not $CheckProviders) {
        Write-Host "Starting shared demo: http://127.0.0.1:$Port/  |  Ctrl+C to stop."
        if (-not $ProviderEnvFile) { Write-Host 'Local mode: no provider file and no inherited provider configuration.' }
    }
    & $python @argv
    if ($LASTEXITCODE -ne 0) { throw "Shared demo command failed (exit $LASTEXITCODE)." }
} finally {
    foreach ($key in $saved.Keys) { Set-Item -LiteralPath "Env:$key" -Value $saved[$key] }
    Pop-Location
}
