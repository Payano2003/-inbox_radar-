# Inbox Radar

Programa de Windows para comprobar listas de correos electrónicos:

- **Gravatar**: si el correo tiene un perfil o avatar en Gravatar.
- **Have I Been Pwned**: si el correo aparece en filtraciones de datos conocidas (necesita una API key de pago).

Incluye historial en SQLite (no repite lo ya comprobado), exportación a CSV, instalación con accesos directos y actualizaciones automáticas firmadas.

---

## Instalación (usuario final)

1. Descarga `inbox_radar.exe` de la última [Release](https://github.com/Payano2003/-inbox_radar-/releases/latest).
2. Ábrelo. La primera vez pregunta si quieres instalarlo:
   - **Sí**: se copia a `%LOCALAPPDATA%\Programs\Inbox Radar`, crea accesos directos en el escritorio y en el menú Inicio (carpeta *Inbox Radar*, con el programa y su desinstalador) y aparece en *Configuración → Aplicaciones instaladas*. No necesita permisos de administrador. Después puedes borrar el archivo descargado.
   - **No**: se usa sin instalar desde la carpeta donde esté (no vuelve a preguntar; borra `portable.txt` para que pregunte otra vez).

Sirve igual para instalarlo en otros equipos: el mismo `.exe` es el instalador. No hace falta Python.

> Windows puede mostrar "Editor desconocido" o el aviso de SmartScreen la primera vez: el programa está firmado con un certificado propio, no con uno de una autoridad reconocida. Pulsa *Más información → Ejecutar de todas formas*.

**Desinstalar:** menú Inicio → carpeta *Inbox Radar* → *Desinstalar Inbox Radar*, *Acerca de → Desinstalar…* dentro del programa, o *Aplicaciones instaladas* de Windows. Pregunta si quieres conservar tus datos.

---

## Uso

| Sección | Qué hace |
| --- | --- |
| **Analizar** | Pega o importa (`.txt` / `.csv`) una lista de correos, elige las plataformas y pulsa *Iniciar análisis*. Se puede detener; lo comprobado queda guardado. |
| **Resultados** | Todo el historial, con buscador y filtros por estado y plataforma. Exporta lo mostrado o solo los VIP a CSV. |
| **Ajustes** | API key de Have I Been Pwned y consultas por minuto de tu plan, proxies y tema claro/oscuro. |
| **Acerca de** | Versión, buscar actualizaciones, carpeta de datos y desinstalar. |

Estados: **Encontrado** (Confirmado), **No encontrado** (Disponible) y **Pendiente** (error o límite; se reintenta en el siguiente análisis). Los resultados de Gravatar son definitivos; los de Have I Been Pwned se vuelven a consultar pasados 30 días, porque se publican filtraciones nuevas.

### Have I Been Pwned

1. Contrata una API key en <https://haveibeenpwned.com/API/Key>.
2. Pégala en *Ajustes → Have I Been Pwned* y pon las consultas por minuto de tu plan (10 en el básico).

La clave se guarda en `config/hibp_api_key.txt` junto al programa (o se lee de la variable de entorno `HIBP_API_KEY`) y **nunca se envía por los proxies**. Al publicar estos datos, HIBP pide atribución ("datos de Have I Been Pwned").

### Dónde están los datos

Junto al programa (instalado: `%LOCALAPPDATA%\Programs\Inbox Radar`):

| Archivo | Contenido |
| --- | --- |
| `historial.db` | Historial de análisis (SQLite) |
| `input/correos.txt` | Última lista de correos analizada |
| `output/*.csv` | Exportaciones |
| `config/preferencias.json` | Ajustes |
| `config/hibp_api_key.txt` | API key de HIBP |
| `config/proxies.txt` | Proxies |
| `inbox_radar.log` | Registro de actividad |

### Modo consola

`inbox_radar.exe --consola` (o `python main.py --consola`) analiza `input/correos.txt` sin ventana y exporta `output/reporte_general.csv` y `output/filtrados_vip.csv`. En el `.exe` la salida va solo a `inbox_radar.log`.

---

## Desarrollo

```powershell
git clone https://github.com/Payano2003/-inbox_radar-.git
cd -inbox_radar-
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt -r requirements_installer.txt
python main.py            # ventana
python main.py --consola  # sin ventana
```

### Estructura

```text
main.py                  Punto de entrada: instalación, ventana, --consola, --desinstalar
ui/app.py                Ventana (CustomTkinter)
core/analizador.py       Lógica del análisis, común a ventana y consola
core/instalador.py       Instalación, accesos directos, registro y desinstalación
core/updater.py          Actualizaciones desde GitHub Releases (SHA-256 + firma)
core/firma.py            Verificación de la firma Authenticode
core/http_engine.py      HTTP asíncrono: concurrencia, ritmo por dominio, reintentos, proxies
core/database.py         Historial SQLite
core/cleaner.py          Limpieza de correos y validación de dominios (MX)
core/preferencias.py     Ajustes del usuario, API key y proxies
platforms/               Una clase por plataforma (BasePlatform)
config/settings.py       Rutas y valores por defecto
config/update_settings.py Repositorio de actualizaciones y huellas del certificado
assets/                  Icono (generado con tools/generar_icono.py)
publicar_version.ps1     Compila, firma y publica una versión
```

### Añadir una plataforma

1. Crea `platforms/mi_check.py` con una clase que herede de `BasePlatform` e implemente `check()`. Opcional: `revalidar_dias` para que los resultados caduquen y `motivo_no_disponible()` si necesita configuración (p. ej. una API key).
2. Añádela en `crear_plataformas()` de `core/analizador.py`.
3. **Compruébala antes** con un correo que sepas que está registrado y con uno inventado: si no da resultados distintos, no la añadas.

Los módulos de Amazon, Temu, Shein, Alibaba, TikTok y Facebook de `platforms/` están desactivados porque daban resultados falsos: consultan páginas de login generadas con JavaScript que no indican si la cuenta existe.

### Publicar una versión

Las versiones se compilan, firman y publican **desde tu PC**, para que la clave de firma nunca pase por GitHub. GitHub Actions solo comprueba que el código compila.

```powershell
gh auth login                                        # una sola vez
.\publicar_version.ps1 -Version 1.2.0 -SinPublicar   # opcional: probar compilación y firma
.\publicar_version.ps1 -Version 1.2.0                # publicar
```

El script escribe la versión en `version.json`, compila, firma con el certificado de `Cert:\CurrentUser\My`, verifica la firma igual que el actualizador, calcula el SHA-256, hace commit y tag, los sube y crea la Release con `inbox_radar.exe` e `inbox_radar.exe.sha256`. Si `gh` no funciona, `-SinGh` hace todo menos la Release y explica cómo crearla en la web.

### Actualizaciones automáticas

Al abrir el programa instalado (no al ejecutar `python main.py`) se consulta la última Release. Si su versión es mayor, pregunta y, si aceptas, descarga el `.exe`, comprueba su SHA-256 y su firma Authenticode (el firmante debe ser uno de los certificados de `SIGNING_CERT_THUMBPRINTS`) y lo sustituye. Si algo no cuadra, no actualiza.

### Certificado de firma

- Autofirmado (`CN=Inbox Radar`, válido hasta diciembre de 2031). Protege las actualizaciones, pero no quita el aviso de SmartScreen (para eso hace falta Azure Trusted Signing o un certificado OV comercial).
- **Guarda una copia de seguridad.** Si se pierde la clave, los programas instalados no aceptarán ninguna versión nueva:

  ```powershell
  $pwd = Read-Host "Contraseña para la copia" -AsSecureString
  Export-PfxCertificate -Cert Cert:\CurrentUser\My\FB86DCDAD8238F3A0D0C717B9D22B5174065BAFE -FilePath "E:\inbox_radar_firma.pfx" -Password $pwd
  ```
- **Cambiar de certificado:** publica primero una versión firmada con el viejo que ya incluya la huella del nuevo en `SIGNING_CERT_THUMBPRINTS`.

---

## Uso responsable

Usa esta herramienta solo con correos propios o con el consentimiento de sus titulares, y respetando los términos de cada servicio. Las direcciones de correo son datos personales (RGPD y leyes equivalentes).

## Licencia

MIT.
