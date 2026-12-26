# Maestro ajani kurulum betigi (Windows 10/11, PowerShell 5.1 ve sonrasi).
#
# Yeni kurulum (yukseltilmis PowerShell: "Yonetici olarak calistir"):
#   & ([scriptblock]::Create((irm https://maestro.ornek.com/pwa/ajan/kur.ps1))) -Kod XXXX-XXXX -Ad "Ev PC"
#
# Var olan kurulumu gunceller (kimlik korunur, kod gerekmez):
#   & ([scriptblock]::Create((irm https://maestro.ornek.com/pwa/ajan/kur.ps1)))
#
# Kendini guncelleyemeyen eski servis (0.3.0) icin once Maestro'da durdurma
# kodu alin (maestro-ajan durdurma-kodu <ajan>), sonra:
#   & ([scriptblock]::Create((irm https://maestro.ornek.com/pwa/ajan/kur.ps1))) -DurdurmaKodu ABCD-EFGH
#
# Parametreler ortamdan da verilebilir: MAESTRO_KOD, MAESTRO_AD,
# MAESTRO_MERKEZ, MAESTRO_DURDURMA_KODU. Betigi sunan merkez kendi adresini
# asagidaki $sunanMerkez satirina yazar; betik baska yoldan alindiysa -Merkez
# gerekir.
#
# GUVEN NOTU (durustce): Bu betik Ed25519 imzasini DOGRULAMAZ; PowerShell'de
# ek arac olmadan Ed25519 yoktur. Ilk kurulumda guven yalniz merkeze olan
# TLS baglantisina ve bildirimdeki SHA-256 ozetine dayanir: indirilen ikilinin
# boyutu ve ozeti bildirim.json'dakiyle karsilastirilir. Bildirim ve imzasi
# kurulum komutuna verilir; kurulan ajan bundan sonraki her guncellemede
# imzayi kendisi dogrular ve imzasi tutmayan hicbir ikiliyi kurmaz. Var olan
# servis guncellenirken yeni ikiliyi servisin kendisi (calisan, imzayi bilen
# surum) dogrular.
param(
    [string]$Kod = $env:MAESTRO_KOD,
    [string]$Ad = $env:MAESTRO_AD,
    [string]$Merkez = $env:MAESTRO_MERKEZ,
    [string]$DurdurmaKodu = $env:MAESTRO_DURDURMA_KODU
)

function Write-MaestroHata([string]$Ileti) {
    Write-Host "maestro kurulum: $Ileti" -ForegroundColor Red
}

$sunanMerkez = '@MAESTRO_MERKEZ@'
if (-not $Merkez -and $sunanMerkez -notlike '@*') { $Merkez = $sunanMerkez }
if (-not $Merkez) {
    Write-MaestroHata "Merkez adresi gerekli: -Merkez https://maestro.ornek.com/pwa/ajan"
    return
}
$Merkez = $Merkez.Trim().TrimEnd('/')
if ($Merkez -notmatch '^https://' -and $Merkez -notmatch '^http://(127\.0\.0\.1|localhost)(:[0-9]+)?(/|$)') {
    Write-MaestroHata "Merkez adresi https:// ile başlamalı: $Merkez"
    return
}

$kimlik = [Security.Principal.WindowsIdentity]::GetCurrent()
$yonetici = (New-Object Security.Principal.WindowsPrincipal($kimlik)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $yonetici) {
    Write-MaestroHata "Bu betik yükseltilmiş bir PowerShell ister. Başlat menüsünde PowerShell'e sağ tıklayıp 'Yönetici olarak çalıştır' seçin ve komutu yeniden yapıştırın. Hiçbir şey değiştirilmedi."
    return
}

$mimari = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
if ($mimari -ne 'AMD64') {
    Write-MaestroHata "Bu işlemci mimarisi için ajan yok: $mimari (yalnız 64 bit x86 / AMD64)."
    return
}
$platform = 'windows/amd64'

$servis = Get-Service -Name MaestroAjan -ErrorAction SilentlyContinue
if (-not $servis -and -not $Kod) {
    Write-MaestroHata "Bu cihazda Maestro servisi yok; yeni kurulum için eşleştirme kodu gerekir. Maestro'da: maestro-ajan kod --ad `"Ev PC`" ve bu komutu -Kod KOD ile çalıştırın."
    return
}

try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch { }

# Indirme klasoru indirmeden once ve yalniz SYSTEM ile Administrators'a acik
# olusturulur: ozet denetiminden sonra, yukseltilmis calistirmadan once dosyayi
# ayni kullanicinin yukseltilmemis bir sureci degistiremesin. Kullanicinin kendi
# %TEMP%'i olmaz; ust klasorun sahibi alt klasoru yeniden adlandirabilir.
$gecici = Join-Path (Join-Path ([Environment]::GetFolderPath('Windows')) 'Temp') ('maestro-kur-' + [guid]::NewGuid().ToString('N'))
$guvenlik = New-Object Security.AccessControl.DirectorySecurity
$guvenlik.SetSecurityDescriptorSddlForm('O:BAD:PAI(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)')
try {
    if ($PSVersionTable.PSEdition -eq 'Core') {
        [IO.FileSystemAclExtensions]::Create((New-Object IO.DirectoryInfo $gecici), $guvenlik)
    } else {
        [void][IO.Directory]::CreateDirectory($gecici, $guvenlik)
    }
} catch {
    Write-MaestroHata "İndirme klasörü oluşturulamadı ($gecici): $($_.Exception.Message)"
    return
}
$eskiIlerleme = $ProgressPreference
$ProgressPreference = 'SilentlyContinue'
try {
    $bildirimYol = Join-Path $gecici 'bildirim.json'
    $exe = Join-Path $gecici 'maestro-ajan-istemci.exe'
    Write-Host "Bildirim alınıyor: $Merkez/surum/bildirim.json"
    try {
        Invoke-WebRequest -UseBasicParsing -Uri "$Merkez/surum/bildirim.json" -OutFile $bildirimYol
        Invoke-WebRequest -UseBasicParsing -Uri "$Merkez/surum/bildirim.json.imza" -OutFile "$bildirimYol.imza"
    } catch {
        Write-MaestroHata "Sürüm bildirimi alınamadı: $($_.Exception.Message)"
        return
    }
    $bildirim = Get-Content -Raw -Encoding UTF8 -Path $bildirimYol | ConvertFrom-Json
    $dosya = $bildirim.dosyalar.$platform
    if (-not $dosya) {
        Write-MaestroHata "Bildirimde $platform için ikili yok (sürüm $($bildirim.surum))."
        return
    }
    if ($dosya.ad -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]*\.exe$' -or $dosya.ad -match '\.\.' -or $dosya.sha256 -notmatch '^[0-9a-f]{64}$') {
        Write-MaestroHata "Bildirimdeki dosya bilgisi geçersiz; kurulum yapılmadı."
        return
    }
    Write-Host "Sürüm $($bildirim.surum) (sıra $($bildirim.sira)) indiriliyor: $($dosya.ad), $($dosya.boyut) bayt"
    try {
        Invoke-WebRequest -UseBasicParsing -Uri "$Merkez/indir/$($dosya.ad)" -OutFile $exe
    } catch {
        Write-MaestroHata "İkili indirilemedi: $($_.Exception.Message)"
        return
    }
    $boyut = (Get-Item -LiteralPath $exe).Length
    $ozet = (Get-FileHash -Algorithm SHA256 -LiteralPath $exe).Hash.ToLowerInvariant()
    if ($boyut -ne [int64]$dosya.boyut -or $ozet -ne $dosya.sha256) {
        Write-MaestroHata "İndirilen dosya bildirimle tutmuyor (boyut $boyut / $($dosya.boyut), SHA-256 $ozet); dosya silindi, kurulum yapılmadı."
        return
    }
    Write-Host "SHA-256 özeti bildirimle tutuyor: $ozet"

    $arg = @('kur', '--merkez', $Merkez, '--bildirim', $bildirimYol)
    if ($Kod) { $arg += @('--kod', $Kod) }
    if ($Ad) { $arg += @('--ad', $Ad) }
    if ($DurdurmaKodu) { $arg += @('--durdurma-kodu', $DurdurmaKodu) }
    & $exe @arg
    $cikis = $LASTEXITCODE
    if ($cikis -ne 0) {
        Write-MaestroHata "Kurulum komutu $cikis koduyla bitti (ayrıntı yukarıda)."
    } else {
        Write-Host 'Kurulum tamam.' -ForegroundColor Green
    }
} finally {
    $ProgressPreference = $eskiIlerleme
    Remove-Item -LiteralPath $gecici -Recurse -Force -ErrorAction SilentlyContinue
}
