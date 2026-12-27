$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    & .\node_modules\.bin\tsc.cmd --noEmit
    if ($LASTEXITCODE -ne 0) { throw "TypeScript failed ($LASTEXITCODE)" }

    & .\node_modules\.bin\eslint.cmd src --ext .tsx,.ts --max-warnings 0
    if ($LASTEXITCODE -ne 0) { throw "ESLint failed ($LASTEXITCODE)" }

    # Avoid absolute Jest globs that skip worktrees under .codex.
    & npm.cmd test -- --watchAll=false --runInBand '--testMatch=**/src/**/*.{spec,test}.{js,jsx,ts,tsx}'
    if ($LASTEXITCODE -ne 0) { throw "Jest failed ($LASTEXITCODE)" }
} finally {
    Pop-Location
}
