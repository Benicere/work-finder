# Ventana del radar de ofertas: imposible de ignorar, con un boton que lleva directo a la oferta.
# La abre radar.py (ciclo) cuando hay ofertas para mostrar. Mira data\radar\ventana.json cada 2 s
# y lo relee solo si cambió (ofertas nuevas y "mensaje listo" aparecen solas); escribe lo que hagas
# en acciones.jsonl. Siempre encima, centrada en el monitor principal, no se puede mover ni minimizar.
# Durante una partida se esconde y vuelve a aparecer al terminar (los juegos vienen en ventana.json,
# de WF_JUEGOS; por defecto League of Legends.exe).
#
#   -Datos X       carpeta de datos del radar (por defecto ..\data\radar)
#   -Demo          muestra ofertas de ejemplo (no escribe nada)
#   -CapturaPng X  dibuja la ventana de ejemplo en el PNG X sin mostrarla
#   -CapturaPng X -Datos D  dibuja lo que hay en D\ventana.json (prueba del contrato con Python)
#   -ConMotivos    (con -CapturaPng) dibuja abierto el panel de motivos de "No me interesa"
param(
    [string]$Datos,
    [switch]$Demo,
    [string]$CapturaPng,
    [switch]$ConMotivos
)

$ErrorActionPreference = 'Stop'
if (-not $Datos) { $Datos = Join-Path (Split-Path $PSScriptRoot -Parent) 'data\radar' }
$ArchivoVentana  = Join-Path $Datos 'ventana.json'
$ArchivoAcciones = Join-Path $Datos 'acciones.jsonl'
$ArchivoLatido   = Join-Path $Datos 'ventana.latido'
$Juegos = @('League of Legends')   # proceso sin .exe (la partida, no LeagueClientUx); ventana.json lo pisa
$UltimaEscritura = [datetime]::MinValue   # fecha de ventana.json la última vez que se leyó
$Prueba = [bool]($Demo -or $CapturaPng)
$DatosDeArchivo = [bool]($CapturaPng -and $PSBoundParameters.ContainsKey('Datos'))   # captura con datos reales

if (-not $CapturaPng) {
    $mutex = New-Object Threading.Mutex($false, 'Local\work-finder-ventana')
    if (-not $mutex.WaitOne(0)) { exit }   # ya hay una ventana abierta: esa se actualiza sola
}

# --- datos ----------------------------------------------------------------------

function Ofertas-Demo {
    $ahora = [DateTimeOffset]::UtcNow
    @(
        [pscustomobject]@{
            id = 'demo:1'; titulo = 'Desarrollador Frontend Junior (React / Next.js)'; empresa = 'Estudio Pampa'
            fuente = 'Get on Board'; publicado = $ahora.AddMinutes(-12).ToString('o'); encontrado = 0
            jornada = 'Media jornada (4 h por día)'; puntaje = 86
            motivos = @('El puesto encaja con «Desarrollador frontend junior»', 'Pide lo que sabés: Next.js, React, Tailwind CSS', 'Media jornada (4 h por día)')
            alertas = @(); url = 'https://www.getonbrd.com/'; solicitudes = ''
            mensaje = 'Hola, vi la búsqueda de Frontend Junior. Trabajo con Next.js, React y Tailwind en sitios que están en producción, y tengo disponibilidad para las 4 h diarias que mencionan. Me encantaría contarles más.'
            mensaje_estado = 'listo'; telegram = $false; sin_ia = $false
        },
        [pscustomobject]@{
            id = 'demo:2'; titulo = 'Part-time Web Developer (Next.js + Supabase)'; empresa = 'Northwind Labs'
            fuente = 'Remotive'; publicado = $ahora.AddMinutes(-41).ToString('o'); encontrado = 0
            jornada = 'Media jornada (20 h por semana)'; puntaje = 78
            motivos = @('Pide lo que sabés: Next.js, Supabase, TypeScript', 'Remoto LATAM')
            alertas = @('Pide inglés fluido'); url = 'https://remotive.com/'; solicitudes = ''
            mensaje = ''; mensaje_estado = 'generando'; telegram = $true; sin_ia = $false
        }
    )
}

function Archivo-Cambio {
    # Python reescribe ventana.json solo cuando cambia algo: si la fecha es la misma, no se relee.
    if ($Prueba -and -not $DatosDeArchivo) { return $true }
    try { $f = [IO.File]::GetLastWriteTimeUtc($ArchivoVentana) } catch { return $true }
    if ($f -eq $script:UltimaEscritura) { return $false }
    $script:UltimaEscritura = $f
    return $true
}

function Leer-Ofertas {
    if ($Prueba -and -not $DatosDeArchivo) { return @(Ofertas-Demo) }
    try {
        $j = Get-Content -Raw -Encoding UTF8 $ArchivoVentana | ConvertFrom-Json
        $juegos = @($j.juegos | ForEach-Object { [IO.Path]::GetFileNameWithoutExtension([string]$_) } | Where-Object { $_ })
        if ($juegos.Count) { $script:Juegos = $juegos }
        return @($j.ofertas | Where-Object { $_ })
    } catch {
        $script:UltimaEscritura = [datetime]::MinValue   # se reintenta en el próximo tic
        return @()
    }
}

function Url-Segura([string]$url) {
    # Solo http(s) absoluta, sin espacios ni comillas: la url la carga la empresa (p. ej. applicationLink
    # de Himalayas) y se le pasa a Chrome por línea de comandos.
    if (-not $url -or $url -match '[\s"''`<>^|]') { return $null }
    $u = $null
    if (-not [uri]::TryCreate($url, [UriKind]::Absolute, [ref]$u)) { return $null }
    if ($u.Scheme -ne 'http' -and $u.Scheme -ne 'https') { return $null }
    return $u.AbsoluteUri
}

function Anotar-Accion([string]$id, [string]$accion, [string]$motivo) {
    if ($Prueba) { return }
    $linea = (ConvertTo-Json -Compress -InputObject ([ordered]@{
        id = $id; accion = $accion; motivo = $motivo; cuando = (Get-Date).ToString('o') })) + "`n"
    $utf8 = New-Object Text.UTF8Encoding($false)
    for ($i = 0; $i -lt 5; $i++) {
        try { [IO.File]::AppendAllText($ArchivoAcciones, $linea, $utf8); return } catch { Start-Sleep -Milliseconds 150 }
    }
}

function Hace($o) {
    $f = $null
    try { if ($o.publicado) { $f = [DateTimeOffset]::Parse([string]$o.publicado) } } catch { }
    if (-not $f -and $o.encontrado) { $f = [DateTimeOffset]::FromUnixTimeSeconds([long]$o.encontrado) }
    if (-not $f) { return '' }
    $d = [DateTimeOffset]::Now - $f
    if ($d.TotalMinutes -lt 1)  { return 'RECIÉN PUBLICADA' }
    if ($d.TotalMinutes -lt 60) { return "HACE $([int][Math]::Floor($d.TotalMinutes)) MIN" }
    if ($d.TotalHours -lt 24)   { return "HACE $([int][Math]::Floor($d.TotalHours)) H" }
    $n = [int][Math]::Floor($d.TotalDays)
    if ($n -eq 1) { 'HACE 1 DÍA' } else { "HACE $n DÍAS" }
}

function Buscar-Chrome {
    foreach ($r in @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
                     "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
                     "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe")) {
        if ($r -and (Test-Path $r)) { return $r }
    }
    return $null
}

# --- ventana --------------------------------------------------------------------

$XamlVentana = @'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Radar de ofertas: entrá primero" WindowStyle="None" ResizeMode="NoResize"
        Topmost="True" ShowInTaskbar="True" WindowStartupLocation="Manual"
        Background="#070B14" FontFamily="Segoe UI" UseLayoutRounding="True">
  <Window.Resources>
    <ControlTemplate x:Key="Boton" TargetType="Button">
      <Border x:Name="Fondo" Background="{TemplateBinding Background}" CornerRadius="14"
              BorderBrush="{TemplateBinding BorderBrush}" BorderThickness="{TemplateBinding BorderThickness}"
              Padding="{TemplateBinding Padding}">
        <ContentPresenter HorizontalAlignment="Center" VerticalAlignment="Center"/>
      </Border>
      <ControlTemplate.Triggers>
        <Trigger Property="IsMouseOver" Value="True"><Setter TargetName="Fondo" Property="Opacity" Value="0.85"/></Trigger>
        <Trigger Property="IsPressed" Value="True"><Setter TargetName="Fondo" Property="Opacity" Value="0.7"/></Trigger>
        <Trigger Property="IsEnabled" Value="False"><Setter TargetName="Fondo" Property="Opacity" Value="0.45"/></Trigger>
      </ControlTemplate.Triggers>
    </ControlTemplate>
  </Window.Resources>
  <Border x:Name="Marco" BorderThickness="14" BorderBrush="#00E58F" Background="#0B1220">
    <Grid Margin="44,30,44,24">
      <Grid.RowDefinitions>
        <RowDefinition Height="Auto"/>
        <RowDefinition Height="Auto"/>
        <RowDefinition Height="*"/>
        <RowDefinition Height="Auto"/>
      </Grid.RowDefinitions>
      <DockPanel Grid.Row="0">
        <Border DockPanel.Dock="Left" Background="#00E58F" CornerRadius="8" Padding="12,5">
          <TextBlock Text="RADAR DE OFERTAS" Foreground="#04130C" FontSize="16" FontWeight="Black"/>
        </Border>
        <TextBlock x:Name="Contador" DockPanel.Dock="Right" VerticalAlignment="Center" FontSize="17"
                   FontWeight="SemiBold" Foreground="#8FA3BF"/>
        <TextBlock Margin="14,0,0,0" VerticalAlignment="Center" FontSize="17" FontWeight="SemiBold"
                   Foreground="#8FA3BF" Text="Entrá entre los primeros postulantes"/>
      </DockPanel>
      <TextBlock x:Name="Titulo" Grid.Row="1" Margin="0,14,0,18" FontFamily="Segoe UI Black" FontSize="54"
                 Foreground="#FFFFFF" TextWrapping="Wrap"/>
      <ScrollViewer Grid.Row="2" VerticalScrollBarVisibility="Auto" Focusable="False">
        <StackPanel x:Name="Lista"/>
      </ScrollViewer>
      <TextBlock x:Name="Pie" Grid.Row="3" Margin="0,12,0,0" FontSize="14" Foreground="#5E7290"
                 Text="Abrir oferta la marca como vista · No me interesa ajusta el filtro · Recordarme la esconde 1 hora"/>
    </Grid>
  </Border>
</Window>
'@

Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase, System.Xaml
$ventana = [Windows.Markup.XamlReader]::Parse($XamlVentana)
$el = @{}
foreach ($n in 'Marco', 'Contador', 'Titulo', 'Lista', 'Pie') { $el[$n] = $ventana.FindName($n) }
$Plantilla = $ventana.FindResource('Boton')

function Color([string]$hex) { [Windows.Media.ColorConverter]::ConvertFromString($hex) }
function Pincel([string]$hex) { New-Object Windows.Media.SolidColorBrush (Color $hex) }

function Chip([string]$texto, [string]$fondo, [string]$frente = '#04130C') {
    $b = New-Object Windows.Controls.Border -Property @{
        Background = (Pincel $fondo); CornerRadius = 8; Padding = '12,5'; Margin = '0,0,10,8' }
    $b.Child = New-Object Windows.Controls.TextBlock -Property @{
        Text = $texto; Foreground = (Pincel $frente); FontSize = 16; FontWeight = 'Black' }
    return $b
}

function Boton([string]$texto, [string]$fondo, [string]$frente, [double]$tam, [string]$id, [string]$borde = '',
               [double]$alto = 60) {
    $b = New-Object Windows.Controls.Button -Property @{
        Template = $Plantilla; Background = (Pincel $fondo); Foreground = (Pincel $frente)
        Cursor = [Windows.Input.Cursors]::Hand; Padding = '22,0'; Height = $alto; Margin = '0,0,12,0'; Tag = $id }
    if ($borde) { $b.BorderBrush = Pincel $borde; $b.BorderThickness = 2 }
    $b.Content = New-Object Windows.Controls.TextBlock -Property @{ Text = $texto; FontSize = $tam; FontWeight = 'Bold' }
    return $b
}

$tarjetas = @{}      # id -> @{ Tarjeta; Copiar; Oferta }
$atendidas = @{}     # id -> hasta cuando no se muestra en esta ventana

function Texto-Copiar($o) {
    if ($o.mensaje) { return 'Copiar mensaje' }
    switch ([string]$o.mensaje_estado) {
        'generando'    { 'Generando mensaje…' }
        'sin_recursos' { 'Mensaje en espera (PC ocupada)' }
        'error'        { 'Sin mensaje' }
        default        { 'Preparando mensaje…' }
    }
}

function Nueva-Tarjeta($o) {
    $t = New-Object Windows.Controls.Border -Property @{
        Background = (Pincel '#121C2E'); CornerRadius = 20; Padding = '28,22'; Margin = '0,0,0,16'
        BorderBrush = (Pincel '#1F2E47'); BorderThickness = 2 }
    $pila = New-Object Windows.Controls.StackPanel

    $chips = New-Object Windows.Controls.WrapPanel
    if ($o.jornada) { $chips.Children.Add((Chip ([string]$o.jornada).ToUpper() '#00E58F')) | Out-Null }
    $chips.Children.Add((Chip "PUNTAJE $($o.puntaje)" '#FFD23F')) | Out-Null
    $hace = Hace $o
    if ($hace) { $chips.Children.Add((Chip $hace '#00B3FF')) | Out-Null }
    $chips.Children.Add((Chip ([string]$o.fuente).ToUpper() '#26344D' '#DCE6F5')) | Out-Null
    if ($o.telegram) { $chips.Children.Add((Chip 'YA TE LLEGÓ AL CELULAR' '#26344D' '#DCE6F5')) | Out-Null }
    if ($o.sin_ia) { $chips.Children.Add((Chip 'PUNTAJE RÁPIDO (SIN IA)' '#26344D' '#DCE6F5')) | Out-Null }
    $pila.Children.Add($chips) | Out-Null

    $pila.Children.Add((New-Object Windows.Controls.TextBlock -Property @{
        Text = [string]$o.titulo; FontSize = 34; FontWeight = 'Bold'; Foreground = (Pincel '#FFFFFF')
        TextWrapping = 'Wrap'; Margin = '0,4,0,2' })) | Out-Null
    $sub = @([string]$o.empresa, [string]$o.solicitudes) | Where-Object { $_ }
    $pila.Children.Add((New-Object Windows.Controls.TextBlock -Property @{
        Text = ($sub -join '  ·  '); FontSize = 21; Foreground = (Pincel '#A9B8CF'); Margin = '0,0,0,12' })) | Out-Null

    foreach ($m in @($o.motivos)) {
        if (-not $m) { continue }
        $pila.Children.Add((New-Object Windows.Controls.TextBlock -Property @{
            Text = ([string][char]0x2714 + '  ' + $m); FontSize = 19; Foreground = (Pincel '#C9F7E3')
            TextWrapping = 'Wrap'; Margin = '0,0,0,4' })) | Out-Null
    }
    foreach ($a in @($o.alertas)) {
        if (-not $a) { continue }
        $pila.Children.Add((New-Object Windows.Controls.TextBlock -Property @{
            Text = ([string][char]0x26A0 + '  ' + $a); FontSize = 18; Foreground = (Pincel '#FFC266')
            TextWrapping = 'Wrap'; Margin = '0,0,0,4' })) | Out-Null
    }

    $botones = New-Object Windows.Controls.WrapPanel -Property @{ Margin = '0,16,0,0' }
    $abrir = Boton 'ABRIR OFERTA  →' '#00E58F' '#04130C' 26 $o.id '' 72
    $abrir.Padding = '40,0'; $abrir.Content.FontWeight = 'Black'
    $copiar = Boton (Texto-Copiar $o) '#1A2740' '#FFFFFF' 19 $o.id '#3A5275' 72
    $copiar.IsEnabled = [bool]$o.mensaje
    $no = Boton 'No me interesa' '#1A2740' '#FFB3B3' 19 $o.id '#5A3340' 72
    $luego = Boton "Recordarme`nen 1 h" '#1A2740' '#DCE6F5' 17 $o.id '#3A5275' 72
    $luego.Content.TextAlignment = 'Center'
    foreach ($b in $abrir, $copiar, $no, $luego) { $botones.Children.Add($b) | Out-Null }
    $pila.Children.Add($botones) | Out-Null

    # Motivo opcional de "No me interesa", en un clic.
    $panelNo = New-Object Windows.Controls.WrapPanel -Property @{ Margin = '0,14,0,0'; Visibility = 'Collapsed' }
    $panelNo.Children.Add((New-Object Windows.Controls.TextBlock -Property @{
        Text = '¿Por qué? (opcional)'; FontSize = 18; Foreground = (Pincel '#A9B8CF'); VerticalAlignment = 'Center'
        Margin = '0,0,14,0' })) | Out-Null
    foreach ($par in @(@('No encaja', 'no_encaja'), @('Sueldo', 'sueldo'), @('Empresa', 'empresa'),
                       @('Estafa', 'estafa'), @('Otro', 'otro'), @('Saltar', ''))) {
        $bm = Boton $par[0] '#26344D' '#FFFFFF' 17 "$($o.id)|$($par[1])" '' 46
        $bm.Margin = '0,0,8,6'
        $bm.Add_Click({ param($s) $p = ([string]$s.Tag).Split('|', 2); Atender $p[0] 'descartar' $p[1] })
        $panelNo.Children.Add($bm) | Out-Null
    }
    $pila.Children.Add($panelNo) | Out-Null
    $t.Child = $pila

    $abrir.Add_Click({ param($s) Abrir-Oferta ([string]$s.Tag) })
    $copiar.Add_Click({ param($s) Copiar-Mensaje ([string]$s.Tag) $s })
    $no.Tag = $panelNo
    $no.Add_Click({ param($s) $s.Tag.Visibility = 'Visible' })
    $luego.Add_Click({ param($s) Atender ([string]$s.Tag) 'posponer' '' })
    return @{ Tarjeta = $t; Copiar = $copiar; Oferta = $o }
}

function Atender([string]$id, [string]$accion, [string]$motivo) {
    Anotar-Accion $id $accion $motivo
    # Lo pospuesto puede volver a esta misma ventana pasada la hora; lo demas no vuelve.
    $script:atendidas[$id] = if ($accion -eq 'posponer') { (Get-Date).AddMinutes(59) } else { [datetime]::MaxValue }
    if ($script:tarjetas.ContainsKey($id)) {
        $el.Lista.Children.Remove($script:tarjetas[$id].Tarjeta)
        $script:tarjetas.Remove($id)
    }
    Actualizar-Titulo
    if ($script:tarjetas.Count -eq 0 -and -not $Prueba) { $script:cerrar = $true; $ventana.Close() }
}

function Abrir-Oferta([string]$id) {
    $url = Url-Segura ([string]$script:tarjetas[$id].Oferta.url)
    if ($url) {
        $chrome = Buscar-Chrome
        # Entre comillas: un solo argumento para Chrome, nunca parámetros de línea de comandos.
        if ($chrome) { Start-Process -FilePath $chrome -ArgumentList ('"' + $url + '"') } else { Start-Process $url }
    }
    Atender $id 'abrir' ''
}

function Copiar-Mensaje([string]$id, $boton) {
    $msg = [string]$script:tarjetas[$id].Oferta.mensaje
    if (-not $msg) { return }
    [Windows.Clipboard]::SetText($msg)
    $boton.Content.Text = '¡Copiado!'
}

function Actualizar-Titulo {
    $n = $script:tarjetas.Count
    $el.Titulo.Text = if ($n -le 1) { '¡Oferta para vos! Postulate ya' } else { "¡$n ofertas para vos! Postulate ya" }
    $el.Contador.Text = (Get-Date).ToString('HH:mm')
}

function Refrescar {
    $nuevas = $false
    if (-not (Archivo-Cambio)) { Actualizar-Titulo; return $nuevas }
    foreach ($o in Leer-Ofertas) {
        $id = [string]$o.id
        if ($script:atendidas.ContainsKey($id) -and $script:atendidas[$id] -gt (Get-Date)) { continue }
        if ($script:tarjetas.ContainsKey($id)) {
            # Puede haber llegado el mensaje para el reclutador.
            $t = $script:tarjetas[$id]
            $t.Oferta = $o
            if (-not ($t.Copiar.Content.Text -eq '¡Copiado!')) { $t.Copiar.Content.Text = Texto-Copiar $o }
            $t.Copiar.IsEnabled = [bool]$o.mensaje
            continue
        }
        $t = Nueva-Tarjeta $o
        $script:tarjetas[$id] = $t
        $el.Lista.Children.Add($t.Tarjeta) | Out-Null
        $nuevas = $true
    }
    Actualizar-Titulo
    return $nuevas
}

Refrescar | Out-Null
if (-not $Prueba -and $tarjetas.Count -eq 0) { exit }

$area = [Windows.SystemParameters]::WorkArea
$ancho = [Math]::Min($area.Width - 40, [Math]::Max(1000, $area.Width * 0.66))
$alto  = [Math]::Min($area.Height - 40, [Math]::Max(700, $area.Height * 0.84))

if ($CapturaPng) {
    if ($ConMotivos) { foreach ($t in $tarjetas.Values) { $t.Tarjeta.Child.Children[$t.Tarjeta.Child.Children.Count - 1].Visibility = 'Visible'; break } }
    $raiz = $ventana.Content
    $ventana.Content = $null
    $raiz.Measure((New-Object Windows.Size $ancho, $alto))
    $raiz.Arrange((New-Object Windows.Rect 0, 0, $ancho, $alto))
    $raiz.UpdateLayout()
    $bmp = New-Object Windows.Media.Imaging.RenderTargetBitmap ([int]$ancho), ([int]$alto), 96, 96, ([Windows.Media.PixelFormats]::Pbgra32)
    $bmp.Render($raiz)
    $png = New-Object Windows.Media.Imaging.PngBitmapEncoder
    $png.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($bmp))
    $archivo = [IO.File]::Create($CapturaPng); $png.Save($archivo); $archivo.Close()
    "Captura: $CapturaPng ($([int]$ancho)x$([int]$alto))"
    exit
}

$ventana.Width = $ancho; $ventana.Height = $alto
$X = $area.Left + ($area.Width - $ancho) / 2
$Y = $area.Top + ($area.Height - $alto) / 2
$ventana.Left = $X; $ventana.Top = $Y
$script:cerrar = $false

# No se mueve (ni con Alt+Espacio), no se minimiza y no se cierra con Alt+F4.
$ventana.Add_LocationChanged({ if ($ventana.Left -ne $X -or $ventana.Top -ne $Y) { $ventana.Left = $X; $ventana.Top = $Y } })
$ventana.Add_StateChanged({ if ($ventana.WindowState -ne 'Normal') { $ventana.WindowState = 'Normal' } })
$ventana.Add_Closing({ param($s, $e) if (-not $script:cerrar -and -not $Demo) { $e.Cancel = $true } })
if ($Demo) { $ventana.Add_KeyDown({ param($s, $e) if ($e.Key -eq 'Escape') { $script:cerrar = $true; $ventana.Close() } }) }

# Borde que late entre verde y celeste.
$latido = Pincel '#00E58F'
$el.Marco.BorderBrush = $latido
$anim = New-Object Windows.Media.Animation.ColorAnimation -Property @{
    From = (Color '#00E58F'); To = (Color '#00B3FF')
    Duration = (New-Object Windows.Duration ([TimeSpan]::FromMilliseconds(600)))
    AutoReverse = $true; RepeatBehavior = [Windows.Media.Animation.RepeatBehavior]::Forever }

function En-Partida { [bool](Get-Process -Name $Juegos -ErrorAction SilentlyContinue) }

$reloj = New-Object Windows.Threading.DispatcherTimer
$reloj.Interval = [TimeSpan]::FromSeconds(2)
$reloj.Add_Tick({
    if (-not $Demo) {
        try { [IO.File]::WriteAllText($ArchivoLatido, (Get-Date).ToString('o')) } catch { }
    }
    if (En-Partida) {
        if ($ventana.IsVisible) { $ventana.Hide() }
        return
    }
    $nuevas = if ($Demo) { $false } else { Refrescar }
    if (-not $ventana.IsVisible) {
        $ventana.Show(); $ventana.Activate() | Out-Null
        [System.Media.SystemSounds]::Exclamation.Play()
    } elseif ($nuevas) {
        $ventana.Activate() | Out-Null
        [System.Media.SystemSounds]::Exclamation.Play()
    }
    if ($tarjetas.Count -eq 0 -and -not $Demo) { $script:cerrar = $true; $ventana.Close() }
})

$ventana.Add_Loaded({
    $latido.BeginAnimation([Windows.Media.SolidColorBrush]::ColorProperty, $anim)
    $ventana.Activate() | Out-Null
    [System.Media.SystemSounds]::Exclamation.Play()
    $reloj.Start()
})

# Application.Run (no ShowDialog): la ventana se puede esconder durante la partida sin cortar el ciclo.
$app = New-Object Windows.Application
$app.ShutdownMode = 'OnMainWindowClose'
$app.Run($ventana) | Out-Null
$reloj.Stop()
if (-not $Demo) { Remove-Item $ArchivoLatido -ErrorAction SilentlyContinue }
