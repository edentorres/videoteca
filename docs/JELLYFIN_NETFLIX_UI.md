# UI estilo Netflix + metadata en idioma original (Jellyfin)

Todo esto vive **dentro de la base de datos de Jellyfin** (`${HOST_CONFIG_ROOT}/config/jellyfin`),
no en archivos de este repo. Automatizado en
[`scripts/media-ops/jellyfin_netflix_theme.py`](../scripts/media-ops/jellyfin_netflix_theme.py) --
idempotente, corré:

```sh
docker exec -e JELLYFIN_URL=http://jellyfin:8096 -e JELLYFIN_API_KEY=$JELLYFIN_API_KEY \
  media-ops python3 /app/jellyfin_netflix_theme.py --dry-run   # o sin --dry-run para aplicar
```

(necesita `JELLYFIN_API_KEY` en `.env` -- generala en Jellyfin: Dashboard → API Keys.) Cubre
idioma/país de metadata a nivel servidor y por biblioteca, `EnableInternetProviders`, el repo
de plugins, el CSS del tema (branding + por usuario). Lo único que deja afuera es instalar los
4 plugins la primera vez (sección 3 más abajo) -- automatizarlo a ciegas es el tipo de cosa que
se rompe en silencio si la versión del plugin no matchea el `targetAbi` del server, así que
queda como paso manual único.

El resto de esta página documenta qué hace el script y por qué, para cuando haga falta tocarlo
a mano o depurar algo.

## 1. Metadata en inglés/idioma original

Antes, `PreferredMetadataLanguage` del servidor estaba en `es`/`AR`, y ambas bibliotecas
(Movies, Series) tenían `EnableInternetProviders` en `false`. El resultado: títulos y portadas ya cacheados en español.

Cambios aplicados:
- `PreferredMetadataLanguage=en`, `MetadataCountryCode=US` a nivel servidor y a nivel de cada
  biblioteca (`Dashboard > Bibliotecas > [biblioteca] > Administrar biblioteca`).
- `EnableInternetProviders=true` en ambas bibliotecas (quedó así permanentemente -- si en algún
  momento se vuelve a desactivar, los ítems nuevos no van a traer metadata en inglés).
- Se disparó un refresh completo (`MetadataRefreshMode=FullRefresh`, `ReplaceAllMetadata=true`,
  `ReplaceAllImages=true`) recursivo sobre ambas bibliotecas para reemplazar lo ya cacheado.

Si agregás una biblioteca nueva, revisá que tenga `EnableInternetProviders` activado y el idioma
en `en`, si no va a heredar el default del servidor (que ya quedó en inglés, así que debería
estar bien por default).

## 2. Tema visual (Custom CSS)

Desde 2026-11-16 el tema es propio, estilo Apple TV:
[`scripts/media-ops/jellyfin-apple.css`](../scripts/media-ops/jellyfin-apple.css) (negro profundo,
tipografía SF/Inter, header de vidrio esmerilado, tabs tipo segmented control, tarjetas
redondeadas con hover suave, botones píldora blancos, fichas sobre el backdrop del título). Va
**inline** (no `@import` de un CDN de terceros), y el script además:

- activa `enableBackdrops` por usuario -- el default del cliente es apagado y sin eso las fichas
  quedan sobre negro liso;
- ordena la home del plugin Home Screen Sections (`HOME_SECTIONS_ORDER` en el script: Seguir
  viendo → Agregadas → Porque viste → Mi lista → Géneros → Ver de nuevo → Mis medios) y apaga el
  resto (había tres filas repetidas de "Seguir viendo"/"A continuación" y todas con
  `OrderIndex=999`). El plugin cachea la home 24h: después de cambiar el orden, `docker restart
  jellyfin` para verlo ya.

- apaga los trailers del hero de Media Bar (`EnableTrailers=false`): eran iframes de YouTube que
  traban el hilo principal y las filas de la home arrancaban a los ~8s (medido: filas listas en
  ~11s antes, ~4s después).

Pensado para iPhone/iPad como uso principal: el CSS fija el ancho de las tarjetas por breakpoint
(iPhone ~1.7 apaisadas visibles, iPad vertical ~2.8, iPad horizontal ~3.7 y grillas de 6 posters
por fila) y no usa webfonts (en iOS la tipografía del sistema ya es SF). `backdrop-filter` solo en
header, menú y diálogos: nunca por tarjeta ni sobre el hero animado.

Gotchas del CSS (ya resueltos en el archivo, no "simplificar"):
- el fondo negro va en `<html>`, **no** en `<body>`: el backdrop vive en `.backdropContainer` con
  `z-index:-1` y un fondo en el body lo tapa;
- en desktop las tabs del header van `position:absolute` centradas: el layout original las sube
  con un margin negativo calculado para otro alto, y con `contain: paint` del header quedaba
  todo recortado.

Para volver a NetFin: `JELLYFIN_THEME_CSS_URL=https://cdn.jsdelivr.net/gh/ya0903/NetFin@main/netfin.css`
al correr el script. El tema se aplica en dos lugares (ver la sección de troubleshooting de por qué):

- `Dashboard > Establecer marca > Código CSS personalizado` (`Branding.CustomCss`) -- esto solo
  se ve reflejado en la pantalla de login en esta versión de Jellyfin (10.11.11), es un bug/
  limitación conocida del cliente web React.
- `DisplayPreferences` del usuario `admin` (`CustomPrefs.customCss`, client `emby`) -- esto es lo
  que realmente pinta la app ya logueado. Si creás otro usuario y también querés el tema ahí,
  el script lo hace para todos los usuarios que existan al correrlo -- si creás uno nuevo,
  volvé a correrlo.

## 3. Plugins (repo de terceros IAmParadox27)

Se agregó el repositorio `https://www.iamparadox.dev/jellyfin/plugins/manifest.json`
(`Dashboard > Complementos > Repositorios`) y se instalaron:

- **Media Bar** -- carrusel hero rotativo arriba de la home (posters grandes, logo, sinopsis,
  botón Play), como la home de Netflix.
- **Home Screen Sections** -- filas extra tipo "Porque viste...", "Volver a ver", géneros
  dinámicos. Configuración en `Dashboard > Complementos > Home Screen Sections` (quedó
  "Enabled by Default" activado).
- **File Transformation** y **Plugin Pages** -- dependencias técnicas de los dos anteriores, no
  tienen configuración propia.

Los 4 requieren que la versión del plugin coincida con la versión de Jellyfin server
(`targetAbi`). Si actualizás Jellyfin y estos plugins dejan de cargar, revisá
`Dashboard > Complementos` -- puede que haya que esperar una nueva versión del plugin antes de
actualizar el server, o viceversa.

**Importante:** después de instalar/actualizar cualquiera de estos plugins hace falta reiniciar
Jellyfin (`Dashboard > Reiniciar`, o `docker restart jellyfin`) para que carguen.

## Troubleshooting

- **El tema no se ve en la app, solo en el login:** confirmado en 10.11.11 -- el componente que
  inyecta `Branding.CustomCss` en el cliente React solo está montado en la pantalla de login.
  La solución fue setear el CSS también como preferencia de usuario (`DisplayPreferences`,
  ver sección 2), que sí se inyecta en toda la app.
- **Media Bar / Home Screen Sections no aparecen:** estos plugins parchean el JS del cliente vía
  File Transformation. Si abriste el tab del browser *antes* de instalar/reiniciar, hacé una
  pestaña nueva (no alcanza con recargar el hash de la SPA) para que el bundle parcheado se
  cargue de cero.
