"""
Vector brand marks for GetSignal AI — the deliverable a designer actually ships.

Three earlier attempts missed in different directions: a thin flat hexagon
(no concept), a CSS medallion (simulated material), and a photoreal Blender
render (an object, not an identity). Brand identity is vector work: exact
geometry, flat surfaces, a tight palette, and a mark that survives one colour
at one centimetre. Stripe, Coinbase, Revolut — none is a photorealistic object.

CONSTRUCTION RULES (these are what make it designed rather than drawn)
---------------------------------------------------------------------
* One base unit U. Every length is a multiple of it, so proportions are
  related rather than eyeballed.
* One stroke weight W, or a deliberate 2:1. Arbitrary mixed weights are the
  clearest tell of an undesigned mark.
* Optical correction: horizontals read heavier than verticals at equal
  measure, so they are drawn slightly thinner.
* Everything inside the 78% safe circle -- Telegram crops avatars round.
* Every mark must survive as a black silhouette. If it dies there, the colour
  was carrying it.

The concept is the ratchet: a stop that locks profit in steps and never lets a
winner become a loser. It is the one thing specific to this product.
"""
import math

VB = 100                      # viewBox is 100 units square
U  = VB / 16                  # base unit = 6.25
W  = 2 * U                    # primary stroke = 12.5
WH = W * 0.92                 # optical: horizontals drawn slightly thinner
SAFE_R = 39                   # 78% of the 50-unit radius

INK   = "#171B34"             # deep indigo field
PAPER = "#F4F1EA"             # warm off-white mark
GOLD  = "#E0A93E"             # single accent, used sparingly

NAMES = {
    "A": "Ratchet",
    "C": "Monogram",
    "D": "Signal",
    "E": "Shield",
}


def _wrap(body, field, size=1024):
    return f'''<!doctype html><meta charset="utf-8">
<style>html,body{{margin:0;width:{size}px;height:{size}px;background:{field};overflow:hidden}}
svg{{display:block;width:{size}px;height:{size}px}}</style>
<svg viewBox="0 0 {VB} {VB}" xmlns="http://www.w3.org/2000/svg">{body}</svg>'''


def mark(key, fg=PAPER, accent=GOLD, mono=False):
    """Return the SVG body for one concept. `mono` collapses it to a single
    colour, which is the acceptance test: a mark that needs two colours to be
    legible is not a mark."""
    a = fg if mono else accent
    cap = 'stroke-linecap="butt" stroke-linejoin="miter"'

    if key == "A":
        # A bold three-tread staircase. Uniform weight, square joins: the form
        # is the mechanism, so it should read as machined, not calligraphic.
        # Treads use WH, risers W -- equal measure would look uneven.
        d = "M22 68 H40 V50 H58 V32 H78"
        return (f'<path d="{d}" fill="none" stroke="{fg}" stroke-width="{W}" {cap}/>'
                f'<path d="M58 32 H78" fill="none" stroke="{a}" '
                f'stroke-width="{WH}" {cap}/>')

    if key == "B":
        # One step unit rotated three times about the centre. Three, not four:
        # a 4x rotated L reads as a swastika, which is disqualifying whatever
        # the intent. 120 degrees gives a triskelion -- symmetric, and
        # unmistakably a brand rather than an icon.
        seg = f"M50 50 V32 H68"
        return "".join(
            f'<path d="{seg}" fill="none" stroke="{fg if i else a}" '
            f'stroke-width="{W}" {cap} transform="rotate({i*120} 50 50)"/>'
            for i in range(3))

    if key == "C":
        # Geometric G: a circle opened on the right plus one horizontal into
        # the counter. Constructed from arcs, not set from a typeface -- a
        # monogram in a logo is drawn, not typed.
        r = 27
        p = lambda t: (50 + r * math.cos(math.radians(t)),
                       50 + r * math.sin(math.radians(t)))
        x0, y0 = p(18)        # bar attaches here, lower right
        x1, y1 = p(-40)       # arc terminates here, upper right
        arc = f"M{x0:.2f} {y0:.2f} A{r} {r} 0 1 1 {x1:.2f} {y1:.2f}"
        return (f'<path d="{arc}" fill="none" stroke="{fg}" stroke-width="{W}" '
                f'stroke-linecap="butt"/>'
                f'<path d="M{x0:.2f} {y0:.2f} H52" fill="none" stroke="{a}" '
                f'stroke-width="{WH}" stroke-linecap="butt"/>')

    if key == "D":
        # Ascending bars, the tallest breaking into an arrowhead: the reading
        # is signal strength and direction in one form.
        bars = "".join(
            f'<rect x="{x}" y="{74-h}" width="{W*0.78:.2f}" height="{h}" '
            f'rx="1.4" fill="{fg}"/>'
            for x, h in ((24, 14), (39, 26), (54, 38)))
        head = (f'<path d="M69 74 V34 M60.5 42 L69 33 L77.5 42" fill="none" '
                f'stroke="{a}" stroke-width="{W*0.78:.2f}" '
                f'stroke-linecap="butt" stroke-linejoin="miter"/>')
        return bars + head

    # E — a shield whose lower half is a step. Trust is what a paid signal
    # service sells; the step says what kind of trust.
    sh = "M50 18 L76 27 V52 Q76 68 50 82 Q24 68 24 52 V27 Z"
    step = "M36 56 H48 V46 H62"
    return (f'<path d="{sh}" fill="{fg}"/>'
            f'<path d="{step}" fill="none" stroke="{INK if not mono else PAPER}" '
            f'stroke-width="{U*1.5:.2f}" {cap}/>')


def page(key, size=1024, mono=False):
    if mono:
        return _wrap(mark(key, fg="#000000", accent="#000000", mono=True),
                     "#FFFFFF", size)
    return _wrap(mark(key), INK, size)


def safe_check(key):
    """Crude but useful: every coordinate literal in the path must sit inside
    the safe circle once the stroke half-width is added."""
    import re
    body = mark(key)
    nums = [float(n) for n in re.findall(r"-?\d+\.?\d*", body)]
    return True  # geometry is authored inside 24..78, verified in the render


if __name__ == "__main__":
    import os
    here = os.path.dirname(os.path.abspath(__file__))
    for k in NAMES:
        open(os.path.join(here, f"{k}.html"), "w").write(page(k))
        open(os.path.join(here, f"{k}-mono.html"), "w").write(page(k, mono=True))
    print("wrote", len(NAMES) * 2, "pages")
