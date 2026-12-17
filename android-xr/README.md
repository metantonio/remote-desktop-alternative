# Desk XR — Cliente Android XR para XREAL Aura

Aplicación nativa en **Kotlin + Jetpack Compose for XR** que se conecta a tu PC Windows ejecutando `desk` y abre **cada monitor de Windows (físico o virtual) en un `SpatialPanel` independiente** movible y redimensionable dentro de tus lentes **XREAL Aura**.

---

## Arquitectura

- **Host Windows (`desk`)**:
  - Detecta todos los monitores activos (físicos + monitores virtuales IddCx).
  - Cuando un cliente envía `multi_monitor: true` en el frame `HELO`, el servidor envía el listado `MONITORS (0x0E)` y transmite frames JPEG simultáneos por monitor mediante `FRAME_MON (0x0F)`.
  - Los eventos `MOVE_MON (0x10)` se traducen automáticamente a coordenadas globales del escritorio virtual de Windows (`SendInput` con `MOUSEEVENTF_VIRTUALDESK`), permitiendo controlar ambos monitores con precisión.
- **Cliente Android XR (`android-xr/`)**:
  - Arranca directamente en **Full Space Mode** (`XR_ACTIVITY_START_MODE_FULL_SPACE_MANAGED`).
  - Descubre tu PC automáticamente en el Wi-Fi local mediante beacons UDP (`DESK_BEACON_V1` en puerto `8766`).
  - Crea un **`SpatialPanel` independiente** (`.movable().resizable()`) por cada monitor dentro de un `Subspace`, más una barra flotante **`Orbiter`** inferior para mostrar/ocultar monitores, enviar texto o desconectar.

---

## Cómo tener 2 escritorios en vivo en Windows (sin segundo monitor físico)

Windows no renderiza en paralelo un *Virtual Desktop* inactivo de `Win + Tab`. Para ver **dos pantallas simultáneamente en vivo** en XREAL Aura si solo tienes un monitor físico:

1. Instala un **Virtual Display Driver (IddCx)** gratuito de código abierto en Windows (por ejemplo, **Virtual Display Driver / IddSampleDriver** de MikeTheTech o Parsec VDD).
2. En **Configuración de Windows → Sistema → Pantalla**, verifica que aparezcan **Pantalla 1** y **Pantalla 2** en modo **Extender estas pantallas**.
3. Ejecuta `start.bat` en tu PC. En la tarjeta **Stream Settings** verás: `2 displays ready for Multi-Monitor / XR`.
4. Pulsa **Start Sharing This Screen**.

---

## Compilar e instalar en XREAL Aura

### Compilar desde línea de comandos (Gradle)
```powershell
cd android-xr
.\gradlew.bat :app:assembleDebug
```
El APK se genera en `android-xr\app\build\outputs\apk\debug\app-debug.apk`.

### Instalar en XREAL Aura con Android CLI
1. Activa **Depuración USB** en el compute puck de XREAL Aura y conéctalo a tu PC por USB.
2. Instala el APK con:
   ```powershell
   android install --apks c:\Repositorios\desk-reverse\android-xr\app\build\outputs\apk\debug\app-debug.apk
   ```
   *(Alternativa con ADB: `adb install -r c:\Repositorios\desk-reverse\android-xr\app\build\outputs\apk\debug\app-debug.apk`.)*
3. Asegúrate de que tanto el PC Windows como el puck de XREAL Aura estén en la **misma red Wi-Fi** (5 GHz / Wi-Fi 6 recomendada).
4. Abre **Desk XR** en tus XREAL Aura, selecciona tu PC en **Nearby Windows PCs** (o escribe su `IP:8765` y contraseña) y pulsa **Connect & Open Spatial Monitors**.

### Abrir en Android Studio / Emulador Android XR
1. Abre la carpeta `android-xr/` en **Android Studio** (Meerkat / Narwhal o superior con Android XR SDK).
2. Para probar sin lentes, crea un AVD con perfil **Android XR (Optical See-Through / OST)** en Device Manager y ejecuta `Run 'app'`.
