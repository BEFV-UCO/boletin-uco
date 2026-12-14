"""Pruebas de los lectores con ejemplos reales recortados. Uso: python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

AQUI = Path(__file__).parent
sys.path.insert(0, str(AQUI.parent))
import boletines_uco as b  # noqa: E402

ARCHIVO = """<div class="archiveRow archiveRow1"><span class="acyarchivetitle"><a onclick="acymailing.openpopup('/servicios/actualidad/boletines/listid-1/mailid-5031-boletin-general-nueva-imagen?tmpl=component&tmpl=component',750,550); return false;" class="acymailingpopup " >Boletín de Novedades - Lunes, 14 de Diciembre de 2026</a></span><span class="sentondate">Enviado en 14 Diciembre 2026</span></div><div class="archiveRow archiveRow2"><span class="acyarchivetitle"><a onclick="acymailing.openpopup('/servicios/actualidad/boletines/listid-1/mailid-5030-boletin-general-nueva-imagen?tmpl=component&tmpl=component',750,550); return false;" class="acymailingpopup " >Boletín de Novedades - Sábado, 12 de Diciembre de 2026</a></span></div>"""

ICS = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VTIMEZONE\r\nTZID:Europe/Madrid\r\nBEGIN:STANDARD\r\n"
       "DTSTART:20251214T103000\r\nEND:STANDARD\r\nEND:VTIMEZONE\r\nBEGIN:VEVENT\r\nUID:UCOSYMP-164267\r\n"
       "CATEGORIES:Exposiciones\r\nSUMMARY:15/12/26 - 27/02/27 - Exposición \"Entre lanas y merinos. Una historia\r\n"
       "  con Futuro\"\r\nLOCATION:Archivo Histórico Provincial de Córdoba\\, C. Pompeyos\\, Córdoba\r\n"
       "DTSTART;TZID=Europe/Madrid:20261215T103000\r\nDTEND;TZID=Europe/Madrid:20270227T140000\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")


class Pruebas(unittest.TestCase):
    def test_archivo(self):
        l = b.leer_archivo(ARCHIVO)
        self.assertEqual([x["id"] for x in l], [5031, 5030])
        self.assertEqual(l[0]["fecha"], "2026-12-14")
        self.assertTrue(l[0]["url"].endswith("mailid-5031-boletin-general-nueva-imagen?tmpl=component"))

    def test_boletin(self):
        items = b.leer_boletin((AQUI / "ejemplo_boletin.html").read_text("utf-8"))
        aps = [i["apartado"] for i in items]
        tit = [i["titulo"] for i in items]
        self.assertEqual(aps[0], "Actualidad universitaria")
        self.assertIn("La Universidad de Córdoba organiza", tit[0])
        self.assertIn("Grado de Derecho", items[0]["entradilla"])
        self.assertIn("Her", items[1]["entradilla"])
        self.assertEqual(aps.count("Actualidad universitaria"), 2)        # sin «Más información»
        self.assertIn("Otras noticias", aps)
        self.assertEqual(aps.count("Esta semana en la UCO. Agenda de Actividades"), 2)
        self.assertIn("I Olimpiadas Turismo", tit[4])
        self.assertTrue(any(t.startswith("Convocatoria de ayudas") for t in tit))  # sin «»»
        self.assertIn("Investigación", aps)
        self.assertIn("Innovación y Transferencia", aps)
        self.assertFalse(any("Gerencia" in t or "Lea nuestras" in t for t in tit))  # comentarios y pie
        self.assertNotIn("UCOcultura", aps)
        self.assertEqual(len(items), 8)
        self.assertTrue(items[0]["imagen"].endswith("f621153a613ee9c28835f9331889e147_S.jpg"))
        self.assertTrue(items[1]["imagen"].endswith("16cc1a4c3d307092147b2220cbd024cd_S.jpg"))
        self.assertIn("thumb150x150", items[2]["imagen"])
        self.assertFalse(any("imagen" in i for i in items[3:]))      # agenda y avisos sin imagen

    def test_rss(self):
        cuerpo = (AQUI / "ejemplo_boletin.html").read_text("utf-8")
        rss = ('<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel><title>Actualidad</title>'
               '<item><title>Boletín de Novedades - Lunes, 14 de Diciembre de 2026</title>'
               '<link>https://www.uco.es/servicios/actualidad/boletines/listid-1-lista-para-el-boletin-completo/mailid-5031-boletin-general-nueva-imagen</link>'
               f'<description><![CDATA[{cuerpo}]]></description><pubDate>Mon, 14 Dec 2026 10:45:03 +0100</pubDate></item>'
               '</channel></rss>')
        l = b.leer_rss(rss)
        self.assertEqual(len(l), 1)
        self.assertEqual((l[0]["id"], l[0]["fecha"]), (5031, "2026-12-14"))
        self.assertEqual(len(b.leer_boletin(l[0]["html"])), 8)

    def test_ics(self):
        ev = b.leer_ics(ICS)
        self.assertEqual(ev["categoria"], "Exposiciones")
        self.assertEqual(ev["inicio"], "20261215T103000")
        self.assertEqual(ev["fin"], "20270227T140000")
        self.assertIn("con Futuro", ev["titulo"])
        self.assertEqual(ev["lugar"], "Archivo Histórico Provincial de Córdoba, C. Pompeyos, Córdoba")

    def test_corto(self):
        self.assertEqual(b.corto("https://www.uco.es/servicios/actualidad/index.php?option=com_acymailing&ctrl=url&subid=&urlid=60007&mailid=5031"), "a60007.5031")
        self.assertEqual(b.corto("https://www.uco.es/servicios/actualidad/servicios/actualidad/boletines/url/urlid-60061/mailid-5019?subid=0"), "a60061.5019")
        self.assertEqual(b.corto("servicios/actualidad/boletines/url/urlid-60061/mailid-5019"), "a60061.5019")
        self.assertEqual(b.corto("https://www.uco.es/servicios/actualidad/ciencia/item/170053-x?lang=es"), "ciencia/item/170053-x")


if __name__ == "__main__":
    unittest.main()
