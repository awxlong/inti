# Lluvia satelital NASA GPM IMERG: cómo activarla

IMERG estima la lluvia cada 30 minutos en celdas de ≈10 km. El proyecto la usa **solo como
contexto** mientras llegan los datos de estaciones del INAMHI: toda la Guayaquil urbana cabe en
unas pocas celdas, así que **no es un dato por calle**. En el sitio aparece rotulada como
«estimación satelital ≈10 km».

## 1. Autorizar el archivo de datos de la NASA (una sola vez)

1. Entre en <https://urs.earthdata.nasa.gov> con su cuenta.
2. Vaya a **Applications → Authorized Apps → Approve More Applications**.
3. Busque **NASA GESDISC DATA ARCHIVE** y pulse **Authorize**. Sin este paso, la NASA responde
   «acceso denegado» aunque la contraseña sea correcta.

## 2. Guardar las credenciales en su Mac, no en el chat ni en Git

Elija **una** de estas opciones.

**Opción A (recomendada): un token.** En <https://urs.earthdata.nasa.gov>, entre en
**Generate Token**, genere uno y cópielo. Después abra el archivo `.env` en la carpeta del proyecto
(créelo copiando `.env.example` si no existe) y añada:

```
EARTHDATA_TOKEN=pegue-aquí-el-token
```

El token caduca a los 60 días; cuando caduque, genere otro y reemplácelo.

**Opción B: usuario y contraseña** en el mismo `.env`:

```
EARTHDATA_USUARIO=su_usuario_earthdata
EARTHDATA_CONTRASENA=su_contraseña
```

Su usuario de Earthdata no es su correo electrónico: es el nombre que eligió al registrarse y que
aparece en su perfil.

`.env` está en `.gitignore`: no se sube a GitHub. No comparta su contenido con nadie, tampoco con
asistentes de IA.

## 3. Probar la conexión

```
uv run python scripts/actualizar_imerg.py --probar
```

Descarga un solo archivo pequeño (las 15 celdas sobre Guayaquil de una media hora) e informa si
funcionó. Si funciona, la actualización automática (`scripts/actualizar_todo.py`) descargará cada
12 horas la lluvia de los últimos días. Para recuperar el historial desde septiembre de 2026:

```
uv run python scripts/actualizar_imerg.py --dias-recientes 120 --max 6000
```

La primera descarga tarda: es un archivo por cada media hora.

## Qué se guarda

- Originales: `datos/originales/nasa_imerg/<colección>/` (ignorado por Git).
- Series: `datos/procesados/lluvia_imerg_media_hora.parquet` y `lluvia_imerg_diaria.parquet`,
  con el producto usado (Early, Late o Final).
- Los datos faltantes quedan vacíos, nunca como 0 mm.
- Un acumulado (1, 3, 6, 24, 72 h) solo se calcula si están todas sus medias horas.

## Productos

| Producto | Latencia | Uso en el proyecto |
|---|---|---|
| Early (GPM_3IMERGHHE) | ≈4 h | últimos días |
| Late (GPM_3IMERGHHL) | ≈12–14 h | por defecto para días recientes |
| Final (GPM_3IMERGHH) | ≈3,5 meses | eventos de más de 100 días (calibrado con pluviómetros) |

El acceso usa el servicio OPeNDAP de la NASA, que recorta el archivo en el servidor. La búsqueda de
archivos (CMR) es pública y no necesita cuenta.
