<p align="center">
  <img src="docs/images/musicbox-banner.svg" width="860" alt="MusicBox — tu música, en todos lados">
</p>

<p align="center">
  <a href="https://github.com/ARichardM/MusicBox/releases/latest"><img alt="Última versión" src="https://img.shields.io/github/v/release/ARichardM/MusicBox?style=for-the-badge&color=0A84FF"></a>
  <a href="https://github.com/ARichardM/MusicBox/actions/workflows/android-ci.yml"><img alt="Android CI" src="https://img.shields.io/github/actions/workflow/status/ARichardM/MusicBox/android-ci.yml?style=for-the-badge&label=Android"></a>
  <img alt="Android 7+" src="https://img.shields.io/badge/Android-7%2B-3DDC84?style=for-the-badge&logo=android&logoColor=white">
  <img alt="Windows" src="https://img.shields.io/badge/Windows-10%2F11-0078D4?style=for-the-badge&logo=windows11&logoColor=white">
  <a href="https://openmusicbox.duckdns.org/"><img alt="Web PWA" src="https://img.shields.io/badge/Web_PWA-Online-FF6B1A?style=for-the-badge&logo=googlechrome&logoColor=white"></a>
</p>

<p align="center">
  <strong>Busca, reproduce, organiza y descarga tu música desde Android, Windows o la Web.</strong><br>
  Biblioteca sincronizada, playlists, favoritos, crossfade inteligente y una experiencia diseñada para tema claro y oscuro con color de acento personalizable.
</p>

<p align="center">
  <a href="https://openmusicbox.duckdns.org/"><strong>Abrir MusicBox Web</strong></a>
  · <a href="https://github.com/ARichardM/MusicBox/releases/latest/download/MusicBox-Android.apk"><strong>Descargar APK</strong></a>
  · <a href="https://github.com/ARichardM/MusicBox/releases/latest/download/MusicBox-Windows-Setup.exe"><strong>Descargar para Windows</strong></a>
  · <a href="https://github.com/ARichardM/MusicBox/releases">Ver versiones</a>
  · <a href="docs/GUIA_USO.md">Guía de uso</a>
</p>

> [!NOTE]
> El APK se distribuye mediante **GitHub Releases** porque supera el límite de tamaño de los archivos normales del repositorio. Android puede pedir permiso para instalar aplicaciones desde el navegador o gestor de archivos.

## Así se ve MusicBox

Interfaz real en Android y Windows, con una biblioteca de demostración: canciones,
playlists y portadas de muestra, sin cuentas ni datos personales.

### En tu celular

<p align="center">
  <img src="docs/images/screenshots/android-library.svg" width="310" alt="Biblioteca de MusicBox en Android, con nueve canciones de muestra y marco de celular redondeado">
  &nbsp;&nbsp;
  <img src="docs/images/screenshots/android-player.svg" width="310" alt="Reproductor de MusicBox en Android, con Midnight City, su portada de muestra y la cola de nueve canciones">
</p>

<p align="center"><sub>Tu biblioteca y el reproductor, siempre a mano.</sub></p>

### En tu escritorio

<p align="center">
  <img src="docs/images/screenshots/desktop-home.svg" width="960" alt="Inicio de MusicBox para Windows, con recomendaciones, canciones recientes y controles de reproducción en un marco de escritorio redondeado">
</p>

<p align="center"><sub>Descubre canciones en Inicio y continúa escuchando desde el reproductor.</sub></p>

<p align="center">
  <img src="docs/images/screenshots/desktop-playlists.svg" width="960" alt="Playlists de MusicBox para Windows: Favoritos, Indie esencial, Modo concentración y Noche electrónica, todas con canciones y portadas de muestra">
</p>

<p align="center"><sub>Organiza tu música en playlists con portadas y canciones.</sub></p>

Las portadas geométricas se crearon para estas capturas; no son carátulas oficiales.
[Cómo se generaron las capturas y se protegió la privacidad](docs/CAPTURAS.md).

## Qué ofrece MusicBox

| Experiencia | Funciones |
| --- | --- |
| **Reproductor** | Audio (MP3), video (MP4, incluso para canciones descargadas en local) y letras sincronizadas que recuerdan si decidiste ocultarlas o mostrarlas al cambiar de pista. Incluye **crossfade real** configurable (Off, Auto, 1–12 s) con barra de progreso en relieve de ondas (altos y bajos) que anticipa la mezcla en los silencios finales, portadas animadas, zoom de carátula y selector animado «Reproduciendo desde…» para cambiar de playlist al vuelo. |
| **Biblioteca** | Canciones locales, carpetas y playlists con portadas cuadradas sin bordes negros, búsqueda reactiva y estado de reproducción. |
| **Playlists** | Mantén pulsada una playlist y arrástrala para ordenar la biblioteca. Usa «Fijar en Inicio» en su menú para mostrarla encima de las recomendaciones, o accede desde las **playlists rápidas** de la barra lateral en Windows y Web. Incluye descripción, exportación CSV, importación desde Spotify/YouTube/Deezer/Apple Music/SoundCloud y descarga automática. |
| **Favoritos** | Aparece en la biblioteca cuando guardas una canción. Se sincroniza entre dispositivos y usa el ID de YouTube para evitar duplicados. |
| **Clics** | Contador de reproducciones por canción, carpeta y playlist, y estadísticas de tu cuenta sincronizadas en las tres plataformas. |
| **Inicio y descubrimiento** | Busca canciones, videos, álbumes, artistas y playlists con filtros y carga progresiva. Las recomendaciones «Para ti» se adaptan a lo que escuchas, con filas **«Hecho para ti»** (tu mix semanal con descubrimientos nuevos cada lunes y tus más escuchadas), **«Mixes rápidos»** por artista y **«Vuelve a escuchar»**, y el menú `•••` de cada canción ofrece **«Canciones similares»** y **«Ver alternativas»** con vista previa en línea sin alterar la cola actual. |
| **Artistas** | Ficha compacta de cada artista con foto, acciones rápidas y sus canciones más escuchadas visibles al abrirla, además de todas sus canciones, álbumes y sencillos. |
| **Descargas** | Descarga MP3 o MP4 en Windows y Android, con calidad a elegir, progreso e historial. En la web puedes importar y escuchar archivos locales guardados en IndexedDB. |
| **Cuenta y MusicBox Connect** | Inicia sesión con Google para sincronizar tu biblioteca y preferencias en tiempo real, controlar la reproducción y la **cola completa** en otro dispositivo con reloj calibrado y transferir la escucha entre Android, Windows y Web. En Windows y en la web también puedes entrar con un **código QR** siempre visible con contador y refresco automático, aprobado desde Android sin escribir contraseñas. |
| **Idiomas** | Español e inglés, según el idioma del sistema o el que elijas en Configuración. |
| **Actualizaciones** | Aviso de versión nueva con sus novedades; en Windows se instala sola y verificada. |
| **Diseño** | Tema claro/oscuro, color primario personalizable (azul o naranjo), diálogos con desenfoque de fondo (*backdrop blur*), skeleton shimmer y diseño responsive. |

## Aplicaciones

### Web (PWA)

- Disponible directamente en [openmusicbox.duckdns.org](https://openmusicbox.duckdns.org/) sin necesidad de instalación, o instalable como **PWA** en escritorio y móvil.
- Incluye reproductor lateral redimensionable (con ancho guardado en tu cuenta), paneles acoplados de cola y letras sincronizadas, video, historial, conteo de reproducciones y estadísticas. Reordena la cola con ratón, gestos táctiles o teclado y arrastra las barras para controlar el volumen y el progreso.
- Sincronización en tiempo real de biblioteca, favoritos y preferencias con Google y Firebase.

### Android

- Android 7.0 o posterior (`minSdk 24`).
- Arquitecturas ARM y ARM64.
- APK autocontenido con yt-dlp y FFmpeg.
- Reproducción en segundo plano con MediaSession.
- Descargas guardadas localmente en el dispositivo.

Descarga la versión preparada desde [Releases](https://github.com/ARichardM/MusicBox/releases/latest). Para actualizar sin perder datos, instala una versión firmada con la misma clave que la anterior.

### Windows

La interfaz actual de escritorio está construida con **Python + PySide6/QML**. También se conservan herramientas históricas de importación, OCR y revisión de listas desarrolladas con Tkinter.

Para Windows 10/11 de 64 bits descarga `MusicBox-Windows-Setup.exe` desde [Releases](https://github.com/ARichardM/MusicBox/releases/latest). El instalador incluye MusicBox y FFmpeg; no exige tener Python instalado. Junto al instalador se publica su suma SHA-256 para comprobar su integridad.

**Versión portable:** si prefieres no instalar, descarga `MusicBox-Windows-Portable.zip`, extráelo en cualquier carpeta y ejecuta `MusicBox.exe`. Tus datos se guardan en `%LOCALAPPDATA%\MusicBox`, así que puedes borrar o mover la carpeta sin perderlos.

> **Aviso de SmartScreen:** como el instalador no tiene firma de código, Windows puede mostrar «Windows protegió su PC». Es normal: pulsa **Más información** y luego **Ejecutar de todas formas**. Puedes verificar el archivo con su suma SHA-256.

```powershell
git clone https://github.com/ARichardM/MusicBox.git
cd MusicBox
python -m venv .venv
.\.venv\Scripts\pip.exe install -r apps\desktop\requirements.txt
.\.venv\Scripts\python.exe apps\desktop\musicbox_desktop.py
```

Para usar inicio de sesión en una compilación propia debes proporcionar
`desktop_oauth_client.json` y `desktop_firebase_config.json`. El segundo contiene
`project_id` y una `api_key` dedicada a escritorio; no uses la clave Android de
`google-services.json`. Estos archivos locales no se incluyen en Git.

## Compilar Android

Necesitas JDK 17 y un archivo válido `apps/android/app/google-services.json` de tu proyecto Firebase.

```powershell
cd apps/android
.\gradlew.bat testPreviewUnitTest assembleDebug
```

El APK queda en `apps/android/app/build/outputs/apk/debug/app-debug.apk`. La variante `preview` se instala como **MusicBox pruebas** y mantiene sus datos separados:

```powershell
.\gradlew.bat assemblePreview
```

Consulta la [documentación específica de Android](apps/android/README.md) para las pruebas de gestos y la arquitectura del reproductor.

## Publicar una versión

Los workflows de publicación compilan y adjuntan automáticamente `MusicBox-Android.apk`, `MusicBox-Windows-Setup.exe` y `MusicBox-Windows-Portable.zip` al publicar una etiqueta `v*`.

Configura estos secretos en **Settings → Secrets and variables → Actions**:

| Secreto | Contenido |
| --- | --- |
| `GOOGLE_SERVICES_JSON_BASE64` | `google-services.json` codificado en Base64. |
| `ANDROID_KEYSTORE_BASE64` | Keystore de publicación codificado en Base64. |
| `KEYSTORE_PASSWORD` | Contraseña del keystore. |
| `KEY_ALIAS` | Alias de la clave. |
| `KEY_PASSWORD` | Contraseña de la clave. |
| `DESKTOP_OAUTH_CLIENT_JSON_BASE64` | Cliente OAuth de escritorio codificado en Base64. |
| `DESKTOP_FIREBASE_CONFIG_BASE64` | JSON de Firebase para escritorio (`project_id` y `api_key`) codificado en Base64. |

Actualiza `version.py`, `descargador_gui.py`, `build.gradle.kts`, `MusicBox.iss` y `version_info.txt`, incrementa `versionCode` en Android y agrega la sección de [CHANGELOG.md](CHANGELOG.md). Sube el commit y su etiqueta de versión a GitHub. Las notas de la publicación se generan desde el changelog.

El último número se incrementa en una unidad desde la versión publicada. Cambiar el número menor o mayor requiere
una indicación explícita. `python scripts/check_version.py` comprueba esta regla
y que Android, Windows y el changelog coincidan. Los workflows preparan la Release
como borrador y solo se publica automáticamente cuando Android y Windows terminan
correctamente y están presentes todos los paquetes y sus sumas.

## Arquitectura

```text
apps/android/            Aplicación Android nativa (Java)
apps/desktop/            Aplicación Windows, interfaz QML y recursos
apps/web/                Aplicación Web / PWA (FastAPI + Frontend modular)
tests/desktop/           Pruebas automatizadas de escritorio
tests/web/               Pruebas automatizadas de la aplicación web
scripts/windows/         Herramientas de instalación y mantenimiento
legacy/                  Prototipos históricos conservados como referencia
docs/                    Guías y documentación técnica
```

Firebase sincroniza metadatos ligeros —playlists, favoritos, preferencias y dispositivos—. Los archivos multimedia permanecen en el equipo donde fueron descargados.

## Privacidad y uso responsable

- Cookies, tokens, credenciales, historiales y archivos multimedia están excluidos de Git.
- Las descargas permanecen localmente; no se suben a Firebase.
- MusicBox no es una aplicación oficial de YouTube ni de YouTube Music.
- Utiliza la aplicación únicamente con contenido que tengas derecho a descargar.

## Estado y contribuciones

MusicBox está en desarrollo activo. Revisa [CHANGELOG.md](CHANGELOG.md), propón mejoras mediante [Issues](https://github.com/ARichardM/MusicBox/issues) y consulta [CONTRIBUTING.md](CONTRIBUTING.md) antes de abrir un Pull Request. Los problemas sensibles se reportan siguiendo [SECURITY.md](SECURITY.md).

> El repositorio aún no declara una licencia. El código conserva los derechos de su autor hasta que se elija una licencia explícita.
