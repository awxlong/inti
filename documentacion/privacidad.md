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

Los datos crudos quedan en `datos/originales/` (ignorado por Git) y no se publican.
