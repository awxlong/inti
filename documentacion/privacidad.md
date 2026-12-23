# Privacidad

- Se guardan solo **hechos**: lugar mencionado, hora de corte, institución, URL, fecha de consulta.
- No se guardan nombres, teléfonos, rostros, matrículas, direcciones exactas de viviendas, metadatos
  EXIF ni cuentas de redes sociales de particulares. Solo se citan cuentas institucionales.
- `esquemas.py` rechaza `toponimo_original` y `notas` con patrones de teléfono, correo, cédula o
  `@cuenta` no institucional.
- De las capas municipales se descartan los campos `created_user` y `last_edited_user` (nombres de
  usuario del personal) al leer los originales.
- La exportación pública omite `notas`, `calidad` y `fecha_ingesta`.
- El modelo de lenguaje opcional para extraer topónimos debe ejecutarse **localmente**; ningún
  boletín se envía a servicios de terceros.

## Capa pública de eventos de SEGURA EP

150 de 491 direcciones identifican una vivienda (manzana, solar, villa, casa). Al importar:

1. se eliminan esas referencias del texto (`depurar_direccion`), conservando sector y parroquia;
2. el punto se mueve al centro de una celda de 200 m (`generalizar`) y se registra
   `precision_m = 200`;
3. no se importan los campos de usuario de edición de la capa.

La depuración cubre las formas reales encontradas en la capa: «Mz.1045-Sl.1,4,16,18»,
«MZ: 659 SL 9», «MZs. 1333 Y 1334», «S.12», «V1», «#45». Se comprobó sobre las 491 direcciones
que no queda ninguna (cada forma tiene una prueba en `pruebas/prueba_revision.py`). Se conservan
las referencias que no identifican una vivienda: «KM 22 VÍA A LA COSTA», «BLOQUE 21»,
«A 5 CASAS DEL CUERPO DE BOMBEROS».

La verificación automática marca para revisión humana los textos con tratamientos personales
(«Sr.», «Sra.», «Familia Pérez») o con números sueltos. No marca «Sagrada Familia» ni nombres de
calles que homenajean a personas (p. ej., «Sldo. …»): una calle con nombre propio no es un dato
personal.

Los datos crudos quedan en `datos/originales/` (ignorado por Git) y no se publican.
