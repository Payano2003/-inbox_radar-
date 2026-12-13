# Inbox Radar

Inbox Radar es una herramienta de OSINT para verificar si direcciones de correo electronico estan registradas en plataformas. Actualmente solo funciona la comprobacion de Gravatar (ver Limitaciones).

Incluye:
- Verificacion de correos contra multiples plataformas
- Motor HTTP asincrono con rotacion de proxies y evasion de deteccion
- Base de datos SQLite para evitar re-analisis
- Exportacion a CSV (reporte general y filtrados VIP)
- Autoactualizacion automatica desde GitHub Releases
- Instalador portable (.exe) - no requiere instalar Python

---

## Estructura del proyecto

```
inbox_radar/
├── dist/
│   └── inbox_radar.exe          # Instalador portable
├── main.py                      # Orquestador principal
├── build_installer.py           # Compila el .exe con PyInstaller
├── version.json                 # Control de version
├── requirements.txt             # Dependencias del proyecto
├── requirements_installer.txt   # Dependencias para compilar
├── .gitignore                   # Archivos ignorados por Git
├── README.md                    # Este archivo
├── config/
│   ├── __init__.py
│   ├── settings.py              # Configuracion de concurrencia, tiempos, rutas
│   ├── proxies.txt              # Lista de proxies (ip:puerto:user:pass)
│   └── update_settings.py       # Configuracion de autoactualizacion (GitHub)
├── core/
│   ├── __init__.py
│   ├── database.py              # Gestor SQLite (historial.db)
│   ├── cleaner.py               # Limpieza, duplicados, DNS/MX con dnspython
│   ├── http_engine.py           # curl_cffi AsyncSession, proxies, backoff 429/403
│   └── updater.py               # Motor de autoactualizacion
├── platforms/
│   ├── __init__.py
│   ├── base_platform.py         # Clase base abstracta
│   └── gravatar_check.py        # Verificador de prueba (Gravatar MD5)
├── input/
│   └── correos.txt              # Lista de correos a analizar
└── output/
    ├── reporte_general.csv      # Todos los resultados
    └── filtrados_vip.csv        # Solo Confirmado de plataformas VIP
```


## Instalacion rapida (usuario final)

No necesitas instalar Python. Solo descarga y ejecuta:

1. Ve a los Releases del repositorio en GitHub.
2. Descarga inbox_radar.exe.
3. Copialo a una carpeta en tu Windows (ej: C:\InboxRadar\).
4. Haz doble clic en inbox_radar.exe.

En el primer arranque el programa crea, junto al .exe, `config/proxies.txt`, `input/correos.txt` y `output/`, y se detiene para que escribas los correos en `input/correos.txt`. La base de datos (`historial.db`), el log y los CSV tambien se guardan en esa carpeta, asi que el .exe debe estar en una carpeta donde tengas permiso de escritura (no en `C:\Program Files`).

---

## Instalacion para desarrolladores

Si quieres modificar el codigo:

```powershell
# Clonar el repositorio
git clone https://github.com/TU_USUARIO/TU_REPOSITORIO.git
cd TU_REPOSITORIO

# Crear entorno virtual (opcional pero recomendado)
python -m venv venv
venv\Scripts\activate

# Instalar dependencias
pip install -r requirements.txt

# Ejecutar
python main.py
```

---

## Configuracion

### 1. Correos a analizar
Edita input/correos.txt y escribe un correo por linea:
```
usuario1@example.com
usuario2@gmail.com
prueba@outlook.com
```

### 2. Proxies (opcional)
Edita config/proxies.txt. Formato:
```
# Formato: ip:puerto:usuario:contraseña  o  ip:puerto
123.45.67.89:8080:usuario:contraseña
98.76.54.32:3128
```

### 3. Configuracion general (config/settings.py)
- SEMAPHORE_LIMIT — correos procesados en paralelo
- MAX_CONCURRENT_REQUESTS — peticiones HTTP simultaneas como maximo (todas las plataformas)
- MIN_DELAY / MAX_DELAY — pausa minima aleatoria entre dos peticiones al mismo dominio (segundos)
- VIP_PLATFORMS — nombres de las plataformas que van a filtrados_vip.csv (unica fuente; las clases no lo deciden)
- VALIDATE_MX — descarta correos cuyo dominio no existe o no acepta correo (si el DNS no responde, se conservan)

### 4. Autoactualizacion (config/update_settings.py)
```python
GITHUB_USER = "Payano2003"
GITHUB_REPO = "-inbox_radar-"
AUTO_UPDATE = True
```
El repositorio debe ser publico: el .exe consulta la API publica de GitHub sin credenciales.


## Como agregar nuevas plataformas

1. Crea un archivo en platforms/, por ejemplo platforms/amazon_check.py:

```python
from platforms.base_platform import BasePlatform
from core.http_engine import HttpEngine

class AmazonCheck(BasePlatform):
    def __init__(self):
        super().__init__(nombre="Amazon")  # VIP si "Amazon" esta en VIP_PLATFORMS

    async def check(self, email: str, http_engine: HttpEngine) -> dict:
        # Tu logica de verificacion aqui
        return self.resultado(email, "Confirmado", "Detalles...")
```

2. Registralo en main.py:
```python
from platforms.amazon_check import AmazonCheck

PLATAFORMAS = [
    GravatarCheck(),
    AmazonCheck(),
]
```

3. Ejecuta: python main.py

---

## Actualizacion automatica

Cada vez que inicias inbox_radar.exe (no al ejecutar `python main.py`):

1. Lee la version local desde version.json (empaquetado dentro del .exe).
2. Consulta la ultima Release del repositorio en GitHub.
3. Si su version es mayor que la local, descarga `inbox_radar.exe` y comprueba su SHA-256 contra `inbox_radar.exe.sha256` (o contra el digest que publica GitHub). Si no coincide, no actualiza.
4. Comprueba la firma Authenticode: Windows debe confirmar que el archivo no se ha modificado y el firmante debe ser uno de los certificados de `SIGNING_CERT_THUMBPRINTS` (config/update_settings.py). Si no, borra la descarga y no actualiza.
5. El programa se cierra; un script espera a que el .exe quede libre, lo reemplaza y arranca la version nueva.

### Para publicar una nueva version (desarrollador):

Las versiones se compilan, firman y publican **desde tu PC**, para que la clave de firma nunca pase por GitHub. GitHub Actions solo comprueba que el codigo compila.

```powershell
# Una sola vez
gh auth login

# 1. Haz commit de tus cambios en main
# 2. Prueba la compilacion y la firma sin publicar (opcional)
.\publicar_version.ps1 -Version 1.1.0 -SinPublicar
# 3. Publica
.\publicar_version.ps1 -Version 1.1.0
```

El script escribe la version en version.json, compila, firma con el certificado de `Cert:\CurrentUser\My`, verifica la firma igual que el actualizador, calcula el SHA-256, hace commit y tag, los sube y crea la Release con `inbox_radar.exe` e `inbox_radar.exe.sha256`.

Si PowerShell bloquea el script: `powershell -ExecutionPolicy Bypass -File .\publicar_version.ps1 -Version 1.1.0`.

### Certificado de firma

- Es **autofirmado** (`CN=Inbox Radar`, valido hasta diciembre de 2031). Protege las actualizaciones, pero Windows sigue mostrando "Editor desconocido" y el aviso de SmartScreen la primera vez que se abre el .exe. Para quitar ese aviso hace falta un certificado de una autoridad reconocida (Azure Trusted Signing o un certificado OV comercial).
- **Haz una copia de seguridad.** Si pierdes la clave, los programas ya instalados no aceptaran ninguna version nueva y habra que reinstalarlos a mano. Exportala con una contrasena tuya y guardala fuera del PC (USB, gestor de contrasenas), nunca en el repositorio:

  ```powershell
  $pwd = Read-Host "Contrasena para la copia" -AsSecureString
  Export-PfxCertificate -Cert Cert:\CurrentUser\My\FB86DCDAD8238F3A0D0C717B9D22B5174065BAFE -FilePath "E:\inbox_radar_firma.pfx" -Password $pwd
  ```
- **Cambiar de certificado:** publica primero una version firmada con el certificado viejo que ya incluya la huella del nuevo en `SIGNING_CERT_THUMBPRINTS`; despues ya puedes firmar con el nuevo.

---

## Limitaciones y notas importantes

- DNS/MX: La validacion de dominios requiere conexion a internet para consultar registros MX.
- Plataformas: solo Gravatar funciona. Los modulos de Amazon, Temu, Shein, Alibaba, TikTok y Facebook de platforms/ estan desactivados en main.py porque daban resultados falsos: consultan paginas de login generadas con JavaScript que no indican si la cuenta existe. Mientras solo este Gravatar (que no es VIP), filtrados_vip.csv saldra vacio.
- Antes de activar una plataforma nueva, compruebala con un correo que sepas que tiene cuenta y con uno inventado: si no da resultados distintos, no la actives. Confirmado y Disponible son definitivos y no se vuelven a comprobar.
- Windows: El instalador .exe esta compilado para Windows 64 bits.
- Base de datos: Un correo marcado como Confirmado o Disponible no se volbera a analizar para esa misma plataforma.

---

## Etica y uso responsable

Esta herramienta esta disenada para fines educativos y de auditoria con consentimiento. El usuario es responsable del uso que le de y debe cumplir con los Terminos de Servicio de cada plataforma consultada.

---

## Licencia

MIT License - Libre para uso personal y comercial con atribucion.

---

## Salidas del programa

| Archivo | Descripcion |
|---------|-------------|
| output/reporte_general.csv | Ultimo resultado de cada correo de input/correos.txt en cada plataforma, incluidos los obtenidos en ejecuciones anteriores |
| output/filtrados_vip.csv | Solo correos Confirmado en plataformas marcadas como VIP |
| historial.db | Base de datos SQLite con el historial completo |
