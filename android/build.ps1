param([Parameter(Mandatory)][string]$Build,[Parameter(Mandatory)][string]$Output)
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot
$bt=Join-Path $env:ANDROID_HOME 'build-tools\36.0.0'
$jar=Join-Path $env:ANDROID_HOME 'platforms\android-36.1\android.jar'
$keys=Join-Path $env:LOCALAPPDATA 'EasyDeskSigning'
New-Item -ItemType Directory -Force -Path "$Build\classes","$Build\dex",$Output,$keys | Out-Null
function Assert-BuildResult {if ($LASTEXITCODE -ne 0) {throw "Build step failed $LASTEXITCODE"}}
# Pin the message bridge and ship the upstream license. No Gradle installation required.
$webkit=Join-Path $Build 'webkit.aar'
$bridge=Join-Path $Build 'webkit.jar'
$digest='265604786EA1C9679E3F860F7F13072375C141F46DB9092ED8EF5ECD599A516D'
if(!(Test-Path -LiteralPath $webkit)){
    Invoke-WebRequest 'https://dl.google.com/dl/android/maven2/androidx/webkit/webkit/1.14.0/webkit-1.14.0.aar' -OutFile $webkit
}
if((Get-FileHash -LiteralPath $webkit).Hash -ne $digest){throw 'AndroidX WebKit checksum mismatch'}
$archive=[IO.Compression.ZipFile]::OpenRead($webkit)
try {
    [IO.Compression.ZipFileExtensions]::ExtractToFile($archive.GetEntry('classes.jar'),$bridge,$true)
    [IO.Compression.ZipFileExtensions]::ExtractToFile($archive.GetEntry('META-INF/androidx/webkit/webkit/LICENSE.txt'),"$Build\dex\AndroidX-WebKit-LICENSE.txt",$true)
} finally {$archive.Dispose()}
& "$bt\aapt.exe" package -f -M "$PSScriptRoot\AndroidManifest.xml" -S "$PSScriptRoot\res" -A "$root\ui" -I $jar -F "$Build\base.apk"
Assert-BuildResult
$sources = (Get-ChildItem -LiteralPath $PSScriptRoot -Filter '*.java' -File).FullName
& "$env:JAVA_HOME\bin\javac.exe" --release 11 -classpath "$jar;$bridge" -encoding UTF-8 -d "$Build\classes" @sources
Assert-BuildResult
if(Test-Path "$Build\classes.jar"){Remove-Item -LiteralPath "$Build\classes.jar"}
[IO.Compression.ZipFile]::CreateFromDirectory("$Build\classes","$Build\classes.jar")
& "$bt\d8.bat" --min-api 26 --lib $jar --output "$Build\dex" "$Build\classes.jar" $bridge
Assert-BuildResult
Push-Location "$Build\dex"
try { & "$bt\aapt.exe" add "$Build\base.apk" classes.dex AndroidX-WebKit-LICENSE.txt; Assert-BuildResult } finally {Pop-Location}
& "$bt\zipalign.exe" -f 4 "$Build\base.apk" "$Build\aligned.apk"
Assert-BuildResult
if(!(Test-Path "$keys\release.p12")){
 if(Test-Path "$keys\password.xml"){throw 'Signing key is missing'}
 $bytes=New-Object byte[] 32
 [Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
 ConvertTo-SecureString ([Convert]::ToBase64String($bytes)) -AsPlainText -Force | Export-Clixml "$keys\password.xml"
}
$env:ED_STORE=([Net.NetworkCredential]::new('',(Import-Clixml "$keys\password.xml"))).Password
try {
 if(!(Test-Path "$keys\release.p12")){
  & "$env:JAVA_HOME\bin\keytool.exe" -genkeypair -alias easydesk -keystore "$keys\release.p12" -storepass:env ED_STORE -keyalg RSA -keysize 3072 -validity 10000 -dname "CN=EasyDesk"
  Assert-BuildResult
 }
 $version=([xml](Get-Content -LiteralPath "$PSScriptRoot\AndroidManifest.xml" -Raw)).manifest.versionName
 $apk="$Output\EasyDesk-$version.apk"
 & "$bt\apksigner.bat" sign --ks "$keys\release.p12" --ks-pass env:ED_STORE --v4-signing-enabled false --out $apk "$Build\aligned.apk"
 Assert-BuildResult
 & "$bt\apksigner.bat" verify --verbose $apk
 Assert-BuildResult
} finally {Remove-Item Env:\ED_STORE}
