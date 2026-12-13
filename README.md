# Inbox Radar

Inbox Radar es una herramienta de OSINT para verificar si direcciones de correo electronico estan registradas en plataformas comerciales (Amazon, Temu, Shein, Alibaba, TikTok, Facebook, Gravatar, etc.).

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

Al iniciarse, el programa creara automaticamente las carpetas config/, input/ y output/.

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
- MAX_CONCURRENT — cantidad de correos verificados en paralelo
- MIN_DELAY / MAX_DELAY — pausa aleatoria entre peticiones (segundos)
- VIP_PLATFORMS — plataformas consideradas VIP para filtrados_vip.csv

### 4. Autoactualizacion (config/update_settings.py)
```python
GITHUB_USER = "TU_USUARIO"
GITHUB_REPO = "TU_REPOSITORIO"
UPDATE_SERVER_URL = f"https://raw.githubusercontent.com/{GITHUB_USER}/{GITHUB_REPO}/main/"
AUTO_UPDATE = True

## Como agregar nuevas plataformas

1. Crea un archivo en platforms/, por ejemplo platforms/amazon_check.py:

```python
from platforms.base_platform import BasePlatform
from core.http_engine import HttpEngine

class AmazonCheck(BasePlatform):
    def __init__(self):
        super().__init__(nombre="Amazon", vip=True)  # vip=True para filtrados_vip.csv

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

Cada vez que inicies inbox_radar.exe:

1. Lee la version local desde version.json.
2. Consulta el servidor remoto configurado en update_settings.py.
3. Si hay una version nueva, descarga el .exe actualizado.
4. El programa se cierra y se reemplaza automaticamente.

### Para publicar una nueva version (desarrollador):

```powershell
# 1. Modifica el codigo
# 2. Sube la version en version.json
# 3. Crea un tag y subelo a GitHub
git tag v1.1.0
git push --tags
```

GitHub Actions compilara automaticamente el .exe y lo subira a los Releases. Los usuarios lo recibiran al iniciar su programa.

---

## Limitaciones y notas importantes

- DNS/MX: La validacion de dominios requiere conexion a internet para consultar registros MX.
- Plataformas comerciales: Actualmente solo esta implementado Gravatar como modulo de prueba. Debes implementar los verificadores de Amazon, Temu, Shein, etc., heredando de BasePlatform.
- Windows: El instalador .exe esta compilado para Windows 64 bits.
- Base de datos: Un correo marcado como Confirmado o Disponible no se volbera a analizar para esa misma plataforma.

---

## Etica y uso responsable

Esta herramienta esta disenada para fines educativos y de auditoria con consentimiento. El usuario es responsable del uso que le de y debe cumplir con los Terminos de Servicio de cada plataforma consultada.

---

## Licencia

MIT License - Libre para uso personal y comercial con atribucion.

```

---

## Salidas del programa

| Archivo | Descripcion |
|---------|-------------|
| output/reporte_general.csv | Todos los resultados de todas las plataformas |
| output/filtrados_vip.csv | Solo correos Confirmado en plataformas marcadas como VIP |
| historial.db | Base de datos SQLite con el historial completo |
