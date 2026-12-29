#!/usr/bin/env python3
"""Builds the jplus2 website into public/.

     python3 build.py           build the site
    python3 build.py serve     build it and preview it at http://localhost:8080

Texts are in content/en.json and content/es.json, settings in site.json, and the
style, script, images and downloads in assets/. Only Python 3 is needed.
"""
import functools
import http.server
import json
import re
import datetime
import sys
from html import escape
from pathlib import Path

import changelog
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "public"
LANGS = ["en", "es"]          # the first one is published at the top of the site
PAGES = {"home": "index.html", "privacy": "privacy.html", "support": "support.html", "thanks": "thanks.html", "get": "get.html"}

ICONS = {
    "native": '<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>',
    "box": '<path d="M21 8 12 3 3 8v8l9 5 9-5z"/><path d="m3 8 9 5 9-5M12 13v8"/>',
    "data": '<ellipse cx="12" cy="5.5" rx="8" ry="3"/><path d="M4 5.5v6.5c0 1.7 3.6 3 8 3s8-1.3 8-3V5.5M4 12v6.500c0 1.700 3.600 3 8 3s8-1.300 8-3V12"/>',
    "ai": '<path d="M10 3 11.800 8.200 17 10l-5.200 1.800L10 17l-1.800-5.200L3 10l5.200-1.800z"/><path d="M18 14l.9 2.100L21 17l-2.100.9L18 20l-.9-2.100L15 17l2.100-.9z"/>',
    "lock": '<rect x="5" y="11" width="14" height="10" rx="2.500"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    "mac": '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
}



def _ext_links(html):
    """Enlaces a otros dominios (no jglapps/jplus2): nueva pestaña + noopener noreferrer (homologación 2026-12-11)."""
    import re as _re
    def fix(m):
        tag = m.group(0)
        mm = _re.search(r'href="(https?://[^"]+)"', tag)
        if not mm or _re.search(r'https?://([\w-]+\.)*(jglapps\.com|jplus2\.com)(/|"|$)', mm.group(1) + '"'):
            return tag
        if "target=" not in tag:
            tag = tag.replace("<a ", '<a target="_blank" ', 1)
        if 'rel="' in tag:
            tag = _re.sub(r'rel="([^"]*)"', lambda r: 'rel="' + " ".join(dict.fromkeys(r.group(1).split() + ["noopener", "noreferrer"])) + '"', tag, 1)
        else:
            tag = tag.replace("<a ", '<a rel="noopener noreferrer" ', 1)
        return tag
    return _re.sub(r"<a\b[^>]*>", fix, html)

def load(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def fill(text, site):
    """Replaces the {placeholders} a text may use."""
    return (text.replace("{version}", site["version"]).replace("{size}", site["download_size"])
            .replace("{email}", site["contact_email"]).replace("{year}", site["year"])
            .replace("{price}", "$" + site.get("full_price", ""))
            .replace("{app_store_url}", site.get("app_store_url", ""))
            .replace("{iphone_price}", "$" + site.get("iphone_price", ""))
            .replace("{ipad_price}", "$" + site.get("ipad_price", ""))
            .replace("{windows_store_url}", site.get("windows_store_url", ""))
            .replace("{windows_price}", "$" + site.get("windows_price", "")))


def file_url(site, root):
    """The address of the installer itself, or "" while there is nothing to download."""
    url = site.get("download_url", "")
    return url if url.startswith("http") or not url else root + url


def email_gate(site):
    """The Buttondown username that collects the email before the download, or "" while the email page is off."""
    user = site.get("buttondown_username", "").strip()
    if user and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,40}", user):
        raise SystemExit("site.json: buttondown_username may only have letters, numbers, hyphens and underscores")
    return user


def download_link(site, root):
    """Where the download buttons lead: the email page when it is on, otherwise the thank-you page (which starts the
    download). "" while there is nothing to download."""
    if not site.get("download_url"):
        return ""
    return "get.html" if email_gate(site) else "thanks.html"


def lang_dir(lang):
    return "" if lang == LANGS[0] else lang + "/"


def picture(root, name, alt, w, h, lazy=True, cls=""):
    """A screenshot that follows the light or dark appearance of the visitor's system."""
    loading = ' loading="lazy" decoding="async"' if lazy else ' fetchpriority="high"'
    dark = "(prefers-color-scheme: dark)"
    return (f'<picture><source srcset="{root}img/{name}-dark.webp" type="image/webp" media="{dark}">'
            f'<source srcset="{root}img/{name}-dark.jpg" media="{dark}">'
            f'<source srcset="{root}img/{name}-light.webp" type="image/webp">'
            f'<img class="shot {cls}" src="{root}img/{name}-light.jpg" alt="{escape(alt)}" width="{w}" height="{h}"{loading}></picture>')


def picture_jpg(root, name, alt, w, h):
    """A JPEG-only screenshot that follows the light or dark appearance of the visitor's system."""
    return (f'<picture><source srcset="{root}img/{name}-dark.jpg" media="(prefers-color-scheme: dark)">'
            f'<img class="shot" src="{root}img/{name}-light.jpg" alt="{escape(alt)}" width="{w}" height="{h}" loading="lazy" decoding="async"></picture>')


def icon_img(root, size, cls="", alt="", lazy=False):
    loading = ' loading="lazy" decoding="async"' if lazy else ""
    return (f'<picture><source srcset="{root}img/icon-dark.png" media="(prefers-color-scheme: dark)">'
            f'<img class="{cls}" src="{root}img/icon-light.png" alt="{escape(alt)}" width="{size}" height="{size}"{loading}></picture>')


def image_size(name):
    """Width and height of a screenshot, read from the JPEG file itself."""
    data = (ROOT / "assets" / "img" / f"{name}-light.jpg").read_bytes()
    i = 2
    while i < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            return int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big")
        i += 2 + int.from_bytes(data[i + 2:i + 4], "big")
    return 1500, 1000


def layout(site, t, lang, page, title, description, body, crumb=None, guide=None, article=None):
    # "Rate on the App Store": only where readers can come from the store, never on the Lite download pages
    rate = (f'<a href="{escape(site["rate_url"])}" rel="noopener" data-goatcounter-click="rate-mac" data-goatcounter-title="Rate on the App Store">'
            + ("Valorar en la App Store" if lang == "es" else "Rate on the App Store") + '</a>') if site.get("rate_url") and page not in ("thanks", "get") else ""
    root = "" if lang == LANGS[0] else "../"
    here = guide["file"] if guide else PAGES[page]
    home = "index.html" if page != "home" else ""
    other = [l for l in LANGS if l != lang][0]
    other_t = load(f"content/{other}.json")
    # the address of this same page in the other language; ?lang= records that the visitor chose it
    plain = f"{root}{lang_dir(other)}{here if page != 'home' else ''}" or "./"
    if guide:      # a guide has its own address in each language, and may exist in only one
        plain = (f"{root}{lang_dir(other)}{guide['pairs'][other]}.html" if other in guide["pairs"] else f"{root}{lang_dir(other)}")
    other_href = f"{plain}?lang={other}"
    names = {l: (t if l == lang else other_t)["lang_name"] for l in LANGS}
    toggle = f'<div class="lang-toggle" role="group" aria-label="{names[LANGS[0]]} / {names[LANGS[1]]}">'
    for l in LANGS:
        if l == lang:
            toggle += f'<span class="on" aria-current="true" title="{names[l]}">{l.upper()}</span>'
        else:
            toggle += f'<a href="{other_href}" lang="{l}" hreflang="{l}" title="{names[l]}" aria-label="{names[l]}">{l.upper()}</a>'
    toggle += "</div>"
    # only the default (English) address redirects: an explicit /es/ link is respected
    # runs before the page is drawn: a first visit opens in the language of the visitor's system, and later
    # visits in the language chosen with the switch
    detect = ("<script>(function(){try{var here='%s',store=null,q=/[?&]lang=(%s)/.exec(location.search);"
              "try{store=localStorage.getItem('jpp-lang')}catch(e){}"
              "if(q){try{localStorage.setItem('jpp-lang',q[1])}catch(e){}"
              "history.replaceState(null,'',location.pathname+location.hash);return}"
              "var sys=((navigator.languages&&navigator.languages[0])||navigator.language||'').toLowerCase().slice(0,2);"
              "var want=store||(sys==='%s'?sys:'%s');"
              "if(here==='%s'&&want!==here)location.replace('%s'+location.hash)}catch(e){}})();</script>"
              % (lang, "|".join(LANGS), LANGS[1], LANGS[0], LANGS[0], plain))
    if guide and other not in guide["pairs"]:
        detect = ""      # no translation of this guide: do not bounce the visitor to a page that does not exist
    base = site.get("base_url", "").rstrip("/")
    seo = ""
    if base:
        locale = {"en": "en_US", "es": "es_ES"}
        url = f'{base}/{lang_dir(lang)}{here if page != "home" else ""}'
        seo += f'<meta property="og:url" content="{url}">\n<meta property="og:site_name" content="{escape(site["app_name"])}">\n'
        seo += f'<meta property="og:locale" content="{locale.get(lang, lang)}">\n'
        seo += "".join(f'<meta property="og:locale:alternate" content="{locale.get(l, l)}">\n' for l in LANGS if l != lang and (not guide or l in guide["pairs"]))
        seo += f'<link rel="canonical" href="{base}/{lang_dir(lang)}{here if page != "home" else ""}">\n'
        if guide:
            for l, sl in guide["pairs"].items():
                seo += f'<link rel="alternate" hreflang="{l}" href="{base}/{lang_dir(l)}{sl}.html">\n'
            xl = LANGS[0] if LANGS[0] in guide["pairs"] else lang
            seo += f'<link rel="alternate" hreflang="x-default" href="{base}/{lang_dir(xl)}{guide["pairs"][xl]}.html">\n'
        else:
            for l in LANGS:
                seo += f'<link rel="alternate" hreflang="{l}" href="{base}/{lang_dir(l)}{here if page != "home" else ""}">\n'
            seo += f'<link rel="alternate" hreflang="x-default" href="{base}/{here if page != "home" else ""}">\n'
        seo += (f'<meta property="og:image" content="{base}/img/og.png">\n<meta property="og:image:width" content="1200">\n'
                f'<meta property="og:image:height" content="630">\n<meta property="og:image:alt" content="{escape(site["app_name"])}">\n'
                f'<meta name="twitter:card" content="summary_large_image">\n<meta name="twitter:title" content="{escape(title)}">\n'
                f'<meta name="twitter:description" content="{escape(description)}">\n<meta name="twitter:image" content="{base}/img/og.png">\n')
        if page in ("thanks", "get"):
            seo += '<meta name="robots" content="noindex">\n'
        ids = {"site": f"{base}/#website", "person": f"{base}/#person", "app": f"{base}/#app"}
        graph = []
        if page == "home":
            gate = bool(email_gate(site))
            graph = [
                {"@type": "WebSite", "@id": ids["site"], "url": f"{base}/", "name": site["app_name"],
                 "inLanguage": LANGS, "publisher": {"@id": ids["person"]}},
                {"@type": "Person", "@id": ids["person"], "name": site["author"], "url": f"{base}/",
                 "sameAs": [site["github_profile"]] if site.get("github_profile") else []},
                {"@type": "SoftwareApplication", "@id": ids["app"], "name": site["app_name"],
                 "alternateName": site["app_name"] + " Lite", "url": url, "inLanguage": lang,
                 "description": description, "applicationCategory": "DeveloperApplication",
                 "operatingSystem": "macOS 12.0 or later, Windows 10 or later", "softwareVersion": site["version"],
                 "fileSize": site["download_size"], "image": f"{base}/img/og.png",
                 "screenshot": [f"{base}/img/{n}-light.jpg" for n in ("overview", "debug", "assistant", "excel")],
                 "author": {"@id": ids["person"]}, "publisher": {"@id": ids["person"]},
                 "offers": [{"@type": "Offer", "name": site["app_name"] + " Lite", "price": "0", "priceCurrency": "USD",
                             "availability": "https://schema.org/InStock", "url": f"{base}/{lang_dir(lang)}#download"}]
                           + ([{"@type": "Offer", "name": site["app_name"] + (" (full version, Mac App Store)" if site.get("app_store_url") else " (full version, coming to the Mac App Store)"),
                                "price": site["full_price"], "priceCurrency": "USD",
                                "availability": "https://schema.org/InStock" if site.get("app_store_url") else "https://schema.org/PreOrder",
                                "url": site.get("app_store_url") or f"{base}/{lang_dir(lang)}#editions"}] if site.get("full_price") else [])
                           + ([{"@type": "Offer", "name": site["app_name"] + " for Windows", "price": site["windows_price"], "priceCurrency": "USD",
                                "availability": "https://schema.org/InStock", "url": site["windows_store_url"]}] if site.get("windows_store_url") else []),
                 "featureList": [re.sub("<[^>]+>", "", r[0]) for r in t["editions"]["rows"]]}]
            if t.get("home_faq"):
                graph.append({"@type": "FAQPage", "mainEntity": [
                    {"@type": "Question", "name": re.sub("<[^>]+>", "", q["q"]),
                     "acceptedAnswer": {"@type": "Answer", "text": re.sub("<[^>]+>", "", fill(q["a"], site))}} for q in t["home_faq"]["items"]]})
            if site.get("download_url"):
                graph[2]["installUrl"] = f"{base}/{lang_dir(lang)}{'get' if gate else 'thanks'}.html"
        elif page == "guide" and article:
            graph = [{"@type": "Person", "@id": ids["person"], "name": site["author"], "url": f"{base}/"},
                     {"@type": "Article", "headline": article["headline"], "description": description, "inLanguage": lang,
                      "datePublished": article["published"], "dateModified": article["updated"], "url": url,
                      "mainEntityOfPage": url, "image": f"{base}/img/og.png", "author": {"@id": ids["person"]},
                      "publisher": {"@id": ids["person"]}},
                     {"@type": "BreadcrumbList", "itemListElement": [
                         {"@type": "ListItem", "position": 1, "name": site["app_name"], "item": f"{base}/{lang_dir(lang)}"},
                         {"@type": "ListItem", "position": 2, "name": crumb, "item": url}]}]
        elif crumb:
            graph = [{"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": site["app_name"], "item": f"{base}/{lang_dir(lang)}"},
                {"@type": "ListItem", "position": 2, "name": crumb, "item": url}]}]
        if graph:
            seo += '<script type="application/ld+json">' + json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False) + "</script>\n"
    download = download_link(site, root)
    n, f = t["nav"], t["footer"]
    donate_btn = (f'<a class="btn btn-small btn-donate" href="{escape(site["donate_url"])}" target="_blank" rel="noopener" '
                  f'aria-label="{escape(n["donate_label"])}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21s-7.5-4.6-9.5-9.3C1.1 8.3 3 5 6.2 5c2 0 3.4 1.1 4.2 2.4h.2C11.4 6.1 12.800 5 14.8 5 18 5 19.900 8.300 18.500 11.700 16.500 16.400 12 21 12 21z" transform="translate(1 0)" fill="currentColor"/></svg><span>{n["donate"]}</span></a>'
                  if site.get("donate_url") else "")
    nav_button = (f'<a class="btn btn-small" href="{download}">{n["download"]}</a>' if download
                  else f'<span class="btn btn-small btn-soon">{t["soon"]["soon"]}</span>')
    donate = f'<a href="{escape(site["donate_url"])}" rel="noopener">{f["donate"]}</a>' if site.get("donate_url") else ""
    glinks = "".join(f'<a href="{g["slug"]}.html">{g["short"]}</a>' for g in GUIDES.get(lang, []))
    guides_nav = f'<nav class="footer-guides" aria-label="{escape(f["guides"])}"><strong>{f["guides"]}</strong>{glinks}</nav>' if glinks else ""
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<script>document.documentElement.classList.add("nav-js")</script>
{detect}
<title>{escape(title)}</title>
<meta name="description" content="{escape(description)}">
<meta name="color-scheme" content="light dark">
<meta name="theme-color" content="#ffffff" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#000000" media="(prefers-color-scheme: dark)">
<meta property="og:type" content="website">
<meta property="og:title" content="{escape(title)}">
<meta property="og:description" content="{escape(description)}">
{seo}<link rel="icon" type="image/png" href="{root}img/favicon.png">
<link rel="apple-touch-icon" href="{root}img/apple-touch-icon.png">
<link rel="stylesheet" href="{root}css/styles.css">
</head>
<body class="page-{page}">
<a class="skip" href="#top">{n["skip"]}</a>
<header class="nav" id="nav">
  <div class="nav-in">
    <a class="jgl-home" href="https://jglapps.com/" aria-label="JGL Apps"><img src="{root}img/jgl-icon.png" alt="" width="28" height="28"></a><a class="brand" href="{home or '#top'}">{icon_img(root, 28, "brand-icon")}<span>{site["app_name"]}</span></a>
    <nav class="nav-links" id="menu" aria-label="{escape(n['main_label'])}">
      <a href="{home}#features">{n["features"]}</a>
      <a href="{home}#compare">{n["compare"]}</a>
      <a href="{home}#editions">{n["editions"]}</a>
      <a href="{home}#guides">{n["guides"]}</a>
      <a href="support.html">{n["support"]}</a>
      {f'<a class="menu-only" href="{download}">{n["download"]}</a>' if download else ""}
    </nav>
    <div class="nav-end">
      {toggle}
      {nav_button}
      <button class="nav-toggle" type="button" aria-expanded="false" aria-controls="menu" aria-label="{escape(n["menu"])}"><span></span></button>
    </div>
  </div>
</header>
<main id="top">
{body}
</main>
<footer class="footer">
  <div class="wrap">
    <div class="footer-top">
      <a class="brand" href="{home or '#top'}">{icon_img(root, 28, "brand-icon")}<span>{site["app_name"]}</span></a>
      <nav class="footer-links" aria-label="{escape(f["nav_label"])}">
        <a href="privacy.html">{f["privacy"]}</a>
        <a href="https://jglapps.com/{"es/" if lang == "es" else ""}terms/">{"Términos" if lang == "es" else "Terms"}</a>
        <a href="https://jglapps.com/{"es/" if lang == "es" else ""}refunds/">{"Reembolsos" if lang == "es" else "Refunds"}</a>
        {rate}
        <a href="support.html">{f["support"]}</a>
        <a href="{PRESS[lang]}.html">{f["press"]}</a>
        <a href="mailto:{site["contact_email"]}?subject=jplus2">{f["contact"]}</a>
        {donate}
        <a href="{other_href}" lang="{other}" hreflang="{other}">{other_t["lang_name"]}</a>
      </nav>
    </div>
    {guides_nav}
    <p class="fine">© {site["year"]} {site["author"]}. {f["rights"]}</p>
    <p class="fine">{f["credits"]}</p>
  </div>
</footer>
<script src="{root}js/main.js" defer></script>
{visit_counter(site)}</body>
</html>
"""


def chip(t, edition):
    e = t["editions"]
    return (f'<span class="chip chip-full">{e["chip_full"]}</span>' if edition == "full"
            else f'<span class="chip">{e["chip_both"]}</span>')


def not_found(site):
    """404.html: GitHub Pages shows it for any address that does not exist, so everything here is absolute."""
    en, es = load("content/en.json"), load("content/es.json")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>404 — jplus2</title>
<meta name="robots" content="noindex">
<meta name="color-scheme" content="light dark">
<link rel="icon" type="image/png" href="/img/favicon.png">
<link rel="stylesheet" href="/css/styles.css">
</head>
<body class="page-404">
<main id="top" class="notfound">
  <div class="wrap">
    <picture><source srcset="/img/icon-dark.png" media="(prefers-color-scheme: dark)"><img class="hero-icon" src="/img/icon-light.png" alt="" width="96" height="96"></picture>
    <h1>404</h1>
    <p class="lead" lang="en">{en["notfound"]["text"]}</p>
    <p class="lead" lang="es">{es["notfound"]["text"]}</p>
    <div class="actions">
      <a class="btn" href="/" lang="en">{en["notfound"]["home"]}</a>
      <a class="btn btn-ghost" href="/es/" lang="es">{es["notfound"]["home"]}</a>
    </div>
  </div>
</main>
</body>
</html>
"""


def get_page(site, t, lang):
    """get.html: asks for the email, sends it to Buttondown in a new tab (its form must be a normal form post: it may show a
    CAPTCHA), and takes this tab on to thanks.html, which starts the download."""
    root = "" if lang == LANGS[0] else "../"
    k = t["getpage"]
    user = email_gate(site)
    action = f"https://buttondown.com/api/emails/embed-subscribe/{user}"
    body = f"""<section class="thanks wrap getpage">
  {icon_img(root, 96, "cta-icon")}
  <h1>{k["title"]}</h1>
  <p class="lead">{fill(k["lead"], site)}</p>
  <form class="emailform" id="emailform" method="post" action="{action}" target="_blank" rel="noopener" novalidate>
    <label for="email">{k["label"]}</label>
    <input id="email" name="email" type="email" required autocomplete="email" inputmode="email" spellcheck="false" autocapitalize="off"
      pattern="[^@\\s]+@[^@\\s]+\\.[^@\\s]{{2,}}" aria-describedby="hint" placeholder="{escape(k["placeholder"])}">
    <input type="hidden" name="embed" value="1">
    <input type="hidden" name="tag" value="download-lite">
    <p class="hint" id="hint" role="status" aria-live="polite" data-empty="{escape(k["hint"])}" data-invalid="{escape(k["invalid"])}"></p>
    <button class="btn btn-large" id="send" type="submit" aria-describedby="hint">{fill(k["button"], site)}</button>
  </form>
  <p class="skiprow"><a class="btn btn-ghost btn-large" id="skipdl" href="thanks.html">{k["skip"]}</a></p>
  <p class="note" id="after" hidden>{k["after"]}</p>
  <p class="note">{k["notice"]}</p>
</section>
<script>(function(){{
var f=document.getElementById("emailform"),i=document.getElementById("email"),b=document.getElementById("send"),h=document.getElementById("hint");
if(!f||!i||!b)return;
var re=/^[^@\\s]+@[^@\\s]+\\.[^@\\s]{{2,}}$/;
var sent=false;
function ok(){{return re.test(i.value.trim())}}
function sync(){{var v=i.value.trim(),good=ok();b.disabled=sent||!good;b.setAttribute("aria-disabled",good?"false":"true");
h.textContent=good?"":(v?h.dataset.invalid:h.dataset.empty);i.setAttribute("aria-invalid",(!good&&v)?"true":"false")}}
["input","change","keyup","blur","paste"].forEach(function(n){{i.addEventListener(n,sync)}});
var last=null;function watch(){{if(i.value!==last){{last=i.value;sync()}}}}
watch();setInterval(watch,400);   // some browsers fill the field (autofill, password managers) without firing an event
var sk=document.getElementById("skipdl");
if(sk)sk.addEventListener("click",function(){{try{{sessionStorage.removeItem("jpp-dl")}}catch(x){{}}}});
f.addEventListener("submit",function(e){{
if(!ok()){{e.preventDefault();sync();i.focus();return}}
i.value=i.value.trim();
try{{sessionStorage.removeItem("jpp-dl")}}catch(x){{}}
document.getElementById("after").hidden=false;sent=true;b.disabled=true;
setTimeout(function(){{location.href="thanks.html"}},1200)}});
}})();</script>
"""
    return layout(site, t, lang, "get", k["meta_title"], k["meta_desc"], body)


def thanks_page(site, t, lang):
    root = "" if lang == LANGS[0] else "../"
    k = t["thanks"]
    sha = site.get("download_sha256", "")
    f = lambda text: fill(text, site).replace("{sha256}", sha)
    steps = "".join(f'<li><h3>{f(a)}</h3><p>{f(b)}</p></li>' for a, b in k["steps"])
    nxt = "".join(f'<article class="tile"><h3>{a}</h3><p>{b}</p><p><a href="{href}">{label} ›</a></p></article>' for a, b, href, label in k["next"])
    donate = (f'<p class="thanks-donate">{k["donate_text"]} <a href="{escape(site["donate_url"])}" target="_blank" rel="noopener">{k["donate"]}</a></p>'
              if site.get("donate_url") else "")
    verify = ""
    if sha:
        verify = (f'<section class="thanks-verify"><h2>{k["verify_title"]}</h2><p>{k["verify_text"]}</p>'
                  f'<pre><code>shasum -a 256 ~/Downloads/jplus2-Lite-{site["version"]}.dmg</code></pre>'
                  f'<p>{k["verify_expect"]}</p><pre><code class="hash">{sha}</code></pre></section>')
    url = escape(file_url(site, root))
    body = f"""<section class="thanks wrap">
  {icon_img(root, 96, "cta-icon")}
  <h1>{k["title"]}</h1>
  <p class="lead" id="status">{k["status"]}</p>
  <div class="actions"><a class="btn btn-large" id="dl" href="{url}">{f(k["button"])}</a></div>
  <p class="note">{f(k["note"])}</p>
  <section class="thanks-steps"><h2>{k["steps_title"]}</h2><ol>{steps}</ol></section>
  {verify}
  <section class="thanks-next"><h2>{k["next_title"]}</h2><div class="tiles">{nxt}</div>{donate}</section>
  <p class="thanks-back"><a href="index.html">‹ {k["back"]}</a></p>
</section>
<script>(function(){{var a=document.getElementById("dl");if(!a)return;try{{if(sessionStorage.getItem("jpp-dl")==="1")return;sessionStorage.setItem("jpp-dl","1")}}catch(e){{}}setTimeout(function(){{location.href=a.href}},900)}})();</script>
"""
    return layout(site, t, lang, "thanks", k["meta_title"], k["meta_desc"], body)


def visit_counter(site):
    """GoatCounter: cookie-free visit counting. Nothing is added until `goatcounter_code` is set in site.json.
    It is skipped for visitors who send Do Not Track, and when the site is previewed on this computer."""
    code = site.get("goatcounter_code", "").strip()
    if not code:
        return ""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", code):
        raise SystemExit("site.json: goatcounter_code must be only lowercase letters, numbers and hyphens")
    return ('<script>(function(){try{if(navigator.doNotTrack==="1"||window.doNotTrack==="1"||'
            '/^(localhost|127\\.|\\[::1\\])/.test(location.hostname))return}catch(e){}'
            'var s=document.createElement("script");s.async=true;s.src="https://gc.zgo.at/count.js";'
            's.setAttribute("data-goatcounter","https://' + code + '.goatcounter.com/count");document.body.appendChild(s)})()</script>\n')


def load_guides():
    """content/guides/*.json: one file per page and language. Pages of the same `group` are translations of each other."""
    out = {l: [] for l in LANGS}
    for f in sorted((ROOT / "content" / "guides").glob("*.json")):
        g = json.loads(f.read_text(encoding="utf-8"))
        out.setdefault(g["lang"], []).append(g)
    for l in out:
        out[l].sort(key=lambda g: g.get("order", 99))
    return out


GUIDES = load_guides()


def guide_pairs(g):
    """{language: slug} for every language this guide exists in."""
    return {l: x["slug"] for l, lst in GUIDES.items() for x in lst if x["group"] == g["group"]}


EMAIL_RE = r"[^@\s]+@[^@\s]+\.[^@\s]{2,}"


def waitlist_form(site, t, lang, tag):
    """Waiting list for the full version: a Buttondown form with the same validated button as get.html, or a mailto link."""
    k, g = t["waitlist"], t["getpage"]
    user = email_gate(site)
    if not user:
        notify = f'mailto:{site["contact_email"]}?subject={quote(t["soon"]["notify_subject"])}'
        return (f'<aside class="waitlist"><h2>{k["title"]}</h2><p>{k["text"]}</p>'
                f'<p><a class="btn" href="{notify}">{t["soon"]["notify"]}</a></p></aside>')
    uid = f"wl-{tag}"
    return f"""<aside class="waitlist" id="waitlist">
  <h2>{k["title"]}</h2>
  <p>{k["text"]}</p>
  <form class="emailform" id="{uid}" method="post" action="https://buttondown.com/api/emails/embed-subscribe/{user}" target="_blank" rel="noopener" novalidate>
    <label for="{uid}-email">{k["label"]}</label>
    <input id="{uid}-email" name="email" type="email" required autocomplete="email" inputmode="email" spellcheck="false" autocapitalize="off"
      pattern="{EMAIL_RE}" aria-describedby="{uid}-hint" placeholder="{escape(g["placeholder"])}">
    <input type="hidden" name="embed" value="1">
    <input type="hidden" name="tag" value="{tag}">
    <p class="hint" id="{uid}-hint" role="status" aria-live="polite" data-empty="{escape(k["hint"])}" data-invalid="{escape(g["invalid"])}"></p>
    <button class="btn" type="submit">{k["button"]}</button>
  </form>
  <p class="note" id="{uid}-after" hidden>{k["after"]}</p>
  <p class="note">{k["notice"]}</p>
</aside>
<script>(function(){{
var f=document.getElementById("{uid}"),i=document.getElementById("{uid}-email"),b=f&&f.querySelector("button"),h=document.getElementById("{uid}-hint");
if(!f||!i||!b)return;
var re=/^{EMAIL_RE}$/;
var sent=false;
function ok(){{return re.test(i.value.trim())}}
function sync(){{var v=i.value.trim(),good=ok();b.disabled=sent||!good;b.setAttribute("aria-disabled",good?"false":"true");
h.textContent=good?"":(v?h.dataset.invalid:h.dataset.empty);i.setAttribute("aria-invalid",(!good&&v)?"true":"false")}}
i.addEventListener("input",function(){{sent=false}});   // editing the address allows another send
["input","change","keyup","blur","paste"].forEach(function(n){{i.addEventListener(n,sync)}});
var last=null;function watch(){{if(i.value!==last){{last=i.value;sync()}}}}
watch();setInterval(watch,400);
f.addEventListener("submit",function(e){{if(!ok()){{e.preventDefault();sync();i.focus();return}}
i.value=i.value.trim();document.getElementById("{uid}-after").hidden=false;sent=true;b.disabled=true}});
}})();</script>
"""


def playground_html(site, t, root):
    """SQL on a CSV in the browser (assets/js/playground.js + assets/vendor/sql-wasm.*). Runs locally; nothing is uploaded."""
    k = t["playground"]
    live = bool(site.get("app_store_url"))
    href = escape(site["app_store_url"]) if live else "#waitlist"
    cta = (f'<a class="btn" href="{href}" rel="noopener" data-goatcounter-click="playground-appstore" data-goatcounter-title="Playground: Mac App Store">{k["cta_live"]}</a>'
           if live else f'<a class="btn" href="{href}" data-goatcounter-click="playground-waitlist" data-goatcounter-title="Playground: waitlist">{k["cta_soon"]}</a>')
    msg = escape(json.dumps(k["msg"], ensure_ascii=False), quote=True)
    return f'''<section class="pg" id="pg" data-root="{root}" data-msg="{msg}">
<h2>{k["title"]}</h2><p>{k["text"]}</p>
<div class="pg-load"><label class="btn btn-ghost pg-pick">{k["choose"]}<input type="file" id="pg-file" accept=".csv,.tsv,.txt,text/csv" hidden></label>
<button type="button" class="btn btn-ghost" id="pg-sample">{k["sample"]}</button><span class="fine">{k["private"]}</span></div>
<p class="fine" id="pg-cols">{k["empty_table"]}</p>
<textarea id="pg-sql" class="pg-sql" rows="4" spellcheck="false" aria-label="SQL" disabled placeholder="SELECT region, SUM(revenue) FROM data GROUP BY region;"></textarea>
<p><button type="button" class="btn" id="pg-run" disabled>{k["run"]}</button> <span class="fine">{k["shortcut"]}</span></p>
<p class="pg-status" id="pg-status" role="status" aria-live="polite"></p>
<div class="pg-out" id="pg-out"></div>
<div class="pg-after" id="pg-after" hidden><p>{k["after"]}</p><p>{cta}</p>{eu_note(site, t)}</div>
</section>
<script src="{root}js/playground.js" defer></script>'''


def guide_page(site, t, lang, g):
    """A comparison or how-to page in content/guides/."""
    root = "" if lang == LANGS[0] else "../"
    ui = t["guide_ui"]
    download = download_link(site, root)
    parts = [f'<article class="doc wrap gpage">',
             f'<nav class="crumbs" aria-label="{escape(ui["crumbs"])}"><a href="index.html">{site["app_name"]}</a> <span aria-hidden="true">›</span> <span>{g["short"]}</span></nav>',
             f'<h1>{g["h1"]}</h1>',
             f'<p class="fine">{ui["updated"]}: <time datetime="{g["updated"]}">{g["updated"]}</time></p>',
             f'<p class="lead">{g["lead"]}</p>']
    for sec in g["sections"]:
        parts.append(f'<h2>{sec["h2"]}</h2>\n{fill(sec["html"], site)}')
    if g.get("playground"):
        parts.append(playground_html(site, t, root))
    if g["cta"] == "waitlist" and site.get("app_store_url"):   # the full version is out: link to the store instead of the waiting list
        k = t["editions"]["full"]
        parts.append(f'<aside class="gcta"><h2>{t["cta"]["store"]}</h2><p>{store_button(site, k["button"], k["button_soon"], "btn")}</p>{eu_note(site, t)}</aside>')
    elif g["cta"] == "waitlist":
        parts.append(waitlist_form(site, t, lang, g.get("tag", "waitlist-full")))
    elif download:
        parts.append(f'<aside class="gcta"><h2>{ui["cta_title"]}</h2><p>{fill(ui["cta_text"], site)}</p>'
                     f'<p class="note">{fill(ui["cta_note"], site)}</p></aside>')
    if g.get("faq"):
        parts.append(f'<h2>{ui["faq"]}</h2>\n<dl class="faq">' + "".join(f'<dt>{q["q"]}</dt><dd>{fill(q["a"], site)}</dd>' for q in g["faq"]) + "</dl>")
    rel = [x for grp in g.get("related", []) for x in GUIDES.get(lang, []) if x["group"] == grp]
    if rel:
        parts.append(f'<h2>{ui["related"]}</h2>\n<ul class="related">' + "".join(f'<li><a href="{x["slug"]}.html">{x["card_title"]}</a></li>' for x in rel) + "</ul>")
    parts.append("</article>")
    return layout(site, t, lang, "guide", g["meta_title"], g["meta_description"], "\n".join(parts), crumb=g["short"],
                  guide={"file": f'{g["slug"]}.html', "pairs": guide_pairs(g)},
                  article={"headline": g["h1"], "published": g["published"], "updated": g["updated"]})


def guides_home(site, t, lang):
    gs = GUIDES.get(lang, [])
    if not gs:
        return ""
    k = t["guides_home"]
    tiles = "".join(f'      <article class="tile reveal"><h3>{g["card_title"]}</h3><p>{g["card_text"]}</p>'
                    f'<p><a href="{g["slug"]}.html">{k["read"]} ›</a></p></article>\n' for g in gs)
    return f"""<section class="section" id="guides">
  <div class="wrap">
    <p class="eyebrow reveal">{k["eyebrow"]}</p>
    <h2 class="reveal">{k["title"]}</h2>
    <p class="lead reveal">{k["text"]}</p>
    <div class="tiles">
{tiles}    </div>
  </div>
</section>

"""


def faq_home(site, t):
    k = t.get("home_faq")
    if not k:
        return ""
    items = "".join(f'<dt>{q["q"]}</dt><dd>{fill(q["a"], site)}</dd>' for q in k["items"])
    return f"""<section class="section alt" id="faq">
  <div class="wrap">
    <p class="eyebrow reveal">{k["eyebrow"]}</p>
    <h2 class="reveal">{k["title"]}</h2>
    <dl class="faq reveal">{items}</dl>
  </div>
</section>

"""


PRESS = {"en": "press", "es": "prensa"}
PRESS_SHOTS = ["overview", "intellisense-complete", "debug", "excel", "assistant", "github-clone"]
PRESS_ICONS = ["jplus2-icon-light-1024.png", "jplus2-icon-dark-1024.png"]


def _plain(html, site, extra=None):
    """A snippet of the content as plain text, for the README inside the press kit."""
    text = fill(html, site).replace("<br>", "\n")
    for k, v in (extra or {}).items():
        text = text.replace(k, v)
    return re.sub(r"\s+\n", "\n", re.sub(r"<[^>]+>", "", text)).replace("&amp;", "&")


def press_readme(site, tt):
    out = ["jplus2 press kit", "=" * 16, "", "Contents: icon/ (PNG, 1024 px, light and dark), screenshots/ (JPG, 1500 px wide, light and dark), this file.",
           "Updated: " + tt["en"]["press"]["updated"], ""]
    for lang, name in (("en", "ENGLISH"), ("es", "ESPAÑOL")):
        k = tt[lang]["press"]
        out += ["", name, "-" * len(name), "", k["facts_title"].upper()]
        out += [f"- {a}: " + _plain(b, site).replace("\n", " / ") for a, b in k["facts"]]
        out += ["", k["boiler_title"].upper()]
        for b in k["boilers"]:
            out += ["", b["label"] + ":", _plain(b["text"], site)]
        out += ["", k["brand_title"].upper()] + ["- " + _plain(x, site) for x in k["brand"]]
        out += ["", k["know_title"].upper()] + ["- " + _plain(x, site) for x in k["know"]]
    return "\n".join(out) + "\n"


def press_zip(site, tt):
    """press/jplus2-press-kit.zip. Fixed timestamps make the bytes depend only on the contents."""
    import io, zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        def add(name, data):
            zi = zipfile.ZipInfo("jplus2-press-kit/" + name, (2026, 11, 16, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, data)
        for n in PRESS_ICONS:
            add(f"icon/{n}", (ROOT / "assets" / "press" / n).read_bytes())
        for n in PRESS_SHOTS:
            for ap in ("light", "dark"):
                add(f"screenshots/{n}-{ap}.jpg", (ROOT / "assets" / "img" / f"{n}-{ap}.jpg").read_bytes())
        add("README.txt", press_readme(site, tt).encode("utf-8"))
    return buf.getvalue()


def press_page(site, t, lang, zipsize):
    """The press kit: facts, text to copy, downloads, screenshots and contact."""
    k = t["press"]
    root = "" if lang == LANGS[0] else "../"
    ex = {"{zipsize}": zipsize}
    facts = "".join(f'<tr><th scope="row">{a}</th><td>{fill(b, site)}</td></tr>' for a, b in k["facts"])
    boil = ""
    for n, b in enumerate(k["boilers"]):
        boil += (f'<div class="copyblock"><h3>{b["label"]}</h3><p id="bp{n}">{fill(b["text"], site)}</p>'
                 f'<button type="button" class="btn btn-ghost btn-small" data-copy="bp{n}" data-label="{escape(k["copy"])}" data-done="{escape(k["copied"])}">{k["copy"]}</button></div>')
    shots = ""
    for sh in k["shots"]:
        w, h = image_size(sh["id"])
        shots += (f'<figure class="pshot"><a href="{root}img/{sh["id"]}-light.jpg">{picture(root, sh["id"], sh["caption"], w, h)}</a>'
                  f'<figcaption>{sh["caption"]}<br><a href="{root}img/{sh["id"]}-light.jpg">{k["light"]}</a> · <a href="{root}img/{sh["id"]}-dark.jpg">{k["dark"]}</a></figcaption></figure>')
    dl = download_link(site, root)
    targets = {"editions": "index.html#editions", "support": "support.html", "privacy": "privacy.html"}
    links = "".join(f'<li><a href="{targets[key]}">{label}</a></li>' for label, key in k["links"] if targets.get(key))
    body = f"""<article class="doc wrap gpage press">
<nav class="crumbs" aria-label="{escape(t["guide_ui"]["crumbs"])}"><a href="index.html">{site["app_name"]}</a> <span aria-hidden="true">›</span> <span>{k["short"]}</span></nav>
<h1>{k["h1"]}</h1>
<p class="fine">{t["guide_ui"]["updated"]}: <time datetime="{k["updated"]}">{k["updated"]}</time></p>
<p class="lead">{k["lead"]}</p>
<h2>{k["facts_title"]}</h2>
<div class="guide-table-wrap"><table class="facts-table"><tbody>{facts}</tbody></table></div>
<h2>{k["boiler_title"]}</h2>
{boil}
<h2>{k["assets_title"]}</h2>
<aside class="gcta"><p><a class="btn btn-large" href="{root}press/jplus2-press-kit.zip" download>{k["zip_label"].replace("{zipsize}", zipsize)}</a></p><p class="note">{k["zip_text"]}</p>
<ul class="icons"><li><a href="{root}press/{PRESS_ICONS[0]}" download>{k["icon_light"]}</a></li><li><a href="{root}press/{PRESS_ICONS[1]}" download>{k["icon_dark"]}</a></li></ul></aside>
<h2>{k["shots_title"]}</h2>
<p>{k["shots_note"]}</p>
<div class="pshots">{shots}</div>
<h2>{k["brand_title"]}</h2>
<ul>{"".join(f"<li>{x}</li>" for x in k["brand"])}</ul>
<h2>{k["know_title"]}</h2>
<ul>{"".join(f"<li>{x}</li>" for x in k["know"])}</ul>
<h2>{k["contact_title"]}</h2>
<p>{fill(k["contact_text"], site)}</p>
<h2>{k["links_title"]}</h2>
<ul class="related">{links}</ul>
</article>
<script>(function(){{document.querySelectorAll("[data-copy]").forEach(function(b){{b.addEventListener("click",function(){{
var el=document.getElementById(b.dataset.copy),text=el.textContent.trim();
function done(){{b.textContent=b.dataset.done;setTimeout(function(){{b.textContent=b.dataset.label}},1800)}}
function fallback(){{var r=document.createRange();r.selectNodeContents(el);var s=getSelection();s.removeAllRanges();s.addRange(r);try{{document.execCommand("copy");done()}}catch(e){{}}}}
if(navigator.clipboard&&navigator.clipboard.writeText){{navigator.clipboard.writeText(text).then(done,fallback)}}else{{fallback()}}}})}})}})();</script>
"""
    return layout(site, t, lang, "press", k["meta_title"], k["meta_description"], body, crumb=k["short"],
                  guide={"file": f"{PRESS[lang]}.html", "pairs": dict(PRESS)})


def eu_note(site, t):
    """Shown next to the store buttons while the apps cannot be sold in the EU. Switch off with "eu_notice" in site.json."""
    return f'<p class="note eu-note">{t["eu_notice"]}</p>' if site.get("eu_notice") else ""


def store_button(site, label, label_soon, cls):
    """The Mac App Store button: a link once app_store_url is set, otherwise a quiet "coming soon" label."""
    url = site.get("app_store_url", "")
    if url:
        return f'<a class="{cls}" href="{escape(url)}" rel="noopener" data-goatcounter-click="appstore-button" data-goatcounter-title="Mac App Store button">{label}</a>'
    return f'<span class="btn btn-soon">{label_soon}</span>'


def decider_html(site, t, root):
    """"Lite or Full?": three questions, answered in the browser (assets/js/decider.js). Lite is a valid answer."""
    k = t["decider"]
    live = bool(site.get("app_store_url"))
    dl = download_link(site, root)
    qs = ""
    for i, q in enumerate(k["qs"]):
        opts = "".join(
            f'<label class="dc-opt"><input type="radio" name="dc{i}" value="{j}" data-full="{o["f"]}"'
            + (f' data-why="{escape(o["why"], quote=True)}"' if o.get("why") else "") + f'><span>{o["t"]}</span></label>'
            for j, o in enumerate(q["o"]))
        qs += f'<fieldset class="dc-q"><legend>{q["q"]}</legend>{opts}</fieldset>\n'
    lite_cta = (f'<a class="btn" href="{root}{dl}" data-goatcounter-click="decider-lite" data-goatcounter-title="Decider: Lite download">{k["cta_lite"]}</a>' if dl else "")
    full_cta = (f'<a class="btn" href="{escape(site["app_store_url"])}" rel="noopener" data-goatcounter-click="decider-appstore" data-goatcounter-title="Decider: Mac App Store">{k["cta_full_live"]}</a>'
                if live else f'<a class="btn" href="#waitlist" data-goatcounter-click="decider-waitlist" data-goatcounter-title="Decider: waitlist">{k["cta_full_soon"]}</a>')
    return f'''<div class="decider reveal" id="decider" data-need="{escape(k["need"], quote=True)}">
<h3>{k["title"]}</h3><p>{k["text"]}</p>
{qs}<p class="pg-status" id="dc-status" role="status" aria-live="polite"></p>
<div id="dc-lite" class="dc-res" hidden><h4>{k["lite"]}</h4><p>{k["lite_text"]}</p><p>{lite_cta}</p></div>
<div id="dc-full" class="dc-res" hidden><h4>{k["full"]}</h4><p>{k["full_text"]}</p><ul id="dc-why"></ul><p>{full_cta}</p>{eu_note(site, t)}</div>
<p><button type="button" class="btn btn-ghost" id="dc-reset" hidden>{k["again"]}</button></p>
</div>
<script src="{root}js/decider.js" defer></script>'''


def device_card(d, li, url="", price="", device="iphone"):
    if url and d.get("button"):
        tag = d["tag_live"]
        btn = (f'<a class="btn" href="{escape(url)}" rel="noopener" data-goatcounter-click="appstore-{device}" '
               f'data-goatcounter-title="{device} App Store button">{d["button"].replace("{iphone_price}", "$" + price).replace("{ipad_price}", "$" + price)}</a>')
    else:
        tag = d["tag"]
        btn = f'<span class="btn btn-soon">{d["button_soon"]}</span>'
    return (f'<article class="edition reveal"><p class="tag">{tag}</p><h3>{d["name"]}</h3><p>{d["text"]}</p>'
            f'<ul>{li(d["items"])}</ul><div class="actions">{btn}</div></article>')


def windows_card(w, site):
    url = site.get("windows_store_url", "")
    btn = (f'<a class="btn btn-ghost" href="{escape(url)}" rel="noopener" data-goatcounter-click="msstore" '
           f'data-goatcounter-title="Microsoft Store button">{fill(w["button"], site)}</a>'
           if url else f'<span class="btn btn-soon">{w["soon"]}</span>')
    return (f'<article class="edition reveal"><p class="tag">{w["tag"]}</p><h3>{w["name"]}</h3><p>{w["text"]}</p>'
            f'<div class="actions">{btn}</div></article>')


def editions_html(site, t, root, lang):
    e = t["editions"]
    lite, full = e["lite"], e["full"]
    download = download_link(site, root)
    li = lambda items: "".join(f"<li>{x}</li>" for x in items)
    lite_btn = f'<p class="note">{lite["hint"]}</p>' if download else f'<span class="btn btn-soon">{t["soon"]["soon"]}</span>'
    full_btn = store_button(site, full["button"], full["button_soon"], "btn btn-ghost")
    rows = ""
    for name, a, b in (r for r in e["rows"] if not (r[1] == "yes" and r[2] == "yes")):
        mark = lambda v: (f'<span class="yes" role="img" aria-label="{escape(e["yes"])}">&#10003;</span>' if v == "yes"
                          else f'<span class="no" role="img" aria-label="{escape(e["no"])}">&mdash;</span>')
        rows += f'<tr><th scope="row">{name}</th><td>{mark(a)}</td><td>{mark(b)}</td></tr>\n'
    return f"""</section>

<section class="section" id="editions">
  <div class="wrap">
    <p class="eyebrow reveal">{e["eyebrow"]}</p>
    <h2 class="reveal">{e["title"]}</h2>
    <p class="lead reveal">{e["text"]}</p>
    <div class="editions">
      <article class="edition reveal">
        <p class="tag">{lite["tag"]}</p>
        <h3>{lite["name"]}</h3>
        <p>{lite["text"]}</p>
        <ul>{li(lite["items"])}</ul>
        <div class="actions">{lite_btn}</div>
      </article>
      <article class="edition full reveal">
        <p class="tag">{fill(full["tag"], site)}</p>
        <h3>{full["name"]}</h3>
        <p>{full["text"]}</p>
        {"<ul>" + li(full["items"]) + "</ul>" if full["items"] else ""}
        <div class="actions">{full_btn}</div>
      </article>
      {device_card(e["iphone"], li, site.get("iphone_store_url", ""), site.get("iphone_price", ""))}
      {device_card(e["ipad"], li, site.get("ipad_store_url", ""), site.get("ipad_price", ""), "ipad")}
      {windows_card(e["windows"], site)}
    </div>
    {eu_note(site, t)}
    <p class="note reveal">{fill(e["price_note"], site)}</p>
    {decider_html(site, t, root)}
    <h3 class="table-title reveal">{e["table_title"]}</h3>
    <div class="table-wrap reveal">
      <table class="compare">
        <thead><tr><th scope="col">{e["head"][0]}</th><th scope="col">{e["head"][1]}</th><th scope="col">{e["head"][2]}</th></tr></thead>
        <tbody>
{rows}        </tbody>
      </table>
    </div>
    <p class="note reveal">{e["note"]}</p>
    {waitlist_form(site, t, lang, "waitlist-full") if not site.get("app_store_url") else ""}
  </div>
"""


def ipad_html(site, t, root):
    p = t["ipad"]
    iphone_url = site.get("iphone_store_url", "")
    iw, ih = image_size("ipad")
    tiles = "".join(f'      <article class="tile reveal"><h3>{it["title"]}</h3><p>{it["text"]}</p></article>\n' for it in p["items"])
    return f"""</section>

<section class="section alt" id="ipad">
  <div class="wrap">
    <p class="eyebrow reveal">{p["eyebrow"]}</p>
    <h2 class="reveal">{p["title"]}</h2>
    <p class="lead reveal">{p["text"]}</p>
    <p class="reveal"><span class="soon-badge">{p["badge_live"] if iphone_url and p.get("badge_live") else p["badge"]}</span></p>
    <p class="note reveal">{p["badge_note_live"] if iphone_url and p.get("badge_note_live") else p["badge_note"]}</p>
    {('<p class="actions reveal"><a class="btn" href="' + escape(iphone_url) + '" rel="noopener" data-goatcounter-click="appstore-iphone-section" data-goatcounter-title="iPhone App Store (section)">' + p["button_live"].replace("{iphone_price}", "$" + site.get("iphone_price", "")) + '</a></p>') if iphone_url and p.get("button_live") else ""}
    {('<p class="actions reveal"><a class="btn" href="' + escape(site.get("ipad_store_url", "")) + '" rel="noopener" data-goatcounter-click="appstore-ipad-section" data-goatcounter-title="iPad App Store (section)">' + p["button_live_ipad"].replace("{ipad_price}", "$" + site.get("ipad_price", "")) + '</a></p>') if site.get("ipad_store_url") and p.get("button_live_ipad") else ""}
    {eu_note(site, t) if iphone_url else ""}
    <div class="ipad-shot reveal">{picture(root, "ipad", p["image_alt"], iw, ih)}</div>
    <div class="phone-shot reveal">{picture_jpg(root, "iphone", p["image_alt_phone"], *image_size("iphone"))}</div>
    <div class="tiles">
{tiles}    </div>
    <p class="note reveal">{p["note"]}</p>
  </div>
"""


def agent_html(t):
    a = t["agent"]
    ul = lambda items: "<ul>" + "".join(f"<li>{x}</li>" for x in items) + "</ul>"
    cards = "".join(f'      <article class="tile reveal"><h3>{h}</h3>{ul(items)}</article>\n'
                    for h, items in ((a["cursor_title"], a["cursor"]), (a["windsurf_title"], a["windsurf"]),
                                     (a["diff_title"], a["diff"])))
    return f"""<section class="section" id="agent">
  <div class="wrap">
    <p class="eyebrow reveal">{a["eyebrow"]} <span class="chip chip-full">{a["chip"]}</span></p>
    <h2 class="reveal">{a["title"]}</h2>
    <p class="lead reveal">{a["text"]}</p>
    <div class="tiles agent-tiles">
{cards}    </div>
    <p class="reveal"><a class="btn btn-ghost" href="{a["more_slug"]}.html">{a["more"]} ›</a></p>
    <p class="note reveal"><strong>{a["lite"]}</strong></p>
    <p class="note reveal">{a["source"]}</p>
  </div>
</section>

"""


def compare_html(site, t):
    c = t["compare"]
    def cell(v):
        if v == "y":
            return f'<td class="ty"><span class="cy" aria-hidden="true">✓</span><span class="sr">{escape(c["yes"])}</span></td>'
        return f'<td class="tn"><span class="cn" aria-hidden="true">✗</span><span class="sr">{escape(c["no"])}</span></td>'
    me = ' class="me"'
    head = "".join(f'<th scope="col"{me if i == 0 else ""}>{escape(n)}</th>' for i, n in enumerate(c["names"]))
    body = "".join(f'<tr><th scope="row">{escape(r[0])}</th>' + "".join(cell(v) for v in r[1]) + "</tr>\n" for r in c["rows"])
    src = "".join(f"<li><strong>{escape(a)}:</strong> {escape(b)}</li>" for a, b in c["sources"])
    cards = ""
    for r in c["rows"]:
        n_other = sum(1 for v in r[1][1:] if v == "y")
        items = "".join(
            f'<li class="{"me " if i == 0 else ""}{"ty" if v == "y" else "tn"}"><span>{escape(c["names"][i])}</span>'
            + (f'<b class="cy" aria-hidden="true">✓</b><span class="sr">{escape(c["yes"])}</span>' if v == "y"
               else f'<b class="cn" aria-hidden="true">✗</b><span class="sr">{escape(c["no"])}</span>') + "</li>"
            for i, v in enumerate(r[1]))
        cards += (f'<details class="cmp-card"><summary><span class="cmp-q">{escape(r[0])}</span>'
                  f'<span class="cmp-n">{escape(c["card_count"].format(n=n_other, total=len(r[1]) - 1))}</span></summary>'
                  f'<ul>{items}</ul></details>\n')
    return f"""</section>

<section class="section" id="compare">
  <div class="wrap">
    <div class="cmp-head">
    <p class="eyebrow reveal">{c["eyebrow"]}</p>
    <h2 class="reveal">{c["title"]}</h2>
    <p class="cmp-lead reveal">{c["text"]}</p>
    </div>
    <div class="cmp-wrap" tabindex="0" role="region" aria-label="{escape(c["title"])}">
      <table class="cmp">
        <thead><tr><th scope="col"></th>{head}</tr></thead>
        <tbody>
{body}        </tbody>
      </table>
    </div>
    <div class="cmp-cards">
{cards}    </div>
    <p><a class="btn btn-ghost" href="{t["agent"]["more_slug"]}.html">{c["more"]} ›</a></p>
    <h3 class="cmp-src-title">{c["sources_title"]}</h3>
    <ul class="cmp-src">{src}</ul>
    <p class="note">{fill(c["note"], site)}</p>
  </div>
"""


def demo_html(t, root):
    """A loop of real screenshots under the hero: one window, the assistant, SQL, Excel. The script rotates it; without
    the script the first screenshot is simply shown."""
    d = t["demo"]
    frames = dots = ""
    for i, (fid, title, text) in enumerate(d["frames"]):
        hid = "" if i == 0 else ' aria-hidden="true"'
        alt = d["alt"].format(t=title)
        if fid == "agent":   # a real recording of the app: animated WebP (still image for people who prefer less motion)
            pic = (f'<picture><source srcset="{root}img/agent-dark-still.jpg" media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)">'
                   f'<source srcset="{root}img/agent-light-still.jpg" media="(prefers-reduced-motion: reduce)">'
                   f'<source srcset="{root}img/agent-dark.webp" type="image/webp" media="(prefers-color-scheme: dark)">'
                   f'<img class="shot" src="{root}img/agent-light.webp" alt="{escape(alt)}" width="1100" height="734" fetchpriority="high"></picture>')
            extra = ' data-dur="19000" data-anim="1"'
        else:
            w, h = image_size(fid)
            pic, extra = picture(root, fid, alt, w, h, lazy=True), ""
        frames += (f'<figure class="demo-frame{" on" if i == 0 else ""}" data-title="{escape(title)}" data-text="{escape(text)}"{extra}'
                   f'{hid}>{pic}</figure>')
        dots += (f'<button type="button" class="demo-dot{" on" if i == 0 else ""}" aria-label="{escape(d["go"].format(t=title))}"'
                 f' aria-pressed="{"true" if i == 0 else "false"}"></button>')
    t0, x0 = d["frames"][0][1], d["frames"][0][2]
    return f"""<div class="hero-shot demo" role="group" aria-roledescription="carousel" aria-label="{escape(d["label"])}" data-pause="{escape(d["pause"])}" data-play="{escape(d["play"])}">
    <div class="demo-stage">{frames}</div>
    <div class="demo-bar">
      <div class="demo-cap"><strong class="demo-title">{t0}</strong><span class="demo-text">{x0}</span></div>
      <div class="demo-ctl"><button type="button" class="demo-pp" aria-label="{escape(d["pause"])}"><span aria-hidden="true">❚❚</span></button>{dots}</div>
    </div>
  </div>"""


def video_html(t, root):
    """The YouTube video of this language. Only a local poster is shown; js/main.js puts the YouTube player in its place
    when the visitor presses play, so nothing is requested from YouTube before that. Without the script it is a link."""
    v = t["video"]
    url = f'https://www.youtube.com/watch?v={v["id"]}'
    w, h = image_size("excel")
    return f"""<section class="section video" id="video">
  <div class="wrap">
    <p class="eyebrow reveal">{v["eyebrow"]}</p>
    <h2 class="reveal">{v["title"]}</h2>
    <p class="lead reveal">{v["text"]}</p>
    <div class="video-box reveal">
      <a class="video-play" href="{url}" rel="noopener" data-video="{v["id"]}" data-title="{escape(v["name"])}" aria-label="{escape(v["play"] + ": " + v["name"])}" data-goatcounter-click="home-video" data-goatcounter-title="Home: video">{picture(root, "excel", "", w, h)}<span class="video-btn" aria-hidden="true"></span></a>
    </div>
    <p class="note reveal">{v["note"]} <a href="{url}" rel="noopener">{v["watch"]} ›</a></p>
  </div>
</section>
"""


def home(site, t, lang):
    root = "" if lang == LANGS[0] else "../"
    download = download_link(site, root)
    h, w, fe, c, soon = t["hero"], t["why"], t["features"], t["cta"], t["soon"]
    notify = f'mailto:{site["contact_email"]}?subject={quote(soon["notify_subject"])}'
    live = bool(site.get("app_store_url"))
    store = (f'<a class="btn" href="{escape(site["app_store_url"])}" rel="noopener" data-goatcounter-click="hero-appstore" data-goatcounter-title="Hero: Mac App Store">{h["app_store"]}</a>'
             if live else f'<a class="btn btn-ghost" href="#waitlist" data-goatcounter-click="hero-waitlist" data-goatcounter-title="Hero: waitlist">{h["secondary"]}</a>')
    lite_cls = "btn btn-ghost" if live else "btn"
    ow, oh = image_size("overview")
    hero_actions = f'<div class="actions reveal">{store}</div>' if live else ""   # download lives in the top bar; the hero only shows the App Store button once it exists
    out = f"""<section class="hero">
  <div class="wrap">
    {icon_img(root, 128, "hero-icon reveal", site["app_name"])}
    <p class="eyebrow reveal">{fill(h["eyebrow"], site)}</p>
    <h1 class="reveal">{h["title"]}</h1>
    <p class="tagline reveal">{h["tagline"]}</p>
    <p class="note reveal"><a href="#editions">{h["windows"]}</a></p>
    <p class="lead reveal">{h["text"]}</p>
    {hero_actions}
    {eu_note(site, t) if live else ""}
  </div>
  {demo_html(t, root)}
  <div class="wrap">
    <div class="pillars">{"".join(f'<div class="pillar reveal"><p class="pillar-title">{x[0]}</p><p>{x[1]}</p></div>' for x in h["pillars"])}</div>
    <p class="note reveal">{h["pill_note"]}</p>
  </div>
</section>

<section class="stats" aria-label="{site["app_name"]}">
  <div class="wrap stats-grid">
"""
    for s in t["stats"]:
        out += f'    <div class="stat reveal"><strong>{escape(fill(s["value"], site))}</strong><span>{s["label"]}</span></div>\n'
    out += f"""  </div>
</section>

{video_html(t, root)}
<section class="section" id="features">
  <div class="wrap">
    <p class="eyebrow reveal">{fe["eyebrow"]}</p>
    <h2 class="reveal">{fe["title"]}</h2>
  </div>
"""
    tabs = "".join(f'<a class="ftab" role="tab" id="tab-{it["id"]}" href="#{it["id"]}" aria-controls="{it["id"]}"'
                   f' aria-selected="{"true" if i == 0 else "false"}">{it["eyebrow"]}'
                   f'</a>' for i, it in enumerate(fe["items"]))
    out += f"""  <div class="wrap">
    <p class="lead reveal ftabs-pick">{fe["pick"]}</p>
    <nav class="ftabs reveal" role="tablist" aria-label="{escape(fe["title"])}">{tabs}</nav>
  </div>
  <div class="fpanels">
"""
    for i, it in enumerate(fe["items"]):
        iw, ih = image_size(it["image"])
        bullets = "".join(f"<li>{b}</li>" for b in it["bullets"])
        cls = "feature" + (" dialog" if it.get("dialog") else "")
        out += f"""  <article class="{cls}" id="{it["id"]}" role="tabpanel" aria-labelledby="tab-{it["id"]}">
    <div class="feature-text">
      <p class="eyebrow">{it["eyebrow"]} {chip(t, it.get("edition", "both"))}</p>
      <h3>{it["title"]}</h3>
      <p>{it["text"]}</p>
      <ul>{bullets}</ul>
    </div>
    <div class="feature-shot">{picture(root, it["image"], it["alt"], iw, ih)}</div>
  </article>
"""
    out += "  </div>\n"
    out += compare_html(site, t)
    out += editions_html(site, t, root, lang)
    out += ipad_html(site, t, root)
    out += f"""</section>

{guides_home(site, t, lang)}{faq_home(site, t)}<section class="section cta" id="download">
  <div class="wrap">
    {icon_img(root, 96, "cta-icon reveal", lazy=True)}
    <h2 class="reveal">{c["title"]}</h2>
    <p class="lead reveal">{c["text"] if download else fill(soon["cta_text"], site)}</p>
    {"" if download else f'<div class="actions reveal"><a class="btn btn-large" href="{notify}">{soon["notify"]}</a></div>'}
    {f'<p class="note reveal">{soon["note_soon"]}</p>' if not download else ""}
    <div class="actions reveal">{store_button(site, c["store"], c["store_soon"], "btn btn-ghost")}</div>
    {eu_note(site, t)}
  </div>
</section>
"""
    return layout(site, t, lang, "home", t["meta"]["title"], fill(t["meta"]["description"], site), out)


def article(site, t, lang, page):
    p = t[f"{page}_page"]
    body = f'<article class="doc wrap">\n<h1>{p["title"]}</h1>\n'
    if p.get("updated"):
        body += f'<p class="fine">{p["updated"]}</p>\n'
    body += f'<p class="lead">{p["intro"]}</p>\n'
    counting = bool(site.get("goatcounter_code", "").strip())
    for s in p["sections"]:
        text = s["body"]
        if counting and p.get("site_plain") and p["site_plain"] in text:
            text = text.replace(p["site_plain"], p["site_counted"])
        if email_gate(site) and p.get("site_plain") and p["site_plain"] in s["body"] and p.get("email_note"):
            text = re.sub(r"</p>\s*$", " " + p["email_note"] + "</p>", text.rstrip())
        body += f'<h2>{s["title"]}</h2>\n{fill(text, site)}\n'
    body += "</article>\n"
    return layout(site, t, lang, page, p.get("meta_title") or f'{site["app_name"]} — {p["title"]}', p["description"], body, crumb=p["title"])


def minify_css(css):
    """Conservative CSS minifier: drops comments and spaces around braces, semicolons, commas and colons; strings stay untouched."""
    parts = re.split(r"""((["'])(?:\\.|(?!\2).)*\2)""", css)
    out = []
    for i in range(0, len(parts), 3):
        chunk = re.sub(r"/\*.*?\*/", "", parts[i], flags=re.S)
        chunk = re.sub(r"\s+", " ", chunk)
        chunk = re.sub(r" ?([{};,>]) ?", r"\1", chunk)
        chunk = re.sub(r": ", ":", chunk)
        chunk = chunk.replace(";}", "}")
        out.append(chunk)
        if i + 1 < len(parts):
            out.append(parts[i + 1])
    return "".join(out).strip()


def minify_js(js):
    """Drops whole-line comments and indentation; everything else is left as written."""
    return "\n".join(l.strip() for l in js.split("\n") if l.strip() and not l.strip().startswith("//"))


LITE_SUPPORT = {
    "en": {
        "dir": "", "other": "es/lite-support/", "name": "Support", "lang_name": "Español", "privacy": "Privacy Policy", "contact": "Contact",
        "title": "jplus2 Lite Support", "desc": "Help for jplus2 Lite, the free code editor for Mac: how to get in touch, opening and saving files, restoring your session and keyboard shortcuts.",
        "intro": "jplus2 Lite is a free, native code editor for Mac. It has no accounts and collects no data: it does not send your files, your code or how you use the app to anyone.",
        "contact_h": "Contact", "contact_p": 'Write to <a href="mailto:{email}?subject=jplus2%20Lite">{email}</a>. Please say your macOS version and the version of jplus2 Lite (jplus2 ▸ About jplus2).',
        "faq_h": "Quick answers",
        "faq": [
            ("How do I open and save files?", "Use File ▸ Open (⌘O) to open a file or a folder, and File ▸ Save (⌘S) to save. You can also drag a file onto the window or the Dock icon. Files stay where you keep them: jplus2 does not upload them."),
            ("How do I get my tabs back after quitting?", "jplus2 reopens your previous session when it starts, including text you had not saved. The list of files and the unsaved text are kept in the app's own private folder on your Mac, and are never sent anywhere."),
            ("Which keyboard shortcuts are worth knowing?", "⌘P (Go to Anything) finds a file from a few of its letters. ⇧⌘P opens the Command Palette, which runs any menu command by name and shows its shortcut."),
        ],
        "full_h": "Looking for more?", "full_p": 'The full version adds running and debugging code, SQL, GitHub and the AI assistant. <a href="https://apps.apple.com/app/id6834867299" rel="noopener">jplus2 on the Mac App Store</a>.',
        "fine": "Mac and macOS are trademarks of Apple Inc.",
    },
    "es": {
        "dir": "es/", "other": "lite-support/", "name": "Soporte", "lang_name": "English", "privacy": "Política de privacidad", "contact": "Contacto",
        "title": "Soporte de jplus2 Lite", "desc": "Ayuda para jplus2 Lite, el editor de código gratuito para Mac: cómo contactar, abrir y guardar archivos, restaurar la sesión y atajos de teclado.",
        "intro": "jplus2 Lite es un editor de código nativo para Mac, gratuito. No tiene cuentas ni recopila datos: no envía a nadie tus archivos, tu código ni cómo usas la app.",
        "contact_h": "Contacto", "contact_p": 'Escribe a <a href="mailto:{email}?subject=jplus2%20Lite">{email}</a>. Indica tu versión de macOS y la de jplus2 Lite (jplus2 ▸ Acerca de jplus2).',
        "faq_h": "Respuestas rápidas",
        "faq": [
            ("¿Cómo abro y guardo archivos?", "Usa Archivo ▸ Abrir (⌘O) para abrir un archivo o una carpeta y Archivo ▸ Guardar (⌘S) para guardar. También puedes arrastrar un archivo a la ventana o al icono del Dock. Los archivos se quedan donde los guardas: jplus2 no los sube."),
            ("¿Cómo recupero mis pestañas al volver a abrir la app?", "jplus2 reabre tu sesión anterior al iniciarse, incluido el texto que no habías guardado. La lista de archivos y el texto sin guardar se conservan en la carpeta privada de la app en tu Mac y no se envían a ningún sitio."),
            ("¿Qué atajos de teclado conviene conocer?", "⌘P (Ir a cualquier cosa) encuentra un archivo con unas pocas de sus letras. ⇧⌘P abre la Paleta de comandos, que ejecuta cualquier comando de menú por su nombre y muestra su atajo."),
        ],
        "full_h": "¿Buscas más?", "full_p": 'La versión completa añade ejecutar y depurar código, SQL, GitHub y el asistente de IA. <a href="https://apps.apple.com/app/id6834867299" rel="noopener">jplus2 en la Mac App Store</a>.',
        "fine": "Mac y macOS son marcas de Apple Inc.",
    },
}


def lite_support_page(site, lang):
    """A clean support page for the Lite store listing: its own minimal header and footer, with no donation,
    Microsoft Store or download links. Served at /lite-support/ and /es/lite-support/."""
    k = LITE_SUPPORT[lang]
    root = "../" if lang == "en" else "../../"
    base = site.get("base_url", "").rstrip("/")
    other = [l for l in LITE_SUPPORT if l != lang][0]
    email = escape(site["contact_email"])
    faq = "".join(f"<dt>{escape(q)}</dt><dd>{a}</dd>" for q, a in k["faq"])
    canon = f'{base}/{k["dir"]}lite-support/' if base else ""
    alt = "".join(f'<link rel="alternate" hreflang="{l}" href="{base}/{LITE_SUPPORT[l]["dir"]}lite-support/">' for l in LITE_SUPPORT) if base else ""
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(k["title"])} | {escape(site["app_name"])}</title>
<meta name="description" content="{escape(k["desc"])}">
<meta name="color-scheme" content="light dark">
<meta name="theme-color" content="#ffffff" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#000000" media="(prefers-color-scheme: dark)">
{f'<link rel="canonical" href="{canon}">' if canon else ""}{alt}
<link rel="icon" type="image/png" href="{root}img/favicon.png">
<link rel="apple-touch-icon" href="{root}img/apple-touch-icon.png">
<link rel="stylesheet" href="{root}css/styles.css">
</head>
<body class="page-support">
<header class="nav" id="nav">
  <div class="nav-in">
    <span class="brand">{icon_img(root, 28, "brand-icon")}<span>{site["app_name"]} Lite</span></span>
    <div class="nav-end"><div class="lang-toggle" role="group"><span class="on" aria-current="true">{lang.upper()}</span><a href="{root}{LITE_SUPPORT[other]["dir"]}lite-support/" lang="{other}" hreflang="{other}" title="{LITE_SUPPORT[other]["lang_name"]}">{other.upper()}</a></div></div>
  </div>
</header>
<main id="top">
<article class="doc wrap">
<h1>{escape(k["title"])}</h1>
<p class="lead">{k["intro"]}</p>
<h2>{k["contact_h"]}</h2>
<p>{k["contact_p"].format(email=email)}</p>
<h2>{k["faq_h"]}</h2>
<dl class="faq">{faq}</dl>
<h2>{k["full_h"]}</h2>
<p>{k["full_p"]}</p>
</article>
</main>
<footer class="footer">
  <div class="wrap">
    <div class="footer-top">
      <span class="brand">{icon_img(root, 28, "brand-icon")}<span>{site["app_name"]} Lite</span></span>
      <nav class="footer-links" aria-label="Footer">
        <a href="{root}{'es/' if lang == 'es' else ''}privacy.html">{k["privacy"]}</a>
        <a href="mailto:{email}?subject=jplus2%20Lite">{k["contact"]}</a>
      </nav>
    </div>
    <p class="fine">© {site["year"]} {escape(site["author"])}. {k["fine"]}</p>
  </div>
</footer>
{visit_counter(site)}</body>
</html>
"""


def build():
    site = load("site.json")
    # public/ is updated in place (only what changed is written), which is kinder to iCloud and to Git
    written = set()

    def put(path, data):
        written.add(path)
        if path.suffix == ".html":
            data = _ext_links(data.decode("utf-8")).encode("utf-8")
        if not path.exists() or path.read_bytes() != data:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    for src in (ROOT / "assets").rglob("*"):
        if src.is_file() and src.name != ".DS_Store":
            data = src.read_bytes()
            if "vendor" in src.relative_to(ROOT / "assets").parts:
                pass                                   # third-party files are served exactly as they are
            elif src.suffix == ".css":
                data = minify_css(data.decode("utf-8")).encode("utf-8")
            elif src.suffix == ".js":
                data = minify_js(data.decode("utf-8")).encode("utf-8")
            put(OUT / src.relative_to(ROOT / "assets"), data)
    urls = []
    tt = {l: load(f"content/{l}.json") for l in LANGS}
    zbytes = press_zip(site, tt)
    zipsize = f"{len(zbytes) / 1048576:.1f} MB"
    put(OUT / "press" / "jplus2-press-kit.zip", zbytes)
    for lang in LANGS:
        t = load(f"content/{lang}.json")
        d = OUT / lang_dir(lang)
        put(d / "index.html", changelog.add(home(site, t, lang), lang).encode("utf-8"))
        for page in ("privacy", "support"):
            put(d / PAGES[page], article(site, t, lang, page).encode("utf-8"))
        if site.get("download_url"):
            put(d / PAGES["thanks"], thanks_page(site, t, lang).encode("utf-8"))
            if email_gate(site):
                put(d / PAGES["get"], get_page(site, t, lang).encode("utf-8"))
        urls += [f"{lang_dir(lang)}", f"{lang_dir(lang)}privacy.html", f"{lang_dir(lang)}support.html"]
        put(d / f"{PRESS[lang]}.html", press_page(site, t, lang, zipsize).encode("utf-8"))
        urls.append((f"{lang_dir(lang)}{PRESS[lang]}.html", t["press"]["updated"]))
        for g in GUIDES.get(lang, []):
            put(d / f'{g["slug"]}.html', guide_page(site, t, lang, g).encode("utf-8"))
            urls.append((f'{lang_dir(lang)}{g["slug"]}.html', g["updated"]))
    for lang in LITE_SUPPORT:
        put(OUT / LITE_SUPPORT[lang]["dir"] / "lite-support" / "index.html", lite_support_page(site, lang).encode("utf-8"))
        urls.append(f'{LITE_SUPPORT[lang]["dir"]}lite-support/')
    put(OUT / "404.html", not_found(site).encode("utf-8"))
    base = site.get("base_url", "").rstrip("/")
    if base:
        today = datetime.date.today().isoformat()
        items = "".join(f"<url><loc>{base}/{(u if isinstance(u, str) else u[0])}</loc><lastmod>{today if isinstance(u, str) else u[1]}</lastmod></url>\n" for u in urls)
        put(OUT / "sitemap.xml", f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{items}</urlset>\n'.encode("utf-8"))
        put(OUT / "robots.txt", f"User-agent: *\nAllow: /\nDisallow: /thanks.html\nDisallow: /es/thanks.html\nDisallow: /get.html\nDisallow: /es/get.html\nSitemap: {base}/sitemap.xml\n".encode("utf-8"))
    for old in sorted(OUT.rglob("*"), reverse=True):      # whatever is no longer part of the site
        if old.is_file() and old not in written:
            old.unlink()
        elif old.is_dir() and not any(old.iterdir()):
            old.rmdir()
    target = OUT / site["download_url"]
    if site["download_url"] and not site["download_url"].startswith("http") and not target.exists():
        print(f"warning: the download {site['download_url']} is not in assets/")
    print(f"built {len(urls)} pages in {OUT}")


if __name__ == "__main__":
    build()
    if sys.argv[1:2] == ["serve"]:
        port = int(sys.argv[2]) if len(sys.argv) > 2 else 8080
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(OUT))
        print(f"preview at http://localhost:{port}  (Ctrl-C to stop)")
        http.server.ThreadingHTTPServer(("127.0.0.1", port), handler).serve_forever()
