"""Tabla de cambios de la página de inicio. Los datos están en changelog.json (la versión nueva va arriba).
Solo se anotan versiones ya publicadas."""
import json
from datetime import date
from html import escape
from pathlib import Path

TEXT = {
    "en": {"title": "Changelog", "lead": "What changed in each released version.", "version": "Version",
           "date": "Date", "platform": "Platform", "changes": "What changed", "link": "Changelog"},
    "es": {"title": "Historial de cambios", "lead": "Qué cambió en cada versión publicada.", "version": "Versión",
           "date": "Fecha", "platform": "Plataforma", "changes": "Cambios", "link": "Cambios"},
}
MONTHS = {"en": "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(),
          "es": "ene feb mar abr may jun jul ago sep oct nov dic".split()}
CSS = """<style>
.cl{padding:72px 22px;scroll-margin-top:60px}
.cl-in{max-width:980px;margin:0 auto}
.cl h2{text-align:center;margin:0 0 8px}
.cl-lead{text-align:center;opacity:.7;margin:0 0 28px}
.cl table{width:100%;border-collapse:collapse;text-align:left;font-size:15px;line-height:1.45}
.cl th,.cl td{padding:14px 12px;border-bottom:1px solid rgba(128,128,128,.3);vertical-align:top;text-align:left}
.cl thead th{font-size:13px;opacity:.65;font-weight:600}
.cl td.v{font-weight:600;white-space:nowrap}
.cl td.d,.cl td.p{white-space:nowrap}
.cl ul{margin:0;padding-left:18px}
.cl li{margin:0 0 4px}
@media (max-width:700px){
.cl{padding:48px 18px}
.cl thead{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
.cl table,.cl tbody,.cl tr,.cl td{display:block}
.cl tr{padding:14px 0;border-bottom:1px solid rgba(128,128,128,.3)}
.cl td{border:0;padding:0}
.cl td.v,.cl td.d,.cl td.p{display:inline-block;margin:0 10px 6px 0}
}
</style>"""


def _date(value, lang):
    parts = value.split("-")
    month = MONTHS[lang][int(parts[1]) - 1]
    if len(parts) == 2:                      # solo se conoce el mes
        return f"{month} {parts[0]}"
    d = date.fromisoformat(value)
    return f"{month} {d.day}, {d.year}" if lang == "en" else f"{d.day} {month} {d.year}"


def add(page, lang):
    """Inserta la tabla al final del contenido y un enlace en el pie."""
    t = TEXT[lang]
    rows = json.loads((Path(__file__).resolve().parent / "changelog.json").read_text(encoding="utf-8"))
    body = "".join(
        f'<tr><td class="v">{escape(r["version"])}</td><td class="d">{_date(r["date"], lang)}</td>'
        f'<td class="p">{escape(r["platform"])}</td><td><ul>'
        + "".join(f"<li>{escape(x)}</li>" for x in r[lang]) + "</ul></td></tr>"
        for r in rows)
    head = "".join(f'<th scope="col">{t[k]}</th>' for k in ("version", "date", "platform", "changes"))
    section = (f'{CSS}\n<section class="cl" id="changelog" aria-labelledby="cl-title"><div class="cl-in">'
               f'<h2 id="cl-title">{t["title"]}</h2><p class="cl-lead">{t["lead"]}</p>'
               f'<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div></section>\n')
    if "</main>" not in page or 'class="footer-links"' not in page:
        raise SystemExit("changelog: no encuentro dónde insertar la tabla")
    page = page.replace("</main>", section + "</main>", 1)
    start = page.index('class="footer-links"')
    end = page.index(">", start) + 1
    return page[:end] + f'<a href="#changelog">{t["link"]}</a>' + page[end:]
