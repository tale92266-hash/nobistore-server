#!/usr/bin/env python3
"""Extract the real launcher icon from inside an APK -> 192px PNG.

The server must serve the icon that is inside the hosted APK itself:
adaptive-icon background+foreground (vectors, gradients, bitmaps) are
rendered exactly as the launcher shows them (centre 72dp of 108dp),
with mipmap/vector/bitmap fallbacks. Never a letter tile.

Usage:
  extract-icon.py <apk> [package] [-o out.png]
  extract-icon.py --all        # every catalog app, APK from apks/

Default output: icons/<package>.png next to this script.
Needs aapt2 (Android SDK build-tools) + Pillow + cairosvg
(cairosvg is auto-installed into ~/.cache/nobistore-icon-venv).
"""
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIZE = 192
RENDER = 576  # adaptive canvas render size before centre-crop


def ensure_deps():
    try:
        import cairosvg  # noqa: F401
        from PIL import Image  # noqa: F401
        return
    except ImportError:
        pass
    venv = Path.home() / ".cache" / "nobistore-icon-venv"
    py = venv / "bin" / "python"
    if not py.exists():
        subprocess.check_call([sys.executable, "-m", "venv", str(venv)])
        subprocess.check_call([str(py), "-m", "pip", "install", "--quiet",
                               "cairosvg", "pillow"])
    os.execv(str(py), [str(py), str(Path(__file__).resolve())] + sys.argv[1:])


ensure_deps()
import cairosvg  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402


def find_aapt2():
    env = os.environ.get("AAPT2")
    if env:
        return env
    base = Path.home() / "workspace/tools/android-sdk/build-tools"
    cands = sorted(base.glob("*/aapt2")) if base.exists() else []
    if cands:
        return str(cands[-1])
    return "aapt2"


AAPT2 = find_aapt2()


def run(*args):
    return subprocess.run([AAPT2] + list(args), capture_output=True,
                          text=True, check=True).stdout


class Apk:
    def __init__(self, path):
        self.path = str(path)
        self.zip = zipfile.ZipFile(path)
        badging = run("dump", "badging", self.path)
        m = re.search(r"package: name='([^']+)'", badging)
        self.pkg = m.group(1) if m else None
        m = re.search(r"^application: .*icon='([^']+)'", badging, re.M)
        if m:
            self.icon_path = m.group(1)
        else:
            icons = re.findall(r"application-icon-(\d+):'([^']+)'", badging)
            icons = [(int(d), p) for d, p in icons if int(d) < 1000]
            self.icon_path = max(icons)[1] if icons else None
        self.resources = self._parse_resources()

    def _parse_resources(self):
        """id -> list of (config, kind, value); kind: file|value|ref"""
        out = run("dump", "resources", self.path)
        res = {}
        cur = None
        for line in out.splitlines():
            m = re.match(r"\s*resource (0x[0-9a-f]+) (\S+)", line)
            if m:
                cur = m.group(1)
                res.setdefault(cur, [])
                continue
            m = re.match(r"\s*\(([^)]*)\)\s+(.*)$", line)
            if m and cur:
                config, rest = m.group(1), m.group(2).strip()
                fm = re.match(r"\(file\) (\S+)(?: type=\S+)?$", rest)
                if fm:
                    res[cur].append((config, "file", fm.group(1)))
                elif rest.startswith("@0x"):
                    res[cur].append((config, "ref", rest.split()[0]))
                elif rest.startswith("#"):
                    res[cur].append((config, "value", rest.split()[0]))
        return res

    def xmltree(self, path):
        return parse_xmltree(run("dump", "xmltree", self.path,
                                 "--file", path))

    def read(self, path):
        return self.zip.read(path)


# ---------- xmltree parsing ----------
class Node:
    def __init__(self, tag):
        self.tag = tag
        self.attrs = {}
        self.children = []


def parse_xmltree(text):
    root = None
    stack = []  # (indent, node)
    for line in text.splitlines():
        m = re.match(r"^(\s*)E: (\S+)", line)
        if m:
            indent = len(m.group(1))
            node = Node(m.group(2))
            while stack and stack[-1][0] >= indent:
                stack.pop()
            if stack:
                stack[-1][1].children.append(node)
            elif root is None:
                root = node
            stack.append((indent, node))
            continue
        m = re.match(r"^(\s*)A: (?:\S+:)?(\w+)\(0x[0-9a-f]+\)=(.*)$", line)
        if m and stack:
            stack[-1][1].attrs[m.group(2)] = m.group(3).strip()
    return root


def attr(node, name, default=None):
    v = node.attrs.get(name, default)
    if isinstance(v, str):
        v = re.sub(r'\s*\(Raw:.*\)$', '', v).strip().strip('"')
    return v


# ---------- colours / gradients ----------
def argb_to_rgba(hexstr):
    h = hexstr.lstrip('#')
    if len(h) == 8:
        a, r, g, b = (int(h[i:i + 2], 16) for i in range(0, 8, 2))
    elif len(h) == 6:
        a, r, g, b = 255, *(int(h[i:i + 2], 16) for i in range(0, 6, 2))
    elif len(h) == 4:
        a, r, g, b = (int(c * 2, 16) for c in h)
    elif len(h) == 3:
        a, r, g, b = 255, *(int(c * 2, 16) for c in h)
    else:
        return (0, 0, 0, 255)
    return (r, g, b, a)


def svg_color(hexstr):
    r, g, b, a = argb_to_rgba(hexstr)
    return f"rgb({r},{g},{b})", a / 255.0


class Renderer:
    def __init__(self, apk):
        self.apk = apk
        self.grad_counter = 0
        self.warnings = []

    # ----- resource resolution -----
    def best_entry(self, ref):
        entries = self.apk.resources.get(ref.lower()) or \
            self.apk.resources.get(ref)
        if not entries:
            return None

        def score(e):
            config = e[0]
            s = 0
            if config == "":
                s += 50
            if "anydpi" in config:
                s += 40
            if "nodpi" in config:
                s += 35
            for name, pts in (("xxxhdpi", 30), ("xxhdpi", 25),
                              ("xhdpi", 20), ("hdpi", 15), ("mdpi", 10),
                              ("640dpi", 30), ("480dpi", 25),
                              ("320dpi", 20), ("240dpi", 15)):
                if name in config:
                    s += pts
            if "night" in config or "round" in config:
                s -= 60
            return s
        return max(entries, key=score)

    def resolve_value(self, value, depth=0):
        """Follow @refs to a colour hex or gradient node; else None."""
        if depth > 6 or value is None:
            return None
        value = value.strip()
        if value.startswith('#'):
            return ('color', value)
        if value.startswith('@'):
            ref = value[1:]
            entry = self.best_entry(ref)
            if not entry:
                return None
            config, kind, val = entry
            if kind == 'value':
                return self.resolve_value(val, depth + 1)
            if kind == 'ref':
                return self.resolve_value(val, depth + 1)
            if kind == 'file' and val.endswith('.xml'):
                node = self.apk.xmltree(val)
                if node and node.tag == 'gradient':
                    return ('gradient', node)
                if node and node.tag == 'selector':
                    for item in node.children:
                        c = attr(item, 'color') or attr(item, 'drawable')
                        got = self.resolve_value(c, depth + 1)
                        if got:
                            return got
            return None
        return None

    # ----- drawable rendering -> PIL RGBA (size x size) -----
    def render_ref(self, ref, size):
        entry = self.best_entry(ref)
        if not entry:
            self.warnings.append(f"unresolved ref {ref}")
            return Image.new('RGBA', (size, size), (0, 0, 0, 0))
        config, kind, val = entry
        if kind == 'value':
            return Image.new('RGBA', (size, size), argb_to_rgba(val))
        if kind == 'ref':
            return self.render_ref(val[1:], size)
        return self.render_file(val, size)

    def render_value(self, value, size):
        """drawable attr: @ref or #colour."""
        if value is None:
            return Image.new('RGBA', (size, size), (0, 0, 0, 0))
        value = value.strip()
        if value.startswith('@'):
            return self.render_ref(value[1:], size)
        if value.startswith('#'):
            return Image.new('RGBA', (size, size), argb_to_rgba(value))
        return Image.new('RGBA', (size, size), (0, 0, 0, 0))

    def render_file(self, path, size):
        if not path.endswith('.xml'):
            try:
                import io
                im = Image.open(io.BytesIO(self.apk.read(path))).convert('RGBA')
                return im.resize((size, size), Image.LANCZOS)
            except Exception as e:
                self.warnings.append(f"bitmap {path}: {e}")
                return Image.new('RGBA', (size, size), (0, 0, 0, 0))
        node = self.apk.xmltree(path)
        if node is None:
            return Image.new('RGBA', (size, size), (0, 0, 0, 0))
        return self.render_node(node, size)

    def render_node(self, node, size):
        tag = node.tag
        if tag == 'adaptive-icon':
            canvas = Image.new('RGBA', (RENDER, RENDER), (0, 0, 0, 0))
            for layer in ('background', 'foreground'):
                for child in node.children:
                    if child.tag == layer:
                        im = self.render_value(attr(child, 'drawable'), RENDER)
                        canvas.alpha_composite(im)
            # Launcher shows centre 72dp of the 108dp canvas.
            inset = RENDER // 6
            canvas = canvas.crop((inset, inset, RENDER - inset,
                                  RENDER - inset))
            return canvas.resize((size, size), Image.LANCZOS)
        if tag == 'vector':
            return self.render_vector(node, size)
        if tag == 'layer-list':
            canvas = Image.new('RGBA', (size, size), (0, 0, 0, 0))
            for item in node.children:
                if item.tag != 'item':
                    continue
                d = attr(item, 'drawable')
                if d:
                    im = self.render_value(d, size)
                elif item.children:
                    im = self.render_node(item.children[0], size)
                else:
                    continue
                canvas.alpha_composite(im)
            return canvas
        if tag == 'inset':
            frac = 0.0
            for name in ('inset', 'insetLeft', 'insetTop'):
                v = attr(node, name)
                if v:
                    frac = self._fraction(v)
                    break
            inner = max(1, int(size * (1 - 2 * frac)))
            im = self.render_value(attr(node, 'drawable'), inner)
            canvas = Image.new('RGBA', (size, size), (0, 0, 0, 0))
            off = (size - inner) // 2
            canvas.alpha_composite(im, (off, off))
            return canvas
        if tag == 'bitmap':
            return self.render_value(attr(node, 'src'), size)
        if tag == 'selector':
            for item in node.children:
                d = attr(item, 'drawable')
                if d:
                    return self.render_value(d, size)
                if item.children:
                    return self.render_node(item.children[0], size)
            return Image.new('RGBA', (size, size), (0, 0, 0, 0))
        if tag == 'shape':
            return self.render_shape(node, size)
        if tag == 'gradient':
            return self.render_gradient_fill(node, size)
        self.warnings.append(f"unsupported drawable <{tag}>")
        return Image.new('RGBA', (size, size), (0, 0, 0, 0))

    def _fraction(self, v):
        v = v.strip()
        if v.endswith('%'):
            return float(v[:-1]) / 100.0
        m = re.match(r'([\d.]+)', v)
        return float(m.group(1)) / 108.0 if m else 0.0

    def render_shape(self, node, size):
        canvas = Image.new('RGBA', (size, size), (0, 0, 0, 0))
        fill = None
        for child in node.children:
            if child.tag == 'solid':
                fill = ('color', attr(child, 'color'))
            elif child.tag == 'gradient':
                fill = ('gradient', child)
        if fill and fill[0] == 'gradient':
            base = self.render_gradient_fill(fill[1], size)
        elif fill and fill[1]:
            got = self.resolve_value(fill[1])
            base = Image.new('RGBA', (size, size),
                             argb_to_rgba(got[1]) if got and got[0] == 'color'
                             else (0, 0, 0, 255))
        else:
            base = Image.new('RGBA', (size, size), (0, 0, 0, 0))
        shape = attr(node, 'shape', '0')
        if shape in ('1', 'oval'):
            mask = Image.new('L', (size, size), 0)
            ImageDraw.Draw(mask).ellipse([0, 0, size, size], fill=255)
            canvas.paste(base, (0, 0), mask)
            return canvas
        return base

    def gradient_svg(self, node, vw, vh):
        """Return (defs_svg, fill_ref) for a <gradient> node."""
        self.grad_counter += 1
        gid = f"g{self.grad_counter}"
        stops = []
        items = [c for c in node.children if c.tag == 'item']
        if items:
            for it in items:
                off = float(attr(it, 'offset', '0'))
                col = self.resolve_value(attr(it, 'color'))
                hexv = col[1] if col and col[0] == 'color' else '#ff000000'
                c, a = svg_color(hexv)
                stops.append(f'<stop offset="{off}" stop-color="{c}" '
                             f'stop-opacity="{a}"/>')
        else:
            start = self.resolve_value(attr(node, 'startColor'))
            center = self.resolve_value(attr(node, 'centerColor'))
            end = self.resolve_value(attr(node, 'endColor'))
            def hexof(got, fallback='#ff000000'):
                return got[1] if got and got[0] == 'color' else fallback
            seq = [(0.0, hexof(start))]
            if center:
                seq.append((0.5, hexof(center)))
            seq.append((1.0, hexof(end)))
            for off, hexv in seq:
                c, a = svg_color(hexv)
                stops.append(f'<stop offset="{off}" stop-color="{c}" '
                             f'stop-opacity="{a}"/>')
        gtype = attr(node, 'type', '0')
        if gtype in ('1', 'radial'):
            cx = float(attr(node, 'centerX', '0.5'))
            cy = float(attr(node, 'centerY', '0.5'))
            # centre may be fraction or viewport units
            if cx > 1:
                cx /= vw
            if cy > 1:
                cy /= vh
            radius = attr(node, 'gradientRadius')
            r = float(radius) / vw if radius else 0.5
            defs = (f'<radialGradient id="{gid}" cx="{cx}" cy="{cy}" '
                    f'r="{r}">{"".join(stops)}</radialGradient>')
        else:
            angle = float(attr(node, 'angle', '0'))
            # Android: 0 = left->right, 90 = bottom->top, CCW positive.
            import math
            rad = math.radians(angle)
            dx, dy = math.cos(rad), -math.sin(rad)
            x1, y1 = 0.5 - dx / 2, 0.5 - dy / 2
            x2, y2 = 0.5 + dx / 2, 0.5 + dy / 2
            defs = (f'<linearGradient id="{gid}" x1="{x1}" y1="{y1}" '
                    f'x2="{x2}" y2="{y2}">{"".join(stops)}</linearGradient>')
        return defs, f"url(#{gid})"

    def render_gradient_fill(self, node, size):
        defs, fill = self.gradient_svg(node, size, size)
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" '
               f'height="{size}" viewBox="0 0 {size} {size}">'
               f'<defs>{defs}</defs>'
               f'<rect width="{size}" height="{size}" fill="{fill}"/></svg>')
        return svg_to_image(svg, size)

    # ----- vector -> SVG -----
    def render_vector(self, node, size):
        vw = float(attr(node, 'viewportWidth', '108'))
        vh = float(attr(node, 'viewportHeight', '108'))
        alpha = float(attr(node, 'alpha', '1'))
        self._defs = []
        body = ''.join(self.vector_child(c) for c in node.children)
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" '
               f'height="{size}" viewBox="0 0 {vw} {vh}">'
               f'<defs>{"".join(self._defs)}</defs>'
               f'<g opacity="{alpha}">{body}</g></svg>')
        return svg_to_image(svg, size)

    def vector_child(self, node):
        if node.tag == 'group':
            tx = float(attr(node, 'translateX', '0'))
            ty = float(attr(node, 'translateY', '0'))
            px = float(attr(node, 'pivotX', '0'))
            py = float(attr(node, 'pivotY', '0'))
            sx = float(attr(node, 'scaleX', '1'))
            sy = float(attr(node, 'scaleY', '1'))
            rot = float(attr(node, 'rotation', '0'))
            transform = (f"translate({tx + px} {ty + py}) rotate({rot}) "
                         f"scale({sx} {sy}) translate({-px} {-py})")
            inner = ''.join(self.vector_child(c) for c in node.children)
            return f'<g transform="{transform}">{inner}</g>'
        if node.tag == 'path':
            d = attr(node, 'pathData', '')
            if not d:
                return ''
            parts = [f'd="{d}"']
            fill = attr(node, 'fillColor')
            fill_alpha = float(attr(node, 'fillAlpha', '1'))
            if fill:
                got = self.resolve_value(fill)
                if got and got[0] == 'gradient':
                    defs, ref = self.gradient_svg(got[1], 108, 108)
                    self._defs.append(defs)
                    parts.append(f'fill="{ref}"')
                    if fill_alpha < 1:
                        parts.append(f'fill-opacity="{fill_alpha}"')
                elif got and got[0] == 'color':
                    c, a = svg_color(got[1])
                    parts.append(f'fill="{c}"')
                    parts.append(f'fill-opacity="{a * fill_alpha}"')
                else:
                    parts.append('fill="none"')
            else:
                parts.append('fill="none"')
            # Icon glyphs cut eyes/mouths as subpaths; evenodd renders
            # those holes the way the launcher shows them.
            if attr(node, 'fillType') not in ('0', 'nonZero'):
                parts.append('fill-rule="evenodd"')
            stroke = attr(node, 'strokeColor')
            if stroke:
                got = self.resolve_value(stroke)
                if got and got[0] == 'color':
                    c, a = svg_color(got[1])
                    sw = float(attr(node, 'strokeWidth', '1'))
                    sa = float(attr(node, 'strokeAlpha', '1'))
                    parts.append(f'stroke="{c}" stroke-opacity="{a * sa}" '
                                 f'stroke-width="{sw}"')
                    cap = attr(node, 'strokeLineCap')
                    if cap in ('1', 'round'):
                        parts.append('stroke-linecap="round"')
                    elif cap in ('2', 'square'):
                        parts.append('stroke-linecap="square"')
                    join = attr(node, 'strokeLineJoin')
                    if join in ('1', 'round'):
                        parts.append('stroke-linejoin="round"')
                    elif join in ('2', 'bevel'):
                        parts.append('stroke-linejoin="bevel"')
            return f'<path {" ".join(parts)}/>'
        if node.tag == 'clip-path':
            self.warnings.append("clip-path ignored")
            return ''
        return ''.join(self.vector_child(c) for c in node.children)


def svg_to_image(svg, size):
    import io
    png = cairosvg.svg2png(bytestring=svg.encode(), output_width=size,
                           output_height=size)
    return Image.open(io.BytesIO(png)).convert('RGBA')


def extract(apk_path, pkg=None, out=None):
    apk = Apk(apk_path)
    pkg = pkg or apk.pkg
    if not apk.icon_path:
        raise SystemExit(f"{apk_path}: no launcher icon in badging")
    renderer = Renderer(apk)
    im = renderer.render_file(apk.icon_path, SIZE)
    if im.size != (SIZE, SIZE):
        im = im.resize((SIZE, SIZE), Image.LANCZOS)
    out = Path(out) if out else HERE / "icons" / f"{pkg}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out)
    for w in renderer.warnings:
        print(f"  warn: {w}")
    print(f"{pkg}: {apk.icon_path} -> {out} ({out.stat().st_size} B)")
    return out


def main():
    args = sys.argv[1:]
    if args and args[0] == '--all':
        catalog = json.loads((HERE / "catalog.json").read_text())
        failed = []
        for app in catalog['apps']:
            apk_name = app['downloadUrl'].rsplit('/', 1)[-1]
            apk_path = HERE / "apks" / apk_name
            if not apk_path.exists():
                # NobiStore self: newest local build
                cands = sorted(HERE.parent.glob("NobiStore-v*.apk"))
                apk_path = cands[-1] if app['pkg'] == 'com.nobi.store' \
                    and cands else apk_path
            if not apk_path.exists():
                print(f"{app['pkg']}: APK missing ({apk_name}) — skipped")
                failed.append(app['pkg'])
                continue
            try:
                extract(apk_path, app['pkg'])
            except Exception as e:
                print(f"{app['pkg']}: FAILED {e}")
                failed.append(app['pkg'])
        if failed:
            raise SystemExit(f"failed: {', '.join(failed)}")
        return
    if not args:
        raise SystemExit(__doc__)
    apk_path = args[0]
    pkg = None
    out = None
    rest = args[1:]
    while rest:
        if rest[0] == '-o':
            out = rest[1]
            rest = rest[2:]
        else:
            pkg = rest[0]
            rest = rest[1:]
    extract(apk_path, pkg, out)


if __name__ == '__main__':
    main()
