#!/usr/bin/env python3
"""Build a T3 Code theme with per-project accents from a JSON config.

    t3theme.py CONFIG [OUT]

Reads CONFIG (see examples/config.example.json), writes the theme JSON to OUT
(default: $TMPDIR/<themeId>.json). publish.sh wraps this with `t3 theme set`.

Only the chat area of a project's threads is tinted: chat header, conversation,
composer and the inline thread-details bar. Sidebar, right panel and terminal
drawer keep the base look. Optional sidebar extras (MACHINES / PINNED / Working
frames) and the thread-details subheader are switched in `features`.
"""

import base64
import json
import os
import re
import subprocess
import sys
import tempfile

CSS_LIMIT = 100_000

def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*(max(0, min(255, int(round(c)))) for c in rgb))


def mix(a: str, b: str, t: float) -> str:
    ra, ga, ba = hex_to_rgb(a)
    rb, gb, bb = hex_to_rgb(b)
    return rgb_to_hex((ra + (rb - ra) * t, ga + (gb - ga) * t, ba + (bb - ba) * t))


def rel_lum(h: str) -> float:
    vals = []
    for c in hex_to_rgb(h):
        v = c / 255.0
        vals.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
    return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]


def contrast(a: str, b: str) -> float:
    la, lb = sorted([rel_lum(a), rel_lum(b)], reverse=True)
    return (la + 0.05) / (lb + 0.05)


def ensure_contrast(fg: str, bg: str, target: float, toward: str) -> str:
    if contrast(fg, bg) >= target:
        return fg
    lo, hi = 0.0, 1.0
    best = toward
    for _ in range(18):
        mid = (lo + hi) / 2
        cand = mix(fg, toward, mid)
        if contrast(cand, bg) >= target:
            best = cand
            hi = mid
        else:
            lo = mid
    return best


def svg_uri(svg: str) -> str:
    compact = re.sub(r"\s+", " ", svg.strip())
    compact = re.sub(r">\s+<", "><", compact)
    b64 = base64.b64encode(compact.encode("utf-8")).decode("ascii")
    return f'url("data:image/svg+xml;base64,{b64}")'


def tile_svg(bg: str, body: str, vb: str = "0 0 64 64", rx: int = 14) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}">'
        f'<rect width="64" height="64" rx="{rx}" fill="{bg}"/>'
        f"{body}</svg>"
    )


def pal(
    mode: str,
    bg: str,
    fg: str,
    pri: str,
    g1: str,
    g2: str,
    stripe: str,
    *,
    prifg: str | None = None,
    tb: str | None = None,
    grid: bool = False,
    wo: float | None = None,
) -> dict[str, str]:
    is_dark = mode == "dark"
    top = "#ffffff" if is_dark else "#000000"
    if prifg is None:
        prifg = "#111418" if rel_lum(pri) > 0.30 else "#ffffff"
    pri = ensure_contrast(pri, bg, 3.8, top if is_dark else "#000000")
    prifg = ensure_contrast(prifg, pri, 4.8, "#000000" if rel_lum(pri) > 0.30 else "#ffffff")
    if contrast(prifg, pri) < 4.6:
        pri = ensure_contrast(pri, prifg, 4.6, "#000000" if rel_lum(prifg) > 0.5 else "#ffffff")
    assert contrast(fg, bg) >= 10.0, f"{mode} fg/bg {contrast(fg,bg):.2f}"
    assert contrast(prifg, pri) >= 4.5, f"{mode} prifg/pri {contrast(prifg,pri):.2f}"

    d = {
        "--b": bg,
        "--f": fg,
        "--p": pri,
        "--pf": prifg,
        "--g1": g1,
        "--g2": g2,
        "--s": stripe,
    }
    if tb:
        d["--tb"] = tb
    if grid:
        gc = "rgb(143 176 255/.18)" if is_dark else "rgb(47 95 224/.18)"
        d["--hg"] = f"radial-gradient(circle,{gc} 1px,transparent 1px)"
        d["--hs"] = "16px 16px"
    if wo is not None:
        d["--wo"] = f"{wo:.2f}".rstrip("0").rstrip(".")
    return d


def resolve_path(value: str, base_dir: str) -> str:
    return os.path.normpath(os.path.join(base_dir, os.path.expanduser(value)))


def image_data_uri(value: str, base_dir: str) -> str:
    """Icon/image spec -> CSS url(data:...) value.

    Accepts: a CSS `url(...)` value, a `data:` URI, inline `<svg ...>` markup, or a
    path (relative to the config file) to an .svg/.png/.jpg/.webp file. Raster
    files are shrunk to 96px webp when `cwebp` is installed, to save CSS budget.
    """
    v = value.strip()
    if v.startswith("url("):
        return v
    if v.startswith("data:"):
        return f'url("{v}")'
    if v.startswith("<svg"):
        return svg_uri(v)
    path = resolve_path(v, base_dir)
    ext = os.path.splitext(path)[1].lower()
    if ext == ".svg":
        with open(path) as f:
            raw = f.read()
        raw = re.sub(r"<\?xml[^>]*>", "", raw)
        raw = re.sub(r'\s+(?:role|aria-label)="[^"]*"', "", raw)
        return svg_uri(raw)
    mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}[ext]
    data = None
    try:
        with tempfile.TemporaryDirectory() as td:
            tmp = os.path.join(td, "icon.webp")
            subprocess.run(["cwebp", "-quiet", "-q", "78", "-resize", "96", "96", path, "-o", tmp], check=True)
            with open(tmp, "rb") as f:
                data, mime = f.read(), "image/webp"
    except (OSError, subprocess.CalledProcessError):
        with open(path, "rb") as f:
            data = f.read()
    return f'url("data:{mime};base64,{base64.b64encode(data).decode("ascii")}")'


def monogram_icon(name: str, bg: str, fg: str) -> str:
    letter = (re.sub(r"[^A-Za-z0-9]", "", name.split("/")[-1]) or "?")[0].upper()
    return svg_uri(tile_svg(
        bg,
        f'<text x="32" y="43" text-anchor="middle" font-family="-apple-system,system-ui,sans-serif" '
        f'font-size="30" font-weight="700" fill="{fg}">{letter}</text>',
    ))


def backdrop_uri(icon_uri: str, o1: str, o2: str) -> str:
    """Wrap any icon in a 240x240 SVG with a diagonal fade mask (big faint watermark)."""
    m = re.match(r'url\("?(data:[^")]+)"?\)', icon_uri)
    href = m.group(1) if m else icon_uri
    svg = re.match(r"data:image/svg\+xml;base64,(.+)", href)
    if svg:
        # Inline SVG icons as nested <svg> instead of a second base64 layer (saves ~1/3 of the bytes)
        raw = base64.b64decode(svg.group(1)).decode("utf-8")
        body = re.sub(r"^<svg", '<svg x="8" y="8" width="224" height="224"', raw.strip(), count=1)
    else:
        body = f'<image href="{href}" x="8" y="8" width="224" height="224"/>'
    return svg_uri(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 240">'
        '<defs><linearGradient id="lm" x1="15%" y1="0%" x2="90%" y2="100%">'
        f'<stop offset="0%" stop-color="#fff" stop-opacity="{o1}"/>'
        f'<stop offset="65%" stop-color="#fff" stop-opacity="{o2}"/>'
        '<stop offset="100%" stop-color="#fff" stop-opacity=".03"/>'
        '</linearGradient><mask id="m"><rect width="240" height="240" fill="url(#lm)"/></mask></defs>'
        f'<g mask="url(#m)">{body}</g>'
        "</svg>"
    )


def rgba(h: str, a: float) -> str:
    r, g, b = hex_to_rgb(h)
    return f"rgb({r} {g} {b}/{a:g})".replace("/0.", "/.")


def derive_modes(color: str) -> tuple[dict, dict]:
    """One brand color -> dark and light palette specs."""
    dark_bg = mix(color, "#0d0f12", 0.9)
    light_bg = mix(color, "#ffffff", 0.95)
    dark = {
        "bg": dark_bg, "fg": "#f3f4f6", "primary": color, "g1": color, "g2": mix(color, "#ffffff", 0.45),
        "stripe": f"linear-gradient(90deg,{color} 0%,{mix(color, '#ffffff', 0.45)} 60%,{rgba(color, .2)} 100%)",
        "toolbar": mix(color, "#0d0f12", 0.86),
    }
    deep = ensure_contrast(color, light_bg, 4.6, "#000000")
    light = {
        "bg": light_bg, "fg": "#111318", "primary": deep, "g1": color, "g2": mix(color, "#000000", 0.35),
        "stripe": f"linear-gradient(90deg,{deep} 0%,{color} 60%,{rgba(color, .25)} 100%)",
        "toolbar": mix(color, "#ffffff", 0.9),
    }
    return dark, light


def pal_spec(mode: str, spec: dict) -> dict[str, str]:
    return pal(
        mode, spec["bg"], spec["fg"], spec["primary"], spec["g1"], spec["g2"], spec["stripe"],
        prifg=spec.get("primaryFg"), tb=spec.get("toolbar"), grid=spec.get("grid", False),
        wo=spec.get("watermarkOpacity"),
    )


def normalize_project(p: dict, base_dir: str) -> dict:
    name = p["name"]
    match = p.get("match") or [f" {name}"] + ([f"/{name.split('/')[-1]}"] if "/" in name else [])
    if "dark" in p and "light" in p:
        dark, light = p["dark"], p["light"]
    elif "color" in p:
        dark, light = derive_modes(p["color"])
        dark.update(p.get("dark", {}))
        light.update(p.get("light", {}))
    else:
        sys.exit(f"project {name!r}: give either `color` or both `dark` and `light`")
    icon = image_data_uri(p["icon"], base_dir) if p.get("icon") else monogram_icon(name, dark["primary"], dark["bg"])
    out = {"name": name, "match": match, "icon": icon, "dark": pal_spec("dark", dark), "light": pal_spec("light", light)}

    bd = p.get("backdrop")
    if bd:
        if bd is True:
            bd = {}
        size = bd.get("size", "min(42vw,380px)")
        if bd.get("icon"):
            src = image_data_uri(bd["icon"], base_dir)
        elif p.get("icon"):
            src = icon
        else:
            # No icon: watermark the bare letter, not the filled tile (a tile reads as a heavy block)
            letter = (re.sub(r"[^A-Za-z0-9]", "", name.split("/")[-1]) or "?")[0].upper()
            src = svg_uri(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
                f'<text x="32" y="52" text-anchor="middle" font-family="-apple-system,system-ui,sans-serif" '
                f'font-size="60" font-weight="800" fill="{dark["g1"]}">{letter}</text></svg>'
            )
        out["backdrop"] = {}
        for mode, spec, defaults in (("dark", dark, (".14", ".055")), ("light", light, (".12", ".045"))):
            m = bd.get(mode, {})
            image = m.get("image") or backdrop_uri(src, *(m.get("opacity") or defaults))
            glow = m.get("glow") or [rgba(spec["g1"], .09), rgba(spec["g2"], .07)]
            out["backdrop"][mode] = (image, glow[0], glow[1], size)

    tint = p.get("sidebarTint")
    if tint:
        if tint is True:
            c1, c2 = dark["g1"], light["primary"]
            tint = {
                "dark": [f"linear-gradient(90deg,{rgba(c1, .22)} 0%,{rgba(c2, .09)} 48%,transparent 100%)",
                         f"linear-gradient(90deg,{rgba(c1, .34)} 0%,{rgba(c2, .16)} 55%,rgb(255 255 255/.05) 100%)"],
                "light": [f"linear-gradient(90deg,{rgba(c2, .14)} 0%,{rgba(c1, .06)} 50%,transparent 100%)",
                          f"linear-gradient(90deg,{rgba(c2, .22)} 0%,{rgba(c1, .11)} 58%,rgb(0 0 0/.03) 100%)"],
            }
        out["sidebarTint"] = tint
    return out


def fmt_match(matches: list[str]) -> str:
    if len(matches) == 1:
        return f'[aria-label$="{matches[0]}"]'
    return ":is(" + ",".join(f'[aria-label$="{m}"]' for m in matches) + ")"


def normalize_section(sec: dict, index: int) -> dict:
    """Sidebar section: {"label", "threadIds", "color"?, "sticky"?, "dark"?, "light"?} -> CSS-ready dict."""
    c = sec.get("color", "#fef08a")
    lc = mix(c, "#000000", 0.45)
    dark = {"bg": f"color-mix(in srgb,{c} 8.5%,var(--sidebar,#141216))", "border": rgba(c, .22),
            "divider": rgba(c, .10), "label": rgba(mix(c, "#ffffff", 0.5), .65)}
    light = {"bg": f"color-mix(in srgb,{mix(c, '#ffffff', 0.75)} 62%,var(--sidebar,#f4f4f5))", "border": rgba(lc, .24),
             "divider": rgba(lc, .11), "label": rgba(mix(c, "#000000", 0.6), .68)}
    dark.update(sec.get("dark", {}))
    light.update(sec.get("light", {}))
    label = re.sub(r'["\\]', "", sec.get("label", "SECTION"))
    return {"label": label, "ids": list(sec.get("threadIds", [])), "sticky": bool(sec.get("sticky", False)),
            "dark": dark, "light": light, "v": f"sec{index}"}


def build(config: dict, base_dir: str) -> str:
    features = {"pinned": True, "working": True, "detailsSubheader": True}
    features.update(config.get("features", {}))
    PROJECTS = [normalize_project(p, base_dir) for p in config.get("projects", [])]
    if not PROJECTS:
        sys.exit("config has no projects")
    all_matches = [m for p in PROJECTS for m in p["match"]]
    any_col = f"[data-chat-column]:has(>[data-chat-header] nav ol>li:first-child button{fmt_match(all_matches)})"

    cm_fg = lambda var, bg: (
        f"color-mix(in oklab,color-mix(in oklab,var({var}) var(--appearance-contrast-base,100%),var({bg})),"
        f"var(--appearance-contrast-target,currentColor) var(--appearance-contrast-boost,0%))"
    )
    cm_bd = lambda var, fg: (
        f"color-mix(in srgb,color-mix(in srgb,var({var}) var(--appearance-contrast-base,100%),transparent),"
        f"var({fg}) var(--appearance-contrast-border-boost,0%))"
    )

    # Mode-level literal mixing constants only (NO var() refs to project tokens here!)
    mode_defaults = (
        ".dark{"
        "--pt:#fff;--ptb:4%;--ptbd:14%;--ptc:8%;--ptch:14%;--psr:#fff;--psrp:6%;--pcd:3%;--ppopp:7%;--pmut:5%;"
        "--pbd:12%;--pinp:18%;--pcode:22%;--pacc:14%;--pmsg:12%;--pg1a:24%;--pg2a:18%;--ph1:8%;--ph3:6%;"
        "--pps:0 1px 2px rgb(0 0 0/.28);--pis:0 1px 3px rgb(0 0 0/.38);--pwo:.16;--pmfg:68%;--pph:58%;--pmah:#fff;"
        "}\n"
        ":root:not(.dark){"
        "--pt:#000;--ptb:3%;--ptbd:11%;--ptc:6%;--ptch:10%;--psr:#fff;--psrp:65%;--pcd:2%;--ppopp:80%;--pmut:4%;"
        "--pbd:11%;--pinp:17%;--pcode:4%;--pacc:10%;--pmsg:6%;--pg1a:26%;--pg2a:14%;--ph1:6%;--ph3:4%;"
        "--pps:0 1px 2px rgb(0 0 0/.08);--pis:0 1px 2px rgb(0 0 0/.18);--pwo:.15;--pmfg:64%;--pph:55%;--pmah:#000;"
        "}\n"
    )

    # Compact shared rules using native CSS nesting for any_col (keeps .dark/:root:not(.dark) flat)
    hdr = f"{any_col}>[data-chat-header]"
    shared = (
        f".dark {hdr}{{"
        "--pbg-t:color-mix(in srgb,var(--g1) 16%,transparent);--pbd-t:color-mix(in srgb,var(--g1) 38%,transparent);"
        "--phbg-t:color-mix(in srgb,var(--g1) 26%,transparent);--phbd-t:color-mix(in srgb,var(--g1) 60%,transparent);"
        "--pfg-t:#fbfaf6;--phin:color-mix(in srgb,var(--g1) 14%,transparent);}\n"
        f":root:not(.dark) {hdr}{{"
        "--pbg-t:rgb(255 255 255/.82);--pbd-t:color-mix(in srgb,var(--p) 30%,transparent);"
        "--phbg-t:#fff;--phbd-t:color-mix(in srgb,var(--p) 55%,transparent);"
        "--pfg-t:var(--f);--phin:rgb(255 255 255/.85);}\n"
        f"{any_col}{{\n"
        '  &>[data-chat-header],& [data-workspace-area="conversation"],& [data-workspace-area="composer"],& aside[data-thread-details-panel="inline"]{'
        "--background:var(--b)!important;--app-chrome-background:var(--b)!important;"
        "--toolbar-background:var(--tb,color-mix(in srgb,var(--pt) var(--ptb),var(--b)))!important;"
        "--toolbar-foreground:var(--f)!important;"
        "--toolbar-border:color-mix(in srgb,var(--pt) var(--ptbd),var(--b))!important;"
        "--toolbar-control:color-mix(in srgb,var(--pt) var(--ptc),var(--b))!important;"
        "--toolbar-control-foreground:var(--f)!important;"
        "--toolbar-control-hover:color-mix(in srgb,var(--pt) var(--ptch),var(--b))!important;"
        "--surface-raised:color-mix(in srgb,var(--psr) var(--psrp),var(--b))!important;"
        "--foreground:var(--f)!important;"
        "--card:color-mix(in srgb,var(--pt) var(--pcd),var(--b))!important;"
        "--popover:color-mix(in srgb,var(--psr) var(--ppopp),var(--b))!important;"
        "--primary:var(--p)!important;--primary-foreground:var(--pf)!important;"
        "--secondary:var(--toolbar-control)!important;--secondary-foreground:var(--f)!important;"
        "--muted:color-mix(in srgb,var(--pt) var(--pmut),var(--b))!important;"
        "--muted-foreground:color-mix(in srgb,var(--f) var(--pmfg),var(--b))!important;"
        "--placeholder:color-mix(in srgb,var(--f) var(--pph),var(--b))!important;"
        "--secondary-label:var(--muted-foreground)!important;--icon-muted:var(--muted-foreground)!important;"
        "--accent:color-mix(in srgb,var(--g1) var(--pacc),var(--b))!important;--accent-foreground:var(--f)!important;"
        "--message-surface:color-mix(in srgb,var(--g1) var(--pmsg),var(--b))!important;"
        "--message-foreground:var(--f)!important;"
        "--message-action-hover:color-mix(in srgb,var(--pmah) 14%,var(--p))!important;"
        "--code-background:color-mix(in srgb,#000 var(--pcode),var(--b))!important;--code-foreground:var(--f)!important;"
        "--border:color-mix(in srgb,var(--pt) var(--pbd),var(--b))!important;"
        "--input:color-mix(in srgb,var(--pt) var(--pinp),var(--b))!important;--ring:var(--p)!important;"
        "--card-foreground:var(--f)!important;--popover-foreground:var(--f)!important;"
        "--message-action:var(--p)!important;--message-action-foreground:var(--pf)!important;"
        f"--contrast-toolbar-foreground:{cm_fg('--toolbar-foreground','--toolbar-background')}!important;"
        f"--contrast-toolbar-border:{cm_bd('--toolbar-border','--toolbar-foreground')}!important;"
        f"--contrast-toolbar-control-foreground:{cm_fg('--toolbar-control-foreground','--toolbar-control')}!important;"
        f"--contrast-border:{cm_bd('--border','--foreground')}!important;"
        f"--contrast-input:{cm_bd('--input','--foreground')}!important;"
        f"--contrast-accent:{cm_bd('--accent','--foreground')}!important;"
        f"--contrast-ring:{cm_fg('--ring','--background')}!important;"
        f"--contrast-foreground:{cm_fg('--foreground','--background')}!important;"
        f"--contrast-muted-foreground:{cm_fg('--muted-foreground','--background')}!important;"
        f"--contrast-placeholder:{cm_fg('--placeholder','--background')}!important;"
        f"--contrast-secondary-label:{cm_fg('--secondary-label','--background')}!important;"
        f"--contrast-icon-muted:{cm_fg('--icon-muted','--background')}!important;"
        f"--contrast-card-foreground:{cm_fg('--card-foreground','--card')}!important;"
        f"--contrast-accent-foreground:{cm_fg('--accent-foreground','--accent')}!important;"
        f"--contrast-secondary-foreground:{cm_fg('--secondary-foreground','--secondary')}!important;"
        f"--contrast-message-foreground:{cm_fg('--message-foreground','--message-surface')}!important;"
        "}\n"
        "  &>[data-chat-header]{"
        "background-color:var(--toolbar-background)!important;"
        "background-image:var(--hg,linear-gradient(transparent,transparent)),"
        "radial-gradient(400px 120px at 8% 50%,color-mix(in srgb,var(--g1) var(--pg1a),transparent),transparent 70%),"
        "radial-gradient(300px 110px at 88% 50%,color-mix(in srgb,var(--g2) var(--pg2a),transparent),transparent 72%),"
        "linear-gradient(90deg,color-mix(in srgb,var(--g1) var(--ph1),var(--toolbar-background)) 0%,var(--toolbar-background) 55%,color-mix(in srgb,var(--g2) var(--ph3),var(--toolbar-background)) 100%)!important;"
        "background-repeat:repeat,no-repeat,no-repeat,no-repeat!important;"
        "background-position:0 0,center,center,center!important;"
        "background-size:var(--hs,100% 100%),100% 100%,100% 100%,100% 100%!important;"
        "border-bottom:1px solid var(--toolbar-border)!important;"
        "box-shadow:inset 0 1px 0 var(--phin)!important;"
        "overflow:clip!important;isolation:isolate!important;"
        "&>div{position:relative!important;z-index:1!important;}"
        '&::before{content:""!important;position:absolute!important;right:16px!important;top:50%!important;'
        "width:48px!important;height:48px!important;transform:translateY(-50%) rotate(-9deg)!important;"
        "background-image:var(--ic)!important;background-position:center!important;background-size:contain!important;background-repeat:no-repeat!important;"
        "opacity:var(--wo,var(--pwo))!important;pointer-events:none!important;z-index:0!important;border-radius:10px!important;}"
        '&::after{content:""!important;position:absolute!important;left:0!important;right:0!important;bottom:0!important;'
        "height:2px!important;pointer-events:none!important;z-index:2!important;background:var(--s)!important;}"
        "& nav ol>li:first-child button{"
        "display:inline-flex!important;align-items:center!important;gap:7px!important;"
        "padding:3px 10px 3px 4px!important;border-radius:8px!important;"
        "background:var(--pbg-t)!important;border:1px solid var(--pbd-t)!important;"
        "color:var(--pfg-t)!important;font-weight:600!important;letter-spacing:-.01em!important;"
        "box-shadow:var(--pps)!important;"
        "&:hover{background:var(--phbg-t)!important;border-color:var(--phbd-t)!important;}"
        '&::before{content:""!important;display:inline-block!important;'
        "width:22px!important;height:22px!important;flex:none!important;border-radius:5px!important;"
        "background-image:var(--ic)!important;background-position:center!important;background-size:contain!important;background-repeat:no-repeat!important;"
        "box-shadow:var(--pis)!important;}"
        '&>:is(img,svg,[data-slot="project-monogram"],span:not([data-slot="workspace-breadcrumb-text"])){display:none!important;}}'
        "}\n"
        '  & [data-workspace-area="conversation"]{background-color:var(--background)!important;}\n'
        '  & aside[data-thread-details-panel="inline"]>[data-thread-details-card]{'
        "background-color:color-mix(in srgb,var(--g1) 6%,var(--toolbar-background))!important;"
        "background-image:linear-gradient(90deg,color-mix(in srgb,var(--g1) 10%,transparent) 0%,transparent 48%,color-mix(in srgb,var(--g2) 8%,transparent) 100%)!important;"
        "border-bottom-color:color-mix(in srgb,var(--g1) 20%,var(--toolbar-border))!important;}\n"
        "}\n"
    )

    chunks = [mode_defaults, shared]
    for p in PROJECTS:
        btn = f"button{fmt_match(p['match'])}"
        col = f"[data-chat-column]:has(>[data-chat-header] nav ol>li:first-child {btn})"
        dk = "".join(f"{k}:{v};" for k, v in p["dark"].items())
        lt = "".join(f"{k}:{v};" for k, v in p["light"].items())
        # One selector per project; mode rules nested with `.dark &` / `:root:not(.dark) &`
        block = f"{col}{{--ic:{p['icon']};.dark &{{{dk}}}:root:not(.dark) &{{{lt}}}"
        if "backdrop" in p:
            for mode, prefix in (("dark", ".dark "), (":root:not(.dark) ", ":root:not(.dark) ")):
                uri, rg1, rg2, sz = p["backdrop"]["dark" if mode == "dark" else "light"]
                block += (
                    f'{prefix}& [data-workspace-area="conversation"]{{'
                    f"background-color:var(--background)!important;"
                    f"background-image:{uri},"
                    f"radial-gradient(680px 520px at 88% 72%,{rg1},transparent 70%),"
                    f"radial-gradient(520px 380px at 12% 18%,{rg2},transparent 72%)!important;"
                    f"background-repeat:no-repeat!important;"
                    f"background-position:right 24px bottom 24px,center,center!important;"
                    f"background-size:{sz} {sz},100% 100%,100% 100%!important;}}"
                )
        chunks.append(block + "}\n")

    # Sidebar: custom sections (labelled frames around chosen pinned threads; one may be sticky at the top)
    # and a PINNED frame around the remaining pinned threads.
    sections = [normalize_section(sec, i) for i, sec in enumerate(config.get("sections", []))]
    sections = [sec for sec in sections if sec["ids"]]
    sticky_done = False
    for sec in sections:
        sec["sticky"] = sec["sticky"] and not sticky_done
        sticky_done = sticky_done or sec["sticky"]
    all_ids = [i for sec in sections for i in sec["ids"]]
    any_section = ",".join(f'[data-thread-item$="{cid}"]' for cid in all_ids)
    p_li = f'li[data-sidebar-section="pinned"]:not({any_section})' if all_ids else 'li[data-sidebar-section="pinned"]'

    sidebar_vars = (
        '.dark [data-slot="sidebar"]{--crh:60px;--cf-sh:0 2px 8px rgb(0 0 0/.28);--cf-bsh:0 8px 18px rgb(0 0 0/.38);'
        '--pf-bg:rgb(255 255 255/.04);--pf-bd:rgb(255 255 255/.14);--pf-div:rgb(255 255 255/.075);--pf-lbl:rgb(255 255 255/.50);'
        + "".join(f'--{sec["v"]}-bg:{sec["dark"]["bg"]};--{sec["v"]}-bd:{sec["dark"]["border"]};'
                  f'--{sec["v"]}-div:{sec["dark"]["divider"]};--{sec["v"]}-lbl:{sec["dark"]["label"]};' for sec in sections)
        + "}\n"
        ':root:not(.dark) [data-slot="sidebar"]{--crh:60px;--cf-sh:0 1px 4px rgb(0 0 0/.07);--cf-bsh:0 6px 14px rgb(0 0 0/.09);'
        '--pf-bg:rgb(0 0 0/.03);--pf-bd:rgb(0 0 0/.13);--pf-div:rgb(0 0 0/.065);--pf-lbl:rgb(0 0 0/.50);'
        + "".join(f'--{sec["v"]}-bg:{sec["light"]["bg"]};--{sec["v"]}-bd:{sec["light"]["border"]};'
                  f'--{sec["v"]}-div:{sec["light"]["divider"]};--{sec["v"]}-lbl:{sec["light"]["label"]};' for sec in sections)
        + "}\n"
    )

    def label_rule(text: str, v: str) -> str:
        return (
            f'&::before{{content:"{text}"!important;position:absolute!important;top:7px!important;left:12px!important;'
            "font-size:10px!important;font-weight:600!important;letter-spacing:.08em!important;line-height:1!important;"
            f"color:var(--{v}-lbl)!important;pointer-events:none!important;user-select:none!important;}}"
        )

    def sticky_frame(li: str, label: str, v: str) -> str:
        offsets = "".join(
            f"&:nth-child({k} of {li}){{top:calc(24px + var(--crh)*{k-1})!important;}}" for k in range(2, 6)
        )
        return (
            f"  &>{li}{{"
            "position:sticky!important;top:2px!important;z-index:16!important;"
            "content-visibility:visible!important;contain:none!important;"
            "box-sizing:border-box!important;height:calc(var(--crh) + 22px)!important;"
            "display:flex!important;align-items:center!important;"
            f"background:var(--{v}-bg)!important;border:1px solid var(--{v}-bd)!important;border-radius:12px!important;"
            "padding:24px 4px 4px!important;margin:2px 0 10px!important;"
            "box-shadow:0 -6px 0 var(--sidebar),var(--cf-bsh)!important;"
            + label_rule(label, v)
            + f"&:has(+{li}){{border-bottom:0!important;border-bottom-left-radius:0!important;border-bottom-right-radius:0!important;"
            "padding-bottom:2px!important;margin-bottom:0!important;box-shadow:0 -6px 0 var(--sidebar)!important;}"
            f"&+{li}{{height:var(--crh)!important;z-index:15!important;border-top:1px solid var(--{v}-div)!important;"
            "border-top-left-radius:0!important;border-top-right-radius:0!important;padding-top:2px!important;"
            "margin-top:-1px!important;box-shadow:var(--cf-bsh)!important;}"
            f"&+{li}::before{{content:none!important;display:none!important;}}"
            f"&+{li}:has(+{li}){{box-shadow:none!important;}}"
            f"{offsets}"
            "&>[data-sidebar-row]{border-radius:7px!important;width:100%!important;}}\n"
        )

    def plain_frame(li: str, label: str, v: str) -> str:
        return (
            f"  &>{li}{{"
            f"position:relative!important;background:var(--{v}-bg)!important;"
            f"border:1px solid var(--{v}-bd)!important;border-radius:12px!important;"
            "padding:24px 4px 4px!important;margin:0 0 12px!important;box-shadow:var(--cf-sh)!important;"
            + label_rule(label, v)
            + f"&+{li}{{border-top:1px solid var(--{v}-div)!important;border-top-left-radius:0!important;border-top-right-radius:0!important;"
            "padding-top:2px!important;margin-top:-1px!important;}"
            f"&+{li}::before{{content:none!important;display:none!important;}}"
            f"&:has(+{li}){{border-bottom:0!important;border-bottom-left-radius:0!important;border-bottom-right-radius:0!important;"
            "padding-bottom:2px!important;margin-bottom:0!important;box-shadow:none!important;}"
            "&>[data-sidebar-row]{border-radius:7px!important;}}\n"
        )

    frames = ""
    for sec in sections:
        li = 'li[data-sidebar-section="pinned"]:is(' + ",".join(f'[data-thread-item$="{cid}"]' for cid in sec["ids"]) + ")"
        frames += (sticky_frame if sec["sticky"] else plain_frame)(li, sec["label"], sec["v"])
    if features["pinned"]:
        frames += plain_frame(p_li, "PINNED", "pf")
    # --cf-sh/--cf-bsh are also used by the Working frame, so the vars are always emitted
    chunks.append(sidebar_vars + (f'[data-slot="sidebar"] ul[role="presentation"]{{\n{frames}}}\n' if frames else ""))

    # Sidebar: subtle left-to-right gradient on thread rows of projects with `sidebarTint`
    sidebar_rows = ""
    for p in PROJECTS:
        t = p.get("sidebarTint")
        if not t:
            continue
        r = f'[data-slot="sidebar"] [data-sidebar-row][aria-label$=", {p["name"]}"]'
        for prefix, (base, hover) in ((".dark ", t["dark"]), (":root:not(.dark) ", t["light"])):
            sidebar_rows += f"{prefix}{r}{{background-image:{base}!important;}}\n"
            sidebar_rows += f'{prefix}{r}:is(:hover,[aria-current="page"]){{background-image:{hover}!important;}}\n'
    chunks.append(sidebar_rows)

    # Sidebar: sticky-bottom Working section frame (opaque cool-blue tint matching the Working spinner)
    w_hdr = '[data-slot="sidebar"] ul[role="presentation"]>li[data-testid="sidebar-working-header"]'
    w_li = 'li[data-sidebar-section="working"]'
    w_sel = f'[data-slot="sidebar"] ul[role="presentation"]>{w_li}'
    sticky_steps = []
    hdr_steps = []
    for k in range(1, 7):
        sticky_steps.append(
            f"{w_sel}:nth-last-child({k} of {w_li}){{position:sticky!important;bottom:calc(16px + var(--wrh)*{k-1})!important;z-index:15!important;}}"
        )
        chain = "+".join([w_li] * k)
        hdr_steps.append(
            f"{w_hdr}:has(+{chain}){{bottom:calc(16px + var(--wrh)*{k})!important;}}"
        )
    sidebar_working = (
        '.dark [data-slot="sidebar"]{--wrh:60px;--wf-bg:color-mix(in srgb,#3b82f6 13%,var(--sidebar,#141216));'
        '--wf-bd:rgb(96 165 250/.30);--wf-div:rgb(96 165 250/.14);--wf-tsh:0 -8px 18px rgb(0 0 0/.42);}\n'
        ':root:not(.dark) [data-slot="sidebar"]{--wrh:60px;--wf-bg:color-mix(in srgb,#2563eb 7%,var(--sidebar,#f4f4f5));'
        '--wf-bd:rgb(37 99 235/.24);--wf-div:rgb(37 99 235/.12);--wf-tsh:0 -6px 14px rgb(0 0 0/.08);}\n'
        f"{w_hdr}{{position:sticky!important;bottom:16px!important;z-index:16!important;"
        "content-visibility:visible!important;contain:none!important;"
        "box-sizing:border-box!important;height:34px!important;padding:0 4px!important;"
        "margin-left:0!important;margin-right:0!important;margin-bottom:16px!important;"
        "background:var(--wf-bg)!important;border:1px solid var(--wf-bd)!important;border-radius:12px!important;"
        "box-shadow:var(--wf-tsh),0 20px 0 var(--sidebar)!important;}\n"
        f"{w_hdr}:has(+{w_li}){{border-bottom:0!important;margin-bottom:0!important;"
        "border-bottom-left-radius:0!important;border-bottom-right-radius:0!important;"
        "box-shadow:var(--wf-tsh)!important;}\n"
        f"{w_sel}{{content-visibility:visible!important;contain:none!important;"
        "box-sizing:border-box!important;height:var(--wrh)!important;"
        "display:flex!important;align-items:center!important;"
        "padding:2px 4px!important;margin:-1px 0 0!important;overflow:hidden!important;"
        "background:var(--wf-bg)!important;border-left:1px solid var(--wf-bd)!important;"
        "border-right:1px solid var(--wf-bd)!important;border-top:1px solid var(--wf-div)!important;}\n"
        f"{w_sel}>[data-sidebar-row]{{border-radius:7px!important;width:100%!important;}}\n"
        f"{w_sel}:not(:has(+{w_li})){{border-bottom:1px solid var(--wf-bd)!important;"
        "border-bottom-left-radius:12px!important;border-bottom-right-radius:12px!important;"
        "padding-bottom:6px!important;margin-bottom:16px!important;"
        "box-shadow:0 20px 0 var(--sidebar),var(--cf-sh)!important;}\n"
        + "\n".join(sticky_steps) + "\n"
        + "\n".join(hdr_steps) + "\n"
    )
    if features["working"]:
        chunks.append(sidebar_working)

    # Chat thread details card: flat, flush-left, uniform-height (25px) fluid chip bar below [data-chat-header]
    d_aside = 'aside[data-thread-details-panel="inline"]'
    details_subheader = (
        f'[data-chat-canvas]:has(>{d_aside}):not(:has([data-preview-panel-mode="inline"])){{--chat-lane-inset-end:0px!important;}}\n'
        # T3 picks inline vs popover from two hidden probes in the chat canvas: the chat's min width (40rem) and the
        # card's width. As a subheader the card takes no width, so shrink both and the card stays inline when narrow.
        '[data-chat-canvas]>[aria-hidden="true"][class*="min-w-[40rem]"]{min-width:0!important;}\n'
        '[data-chat-canvas]>[aria-hidden="true"][class*="w-(--thread-details-panel-width)"]{width:1px!important;}\n'
        f"{d_aside}{{\n"
        "  order:-1!important;position:relative!important;top:auto!important;right:auto!important;left:auto!important;"
        "width:100%!important;max-width:none!important;max-height:none!important;flex:none!important;z-index:15!important;"
        "padding:0!important;margin:0!important;--dch:25px;\n"
        "  &>[data-thread-details-card]{"
        "display:block!important;width:100%!important;max-height:40vh!important;overflow-y:auto!important;overflow-x:hidden!important;"
        "contain:none!important;backdrop-filter:none!important;border-radius:0!important;box-shadow:none!important;"
        "border-top:0!important;border-left:0!important;border-right:0!important;"
        "border-bottom:1px solid var(--border)!important;"
        "background-color:color-mix(in srgb,var(--toolbar-background) 70%,var(--background))!important;"
        "font-size:11.5px!important;line-height:normal!important;}\n"
        '  & [data-thread-details-card] :is([data-slot="scroll-area-viewport"],[data-slot="scroll-area-content"]){'
        "max-height:none!important;overflow:visible!important;display:block!important;width:100%!important;}\n"
        '  & [data-thread-details-card] [data-slot="scroll-area-scrollbar"]{display:none!important;}\n'
        # Single outer wrapping flex row — every row starts flush-left with zero orphan indent
        "  & div:has(>[data-thread-details-unit]){"
        "display:flex!important;flex-direction:row!important;flex-wrap:wrap!important;align-items:center!important;"
        "gap:4px!important;padding:5px 10px!important;width:100%!important;box-sizing:border-box!important;}\n"
        # Flatten ALL non-empty intermediate wrappers via display:contents so every chip flows freely onto row 1!
        "  & [data-thread-details-unit]:has([data-thread-details-block]:not(:empty)),"
        "  & [data-thread-details-unit]:has([data-thread-details-block]:not(:empty))>section,"
        "  & [data-thread-details-unit] section>div:has(>[data-thread-details-block-id]),"
        "  & [data-thread-details-block-id]:not(:has(>[data-thread-details-block]:empty)),"
        "  & [data-thread-details-block]:not(:empty),"
        "  & [data-thread-details-block] [data-thread-panel-run-context],"
        '  & [data-thread-details-block-id="branch"] [data-thread-panel-run-context]>div,'
        "  & [data-thread-details-block] section,"
        "  & [data-thread-details-block] section>div:not(:has(>h3)),"
        "  & [data-thread-details-block] ul,"
        "  & [data-thread-details-block] [data-thread-details-pr-list],"
        "  & [data-thread-details-block] [data-thread-details-issue-list]{display:contents!important;}\n"
        "  & [data-thread-details-unit]:not(:has([data-thread-details-block]:not(:empty))),"
        "  & [data-thread-details-block-id]:has(>[data-thread-details-block]:empty),"
        "  & [data-thread-details-block]:empty,"
        '  & [data-thread-details-block-id]>button[aria-roledescription="sortable"],'
        "  & [data-thread-details-unit] section:not([data-thread-relationships-panel])>div:has(>h3){display:none!important;}\n"
        # Restore Lineage heading row (label + panel & ... buttons) as a compact 25px inline chip
        "  & [data-thread-relationships-panel]>div:not(.hidden):has(>h3){"
        "display:inline-flex!important;align-items:center!important;gap:3px!important;height:var(--dch)!important;"
        "min-height:var(--dch)!important;padding:0 3px 0 7px!important;margin:0!important;border-radius:6px!important;"
        "background-color:color-mix(in srgb,var(--foreground) 5.5%,transparent)!important;}\n"
        "  & [data-thread-relationships-panel]>div:has(>h3) h3{font-size:11px!important;line-height:normal!important;margin:0!important;}\n"
        "  & [data-thread-relationships-panel]>div:has(>h3) button{height:20px!important;min-height:20px!important;padding:0 4px!important;}\n"
        # Individual equal-height (25px) pill chips — crisp, compact padding
        "  & [data-thread-details-block]>:not(section):not(ul):not([data-thread-details-pr-list]):not([data-thread-details-issue-list]):not([data-thread-panel-run-context]),"
        '  & [data-thread-details-block-id="environment"] [data-thread-panel-run-context]>*,'
        '  & [data-thread-details-block-id="branch"] [data-thread-panel-run-context]>div>:not([data-thread-details-pr-list]):not([data-thread-details-issue-list]),'
        "  & [data-thread-details-block] li,"
        "  & [data-thread-details-block] [data-thread-details-pr-list]>div,"
        "  & [data-thread-details-block] [data-thread-details-issue-list]>div,"
        "  & [data-thread-details-block] section button[aria-expanded]{"
        "display:inline-flex!important;flex-direction:row!important;flex-wrap:nowrap!important;align-items:center!important;"
        "flex:0 1 auto!important;width:auto!important;min-width:0!important;max-width:340px!important;"
        "height:var(--dch)!important;min-height:var(--dch)!important;max-height:var(--dch)!important;"
        "box-sizing:border-box!important;margin:0!important;padding:0!important;overflow:hidden!important;"
        "white-space:nowrap!important;border-radius:6px!important;}\n"
        "  & [data-thread-details-block]>:not(section):not(ul):not([data-thread-details-pr-list]):not([data-thread-details-issue-list]):not([data-thread-panel-run-context]):not(:hover),"
        '  & [data-thread-details-block-id="environment"] [data-thread-panel-run-context]>*:not(:hover),'
        '  & [data-thread-details-block-id="branch"] [data-thread-panel-run-context]>div>:not([data-thread-details-pr-list]):not([data-thread-details-issue-list]):not(:hover),'
        "  & [data-thread-details-block] li:not(:hover),"
        "  & [data-thread-details-block] [data-thread-details-pr-list]>div:not(:hover),"
        "  & [data-thread-details-block] [data-thread-details-issue-list]>div:not(:hover),"
        "  & [data-thread-details-block] section button[aria-expanded]:not(:hover){"
        "background-color:color-mix(in srgb,var(--foreground) 5.5%,transparent)!important;}\n"
        # PR card (title + #num + status/Ready/Fix) flattened cleanly on 1 line
        '  & [data-thread-details-block-id="branch"] [data-thread-panel-run-context]>div>div:not([data-thread-details-pr-list]):not([data-thread-details-issue-list]),'
        "  & [data-thread-details-block] [data-thread-details-pr-list]>div{max-width:440px!important;padding-right:3px!important;gap:1px!important;}\n"
        "  & [data-thread-details-block] div:has(>span.tabular-nums){display:inline-flex!important;align-items:center!important;flex:none!important;height:var(--dch)!important;padding:0 2px!important;gap:3px!important;}\n"
        "  & [data-thread-details-block] div:has(>span.tabular-nums)>span:empty{display:none!important;}\n"
        "  & [data-thread-details-block] div:has(>span.tabular-nums) :is(button,a){height:19px!important;min-height:19px!important;padding:0 5px!important;font-size:10.5px!important;}\n"
        # Tight inner padding, no wasted right padding when not hovered, normal line-height so descenders (g,j,p,y) never clip
        '  & [data-thread-details-block] :is(button:not([role="switch"]),a){'
        "display:inline-flex!important;align-items:center!important;width:auto!important;min-width:0!important;max-width:100%!important;"
        "height:var(--dch)!important;min-height:var(--dch)!important;padding:0 6px!important;gap:4px!important;"
        "font-size:11.5px!important;line-height:normal!important;white-space:nowrap!important;border-radius:6px!important;}\n"
        # Automations (scheduled task) chips: flatten title + schedule onto 1 line, restore switch & compact icon buttons
        "  & [data-thread-automations-panel] li{padding:0 6px!important;gap:5px!important;max-width:460px!important;}\n"
        "  & [data-thread-automations-panel] li>div:has(>p){display:inline-flex!important;flex-direction:row!important;align-items:center!important;gap:5px!important;min-width:0!important;flex:0 1 auto!important;}\n"
        "  & [data-thread-automations-panel] li>div:has(>p)>span{display:inline!important;font-size:11.5px!important;line-height:1.45!important;min-width:0!important;overflow:hidden!important;text-overflow:ellipsis!important;white-space:nowrap!important;}\n"
        "  & [data-thread-automations-panel] li>div:has(>p)>p{font-size:10.5px!important;line-height:1.45!important;margin:0!important;flex:none!important;white-space:nowrap!important;}\n"
        '  & [data-thread-automations-panel] li button:not([role="switch"]){height:20px!important;min-height:20px!important;padding:0 3px!important;}\n'
        '  & [data-thread-details-block] button[role="switch"]{flex:none!important;margin:0!important;}\n'
        '  & [data-thread-details-block] :is(button:not([role="switch"]),a) span:has(>span){display:inline-flex!important;flex-direction:row!important;align-items:center!important;gap:4px!important;min-width:0!important;}\n'
        '  & [data-thread-details-block] :is(button:not([role="switch"]),a) span{font-size:inherit!important;line-height:1.45!important;white-space:nowrap!important;overflow:hidden!important;text-overflow:ellipsis!important;}\n'
        "  & [data-thread-details-block] :is(button,a)>svg:last-child{margin-inline:0!important;}\n"
        "  & [data-thread-details-block] li:not(:hover) button span{padding-inline-end:0!important;}\n"
        "  & [data-thread-details-block]>div{gap:0!important;}\n"
        "}\n"
    )
    if features["detailsSubheader"]:
        chunks.append(details_subheader)

    css = "".join(chunks)
    assert css.count("{") == css.count("}"), f"Unbalanced braces: {css.count('{')} vs {css.count('}')}"
    if len(css) >= CSS_LIMIT:
        sys.exit(f"CSS is {len(css):,} chars; T3 Code allows < {CSS_LIMIT:,}. Drop projects, backdrops or features.")
    return css


DEFAULT_THEME = {
    "version": 1,
    "name": "Project Accents",
    "appearance": "dark",
    "colors": {"accent": "#60a5fa"},
    "variants": {"light": {"accent": "#2563eb"}},
}


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    config_path = os.path.abspath(os.path.expanduser(sys.argv[1]))
    with open(config_path) as f:
        config = json.load(f)
    theme_id = config.get("themeId", "project-accents")
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(tempfile.gettempdir(), f"{theme_id}.json")

    css = build(config, os.path.dirname(config_path))
    theme = {**DEFAULT_THEME, **config.get("theme", {})}
    theme["css"] = css
    with open(out, "w") as f:
        json.dump(theme, f, indent=2)

    print(f"Built {len(config['projects'])} projects -> {out}")
    print(f"CSS length: {len(css):,} / {CSS_LIMIT:,} chars")
    print(f"Rule blocks: {css.count('{')}")


if __name__ == "__main__":
    main()
