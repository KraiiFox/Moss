import re
import io
import time
import os
import platform
import socket
import getpass
import gi
gi.require_version('GdkPixbuf', '2.0')
gi.require_version('Gdk', '4.0')
from gi.repository import GdkPixbuf, Gdk

# Check for Rsvg availability
try:
    import gi
    gi.require_version('Rsvg', '2.0')
    from gi.repository import Rsvg
    HAS_RSVG = True
except Exception:
    HAS_RSVG = False

import matplotlib
matplotlib.use('Agg')
matplotlib.rcParams['mathtext.fontset'] = 'cm'
import matplotlib.pyplot as plt

def render_latex_as_pixbuf(latex, dpi=110, font_size=12, color="black"):
    """
    Renders LaTeX string to a GdkPixbuf using Matplotlib.
    Uses SVG for crisp rendering if available, otherwise falls back to PNG.
    Handles 'aligned' environment by stitching and 'boxed' by stripping.
    """
    if not latex or not latex.strip():
        return None

    # 1. Clean up and Pre-process
    latex_clean = latex.replace('\n', ' ').strip()
    latex_clean = latex_clean.replace('#', r'\#')
    
    # Handle \boxed fallback (stripping it) - Regex to handle optional spaces
    # \boxed{content} -> {content}
    if r'\boxed' in latex_clean:
         latex_clean = re.sub(r'\\boxed\s*\{', '{', latex_clean)
         
    # Handle \displaystyle (not supported by mathtext or causes issues)
    if r'\displaystyle' in latex_clean:
         latex_clean = re.sub(r'\\displaystyle\s*', '', latex_clean)
         
    # 2. Check for 'aligned' environment
    # Regex to find \begin{aligned}...\end{aligned}
    if r'\begin{aligned}' in latex_clean:
        return _render_aligned(latex_clean, dpi, font_size, color)

    # 3. Standard Render
    return _render_single_latex(latex_clean, dpi, font_size, color)

def _render_single_latex(latex, dpi, font_size, color):
    """Render a single LaTeX expression to pixbuf using SVG or PNG."""
    try:
        fig = plt.figure(figsize=(0.01, 0.01))
        fig.text(0, 0, f"${latex}$", fontsize=font_size, color=color)
        
        buf = io.BytesIO()
        
        if HAS_RSVG:
            # Use SVG for crisp, scaleable rendering
            fig.savefig(buf, format='svg', transparent=True, bbox_inches='tight', pad_inches=0.05)
            plt.close(fig)
            
            buf.seek(0)
            svg_data = buf.getvalue()
            
            # Scale SVG by DPI factor (base is 72 DPI for SVG)
            scale = dpi / 72.0
            handle = Rsvg.Handle.new_from_data(svg_data)
            
            # Get intrinsic size and scale
            success, width, height = handle.get_intrinsic_size_in_pixels()
            if not success:
                width, height = 100, 30  # fallback
            
            scaled_width = int(width * scale)
            scaled_height = int(height * scale)
            
            # Create a Cairo surface and render
            import cairo
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, scaled_width, scaled_height)
            ctx = cairo.Context(surface)
            ctx.scale(scale, scale)
            
            # Create viewport for rendering
            viewport = Rsvg.Rectangle()
            viewport.x = 0
            viewport.y = 0
            viewport.width = width
            viewport.height = height
            handle.render_document(ctx, viewport)
            
            # Convert Cairo surface to GdkPixbuf
            surface.flush()
            data = bytes(surface.get_data())
            
            # Cairo uses BGRA, GdkPixbuf expects RGBA
            pixbuf = GdkPixbuf.Pixbuf.new_from_data(
                data,
                GdkPixbuf.Colorspace.RGB,
                True,
                8,
                scaled_width,
                scaled_height,
                surface.get_stride()
            )
            
            # Fix byte order (BGRA -> RGBA) by copying
            fixed_pixbuf = pixbuf.copy()
            return fixed_pixbuf
        else:
            # Fallback to PNG
            fig.savefig(buf, dpi=dpi, format='png', transparent=True, bbox_inches='tight', pad_inches=0.05)
            plt.close(fig)
            
            buf.seek(0)
            loader = GdkPixbuf.PixbufLoader.new_with_type('png')
            loader.write(buf.getvalue())
            loader.close()
            return loader.get_pixbuf()
            
    except Exception as e:
        print(f"Render Error for: {latex} -> {e}")
        return None

def _render_aligned(latex, dpi, font_size, color):
    """
    Splits aligned block and renders line by line.
    """
    # Extract content inside aligned
    match = re.search(r'\\begin\{aligned\}(.*?)\\end\{aligned\}', latex, re.DOTALL)
    if not match:
        return _render_single_latex(latex, dpi, font_size, color)
        
    content = match.group(1)
    
    # Split by \\ (newlines in latex)
    # We need to handle optional spacing like \\[6pt]
    lines = re.split(r'\\\\(?:\[.*?\])?', content)
    
    rendered_parts = []
    
    # Render loop
    for line in lines:
        line = line.strip()
        if not line: continue
        
        # Remove alignment characters '&'
        clean_line = line.replace('&', '')
        
        pix = _render_single_latex(clean_line, dpi, font_size, color)
        if pix:
            rendered_parts.append(pix)
            
    if not rendered_parts:
        return None
        
    # Stitch
    return _stitch_pixbufs(rendered_parts, spacing=int(dpi/20))

def _stitch_pixbufs(pixbufs, spacing=4):
    if not pixbufs:
        return None
        
    width = max(p.get_width() for p in pixbufs)
    height = sum(p.get_height() for p in pixbufs) + spacing * (len(pixbufs) - 1)
    
    # New Pixbuf with alpha
    dest = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, width, height)
    dest.fill(0x00000000)
    
    y = 0
    for p in pixbufs:
        # Center align: x = (total_width - img_width) / 2
        x = (width - p.get_width()) // 2
        p.copy_area(0, 0, p.get_width(), p.get_height(), dest, x, y)
        y += p.get_height() + spacing
        
    return dest


def get_relative_time(timestamp):
    """Returns a relative time string (e.g. '2m ago', 'Yesterday')."""
    if not timestamp:
        return ""
        
    diff = time.time() - timestamp
    
    if diff < 60:
        return "Just now"
    elif diff < 3600:
        return f"{int(diff // 60)}m ago"
    elif diff < 86400:
        return f"{int(diff // 3600)}h ago"
    elif diff < 604800:
        return f"{int(diff // 86400)}d ago"
    else:
        # Date format
        return time.strftime("%b %d", time.localtime(timestamp))

def get_placeholder_data():
    """Returns a dictionary of current values for placeholders."""
    now = time.localtime()
    return {
        "%TIME%": time.strftime("%H:%M:%S", now),
        "%DATE%": time.strftime("%Y-%m-%d", now),
        "%OS%": platform.system(),
        "%USERNAME%": getpass.getuser(),
        "%HOSTNAME%": socket.gethostname(),
        "%PLATFORM%": platform.platform(),
    }

def parse_placeholders(text):
    """Replaces placeholders in text with current values."""
    if not text:
        return ""
    
    data = get_placeholder_data()
    for placeholder, value in data.items():
        text = text.replace(placeholder, str(value))
    return text
