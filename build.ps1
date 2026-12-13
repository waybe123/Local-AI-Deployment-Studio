$name='LocalAIDeploymentStudio'
$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
$dest=Join-Path $PWD 'dist'
if(Test-Path $dest){throw 'Use a clean build folder'}
New-Item -ItemType Directory $dest | Out-Null
function Get-VerifiedArchive($url,$hash,$folder){
 $tmp=[IO.Path]::GetTempFileName()+'.zip'
 curl.exe -fsSL --retry 3 $url -o $tmp
 if((Get-FileHash $tmp).Hash -ne $hash){throw 'Checksum mismatch'}
 Expand-Archive $tmp "$dest/$folder"
 Remove-Item -LiteralPath $tmp
}
Get-VerifiedArchive https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip 4ACBED6DD1C744B0376E3B1CF57CE906F9DC9E95E68824584C8099A63025A3C3 runtime
Add-Content "$dest/runtime/python312._pth" '..'
Copy-Item studio.py,base.py,index.html,LICENSE,NOTICE* $dest
go build -trimpath -o "$dest/$name.exe" launcher.go
if($LASTEXITCODE){throw 'Build failed'}
Get-VerifiedArchive https://github.com/ggml-org/llama.cpp/releases/download/b13171/llama-b13171-bin-win-vulkan-x64.zip 71436f810fce3195ce5f90603184cc14da31f5401c60d1624ef8c723ff74a0cd engine
Get-ChildItem dist/engine/*.exe -Exclude llama-server.exe | Remove-Item
tar.exe -a -cf "$name-win-x64.zip" -C dist .
if($LASTEXITCODE){throw 'Archive failed'}
Get-FileHash "$name-win-x64.zip"
