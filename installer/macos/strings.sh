# Translated text for the Mac installer. Sourced by install.sh; bash 3.2 (no associative
# arrays), so it's a case statement. LANGCODE is "en" or "es".
t() {
  case "$LANGCODE:$1" in
    es:title) echo "Instalar videoteca" ;;
    *:title) echo "Install videoteca" ;;

    es:intro) echo "videoteca convierte esta Mac en tu propio servicio de streaming para películas, series, ebooks y audiolibros.

Para eso instala Docker Desktop (si no lo tenés) y descarga las apps (unos 2 GB). Necesitás internet durante la instalación; después, funciona en casa sin internet.

Docker Desktop es de Docker, Inc. Es gratis para uso personal, educación, código abierto sin fines comerciales y empresas con menos de 250 empleados y menos de US\$10 millones de facturación al año. Al continuar, aceptás sus términos." ;;
    *:intro) echo "videoteca turns this Mac into your own streaming service for movies, shows, ebooks and audiobooks.

To do that it installs Docker Desktop (if you don't have it) and downloads the apps (about 2 GB). You need internet during the installation; after that it works at home without one.

Docker Desktop is made by Docker, Inc. It's free for personal use, education, non-commercial open source, and businesses with fewer than 250 employees and less than US\$10 million a year in revenue. By continuing, you accept its terms." ;;
    es:btnTerms) echo "Ver términos de Docker" ;;
    *:btnTerms) echo "Docker's terms" ;;
    es:btnContinue) echo "Aceptar y seguir" ;;
    *:btnContinue) echo "Accept and continue" ;;
    es:btnCancel) echo "Cancelar" ;;
    *:btnCancel) echo "Cancel" ;;
    es:btnChange) echo "Cambiar…" ;;
    *:btnChange) echo "Change…" ;;
    es:btnOk) echo "Listo" ;;
    *:btnOk) echo "OK" ;;
    es:btnYes) echo "Sí" ;;
    *:btnYes) echo "Yes" ;;
    es:btnNo) echo "No" ;;
    *:btnNo) echo "No" ;;
    es:btnOpen) echo "Abrir videoteca" ;;
    *:btnOpen) echo "Open videoteca" ;;

    es:dataAsk) echo "Tu biblioteca (películas, series y audiolibros) va a estar en esta carpeta:" ;;
    *:dataAsk) echo "Your library (movies, shows and audiobooks) will be in this folder:" ;;
    es:dataChoose) echo "Elegí dónde crear la carpeta Videoteca (un disco externo sirve si está siempre conectado):" ;;
    *:dataChoose) echo "Choose where to create the Videoteca folder (an external disk works if it's always connected):" ;;
    es:askAutostart) echo "¿Arrancar videoteca cuando entrás a esta Mac?" ;;
    *:askAutostart) echo "Start videoteca when you log in to this Mac?" ;;
    es:askLan) echo "¿Querés que la tele y el celular puedan usar videoteca? (Solo dentro de tu red de casa.)" ;;
    *:askLan) echo "Should your TV and phone be able to use videoteca? (Only inside your home network.)" ;;
    es:askAwake) echo "¿Evitar que esta Mac se duerma mientras está enchufada? Así la tele siempre la encuentra. (Te va a pedir tu contraseña.)" ;;
    *:askAwake) echo "Keep this Mac from sleeping while it's plugged in? That way the TV can always reach it. (It will ask for your password.)" ;;

    es:checking) echo "Revisando esta Mac…" ;;
    *:checking) echo "Checking this Mac…" ;;
    es:errMacos) echo "Esta versión de macOS es muy vieja para Docker Desktop, que funciona con la versión actual de macOS y las dos anteriores. Actualizá macOS (Ajustes del Sistema > General > Actualización de software) y volvé a abrir el instalador." ;;
    *:errMacos) echo "This version of macOS is too old for Docker Desktop, which supports the current macOS and the two before it. Update macOS (System Settings > General > Software Update) and open the installer again." ;;
    es:warnRam) echo "Esta Mac tiene poca memoria. videoteca anda mejor con 8 GB o más. ¿Seguir igual?" ;;
    *:warnRam) echo "This Mac has little memory. videoteca works best with 8 GB or more. Continue anyway?" ;;
    es:errDisk) echo "No hay suficiente espacio libre (videoteca necesita unos 15 GB para Docker y las apps). Liberá espacio y volvé a abrir el instalador." ;;
    *:errDisk) echo "There isn't enough free space (videoteca needs about 15 GB for Docker and the apps). Free some space and open the installer again." ;;
    es:downloadingDocker) echo "Descargando Docker Desktop (unos 600 MB)…" ;;
    *:downloadingDocker) echo "Downloading Docker Desktop (about 600 MB)…" ;;
    es:errDockerSig) echo "La descarga de Docker Desktop no está firmada por Docker. Por seguridad no se va a instalar. Probá de nuevo más tarde." ;;
    *:errDockerSig) echo "The Docker Desktop download isn't signed by Docker. For your safety it won't be installed. Try again later." ;;
    es:adminAsk) echo "Ahora la Mac te va a pedir tu contraseña para instalar Docker." ;;
    *:adminAsk) echo "Your Mac will now ask for your password to install Docker." ;;
    es:startingDocker) echo "Arrancando Docker… La primera vez puede mostrar una ventana de bienvenida: podés saltear el inicio de sesión." ;;
    *:startingDocker) echo "Starting Docker… The first time it may show a welcome window: you can skip signing in." ;;
    es:errDocker) echo "Docker no arrancó. Abrí Docker desde Aplicaciones, esperá a que diga que está funcionando y volvé a abrir el instalador." ;;
    *:errDocker) echo "Docker didn't start. Open Docker from Applications, wait until it says it's running, and open the installer again." ;;
    es:preparing) echo "Preparando tus carpetas…" ;;
    *:preparing) echo "Preparing your folders…" ;;
    es:downloadingApps) echo "Descargando las apps (unos 2 GB, puede tardar entre 10 y 30 minutos)…" ;;
    *:downloadingApps) echo "Downloading the apps (about 2 GB, this can take 10 to 30 minutes)…" ;;
    es:starting) echo "Arrancando videoteca…" ;;
    *:starting) echo "Starting videoteca…" ;;
    es:errCompose) echo "videoteca no pudo arrancar. El detalle está en:" ;;
    *:errCompose) echo "videoteca couldn't start. Details are in:" ;;
    es:openWizard) echo "¡Casi listo! Terminá en la página que se abrió en el navegador: elegí tu nombre y contraseña." ;;
    *:openWizard) echo "Almost done! Finish in the browser page that just opened: choose your name and password." ;;
    es:done) echo "Listo. videoteca está funcionando. En el escritorio quedó un acceso directo." ;;
    *:done) echo "All done. videoteca is running. There's a shortcut on your desktop." ;;
    es:shortcutMovies) echo "videoteca - Películas" ;;
    *:shortcutMovies) echo "videoteca - Movies" ;;
    es:shortcutShows) echo "videoteca - Series" ;;
    *:shortcutShows) echo "videoteca - Shows" ;;
    es:shortcutAudiobooks) echo "videoteca - Audiolibros" ;;
    *:shortcutAudiobooks) echo "videoteca - Audiobooks" ;;
    *) echo "$1" ;;
  esac
}
