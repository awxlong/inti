# Sesgos y limitaciones conocidas

- **«No reportado» no significa «no anegado».** Un lugar ausente de un boletín solo indica que nadie
  lo informó. El inventario es un registro de presencias; las ausencias son datos censurados.
- **Sesgo de observación.** Los boletines priorizan avenidas con cámaras del C5 y tránsito. Los
  barrios periféricos del noroeste (Monte Sinahí, Flor de Bastión, Socio Vivienda…) quedan
  subreportados aunque estén entre los más vulnerables.
- **Hora de corte ≠ hora de inicio.** La hora registrada es la del boletín, no la del comienzo de la
  anegación.
- **Precisión espacial heterogénea.** Una intersección tiene ±50 m; un sector, hasta ±2 000 m o más.
  No se debe interpretar un punto de sector como una calle concreta.
- **Cobertura del diccionario.** Las capas municipales no incluyen calles locales ni nombres
  populares (p. ej., «Av. del Bombero», «Calle J y Calle 40», «Mucho Lote 1» no se resuelven todavía).
  Falta integrar OpenStreetMap (CLAUDE.md §5.7) y ampliar los alias curados.
- **Licencia de las capas municipales no declarada.** El diccionario derivado no debe publicarse
  hasta contar con autorización del Municipio.
- El detector automático de datos personales es heurístico (teléfonos, correos, cuentas,
  cédulas). No reemplaza la revisión humana.

## Fuentes públicas incorporadas (20-dic-2026)

- **Capa «Eventos de Inundaciones» de SEGURA EP / SNGR (491 registros, 2011–2026):** son sobre
  todo atenciones a viviendas en zonas periféricas y rurales (Pascuales 198, Tarqui 118); solo
  traen fecha, sin hora. Complementan a la prensa, que se concentra en avenidas con cámaras y
  tránsito. Ninguna de las dos es un muestreo sistemático.
- Muy pocos registros antes de 2023: el aumento posterior refleja tanto lluvias como cambios en el
  registro; no se interpreta como tendencia.
- **Mareas:** predicciones astronómicas; el datum vertical no lo indica la fuente y la zona horaria
  se supone local (coincide con la hora que la prensa citó del INOCAR para el 16-dic-2026). No
  incluyen el efecto de El Niño ni del caudal del río (residuo), que requiere la serie observada.
- **Lluvia:** los boletines del INAMHI nombran estaciones sin coordenadas y el boletín diario solo
  muestra el último día publicado; la serie mensual de datosabiertos termina en 2019. Todavía no
  hay lluvia por evento.
- **Geocodificación:** OSM tiene nombres incompletos en el centro (p. ej., Lizardo García,
  Ayacucho); 23 de 31 lugares de prensa siguen sin ubicación hasta revisión humana.
