# Visor del Boletín de Novedades · Universidad de Córdoba

**Web:** https://befv-uco.github.io/boletin-uco/

Presenta de forma más legible el [Boletín de Novedades](https://www.uco.es/servicios/actualidad/boletines)
diario de la Universidad de Córdoba y su [Agenda](https://www.uco.es/servicios/actualidad/agenda).
**No es una publicación oficial de la UCO**: toda la información sale de esas dos páginas públicas, y cada elemento
enlaza a su original.

Se actualiza **en cuanto sale cada boletín**: cada hora, de 7:00 a 15:00 (una hora más tarde en verano),
se mira el RSS de la UCO, y la web se regenera cuando aparece un boletín nuevo.

- **Boletín:** cada día, con las noticias destacadas arriba y los avisos agrupados por tema.
  Por defecto solo muestra lo nuevo; lo que se repite de días anteriores queda plegado.
- **Agenda:** calendario mensual dividido en **Cultura** y **Académica y científica**, con filtros
  por categoría. Las exposiciones y los cursos de varias semanas aparecen como franjas sobre el mes.
  Cada actividad enlaza a su ficha en la UCO y a su archivo de calendario (.ics).
- **Plazos:** convocatorias, ayudas e inscripciones ordenadas por la fecha de cierre que aparece
  en su texto.
- **Buscador** en boletines y agenda.
- Colores y tipografía del Manual de Identidad de la UCO (2020).
- **App instalable** en el móvil y el ordenador (PWA): en Android y Chrome aparece el botón
  «Instalar app»; en iPhone, Compartir → «Añadir a pantalla de inicio». Funciona sin conexión
  con el último boletín descargado.

## Cómo funciona

1. `boletines_uco.py` lee el [RSS de boletines](https://www.uco.es/servicios/actualidad/boletines?format=feed&type=rss),
   que trae los 20 últimos boletines completos, y guarda los que aún no tiene en `data/boletines/`
   (un boletín no cambia después de enviarse). Si no hay boletín nuevo, no hace nada más.
   Cuando ya tiene el boletín del día, deja de consultar el RSS hasta el día siguiente.
2. Cuando hay boletín nuevo (y, si no lo hay, en la comprobación de las 15:00), consulta la agenda del mes anterior, el actual y los 4 siguientes, y descarga el iCal de cada
   actividad nueva o que aún no ha terminado. Se guarda en `data/agenda.json`. Las actividades
   futuras que desaparecen de la agenda (anuladas) se borran.
3. Genera la web en `sitio/` con los últimos 45 días de boletines, y GitHub la publica.

Entre petición y petición a la web de la UCO hay una pausa de 1 segundo, y solo se descarga
lo que falta. La primera ejecución recupera además los 40 últimos boletines del archivo.

## Clasificación Cultura / Académica y científica

La categoría de la agenda de la UCO no basta: muchas presentaciones de libros, ciclos de
divulgación o tertulias figuran como «Conferencias, cursos y jornadas». Por eso se usan
también palabras del título (en `plantilla.html`, constantes `ACA` y `CUL`):

- **Académica y científica** si el título menciona curso, seminario, congreso, ponencia,
  simposio, webinar, FUNDECOR, microcredencial, etc.
- **Cultura** si es de las categorías Cine, Eventos culturales, Exposiciones, Eventos deportivos
  o Cooperación y solidaridad, o si el título menciona libro, poesía, concierto, coro, teatro,
  cine, exposición, muestra, música, tertulia, festival, etc.
- Lo demás, a **Académica y científica**.

Para cambiar dónde cae una actividad, añade o quita palabras en esas dos listas.

## Mantenimiento

- **Actualizar a mano:** pestaña *Actions* → «Actualizar boletines» → *Run workflow*
  (consulta el RSS y la agenda aunque ya esté el boletín del día).
- **Recuperar boletines antiguos:** `python boletines_uco.py --paginas 5` (20 boletines por página).
- **Probar en local:** `python boletines_uco.py` y abrir `sitio/index.html` con un servidor
  local (`python -m http.server -d sitio`). Con `--sin-red` solo regenera la web.
- Si la web de la UCO no responde en una comprobación, no se considera un fallo: queda un aviso
  amarillo en la ejecución y se reintenta a la hora siguiente.
- Si una actualización falla de verdad (por ejemplo, porque la UCO cambia el formato del boletín),
  GitHub envía un aviso por correo y la web sigue mostrando los últimos datos correctos.
- Para repetir una actualización, usa *Run workflow* mejor que *Re-run* (aunque ambos funcionan:
  siempre se parte de los datos más recientes).
  Las pruebas de `tests/` comprueban los lectores antes de cada actualización.

## Archivos

| Archivo | Para qué |
|---|---|
| `boletines_uco.py` | Descarga boletines y agenda, y genera la web (solo biblioteca estándar de Python). |
| `plantilla.html` | La web: diseño, vistas y reglas de clasificación. |
| `web/` | Archivos fijos de la app: manifiesto, *service worker* (`sw.js`) e iconos. |
| `data/boletines/` | Un JSON por boletín descargado. |
| `data/agenda.json` | Actividades de la agenda. |
| `data/estado.json` | Última actualización de la agenda y de la web. |
| `tests/` | Pruebas de los lectores con ejemplos reales recortados. |
| `.github/workflows/actualizar.yml` | Ejecución programada y publicación en GitHub Pages. |
