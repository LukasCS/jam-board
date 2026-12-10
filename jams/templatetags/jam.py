import hashlib

from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

register = template.Library()


@register.simple_tag
def cover(entry, size="block w-full aspect-square"):
    """A cover picture drawn from the entry itself: a small symmetric pixel creature. The same entry always
    gets the same creature, and no file has to be uploaded, stored or moderated."""
    digest = hashlib.sha256(f"{entry.pk}:{entry.title}".encode()).digest()
    bits = "".join(f"{byte:08b}" for byte in digest)
    hue = digest[0] * 360 // 256
    body, shade, back = f"hsl({hue} 70% 60%)", f"hsl({hue} 60% 38%)", f"hsl({(hue + 150) % 360} 35% 18%)"
    cells = [f'<rect width="10" height="10" fill="{back}"/>']
    for y in range(8):
        for x in range(4):
            if bits[y * 4 + x] == "1" or (x == 3 and 1 <= y <= 5):        # the middle is always filled: one body, not crumbs
                colour = shade if bits[64 + y * 4 + x] == "1" else body
                cells.append(f'<rect x="{1 + x}" y="{1 + y}" width="1" height="1" fill="{colour}"/><rect x="{8 - x}" y="{1 + y}" width="1" height="1" fill="{colour}"/>')
    cells.append('<rect x="3" y="4" width="1" height="1" fill="#111"/><rect x="6" y="4" width="1" height="1" fill="#111"/>')
    return format_html('<svg class="{}" viewBox="0 0 10 10" shape-rendering="crispEdges" role="img" aria-label="Cover of {}">{}</svg>', size, entry.title, mark_safe("".join(cells)))


@register.filter
def percent_of_five(score):
    """A score from 1 to 5 as the percentage a bar needs: 1 is an empty bar's start, 5 is full."""
    return round(max(0.0, min(5.0, float(score))) * 20)


@register.filter
def get(mapping, key):
    return mapping.get(key)
