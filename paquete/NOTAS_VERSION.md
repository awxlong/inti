**Herramienta experimental de apoyo comunitario. No es una alerta oficial ni garantiza que una
calle esté transitable. En emergencias llame al 911.**

## Qué descargar

| Archivo | Para quién | Cómo se usa |
|---|---|---|
| `inti-sitio-*.zip` | Cualquier persona, cualquier equipo con navegador moderno (también Windows antiguos y teléfonos) | Descomprimir y doble clic en `index.html`. No instala nada |
| `inti-*.zip` (sin «sitio») | Personal técnico que revisa registros y prueba el plan de vigilancia | Descomprimir y doble clic en `instalar_y_abrir_windows.bat` (o `.command` en macOS, `.sh` en Linux). La primera vez instala y descarga datos públicos (30–40 min) |
| `*-SHA256SUMS.txt` | Quien quiera verificar la descarga | `certutil -hashfile archivo.zip SHA256` (Windows) o `shasum -a 256` |

Requisitos de la herramienta: Windows 10/11 de 64 bits, macOS o Linux; Internet; ~2 GB libres.
Windows XP, Vista, 7 y 8 no pueden ejecutar Python 3.12: use el sitio portátil.

Los paquetes no contienen datos sin licencia de redistribución. Ver README para el método, los
sesgos y las limitaciones.
