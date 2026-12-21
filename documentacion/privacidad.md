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
