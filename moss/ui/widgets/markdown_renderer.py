"""
Markdown to GTK Widget Renderer using Mistune AST.

This module replaces the old HTML-parsing approach with direct AST-to-widget conversion.
"""

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gtk, Pango, Gdk, GLib, Adw

import re
import mistune
from pygments import highlight
from pygments.lexers import get_lexer_by_name, guess_lexer
from pygments.formatters import PangoMarkupFormatter

from moss.utils.utils import render_latex_as_pixbuf


class ASTRenderer:
    """Renders mistune AST nodes to GTK widgets."""
    
    def __init__(self, streaming=False):
        self.streaming = streaming
        self.list_stack = []  # Track nested list counters
    
    def render(self, tokens):
        """Main render entry point. Returns a Gtk.Box containing all rendered content."""
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        # Prevent vertical expansion that causes whitespace
        root.set_valign(Gtk.Align.START)
        root.set_vexpand(False)
        
        for token in tokens:
            widget = self.render_token(token)
            if widget:
                # Ensure each child widget doesn't expand vertically either
                widget.set_valign(Gtk.Align.START)
                widget.set_vexpand(False)
                root.append(widget)
        
        return root
    
    def render_token(self, token):
        """Dispatch to appropriate handler based on token type."""
        token_type = token['type']
        handler = getattr(self, f'render_{token_type}', None)
        
        if handler:
            return handler(token)
        else:
            # Fallback: render as text
            text = token.get('raw', token.get('text', ''))
            if text:
                return self._create_label(text)
            return None
    
    def render_paragraph(self, token):
        """Render a paragraph with inline formatting."""
        children = token.get('children', [])
        
        # Check if any child is math - if so, we need widget-based rendering
        has_math = any(c.get('type') in ('inline_math', 'block_math') for c in children)
        
        if has_math:
            # Use a flow box for mixed text/math content
            return self._render_mixed_paragraph(children)
        else:
            markup = self._render_inline_children(children)
            return self._create_label(markup, use_markup=True)
    
    def _render_mixed_paragraph(self, children):
        """Render paragraph with embedded math widgets."""
        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        
        # Accumulate text parts, flush when we hit math
        text_parts = []
        
        for child in children:
            child_type = child.get('type')
            
            if child_type == 'inline_math':
                # Flush accumulated text
                if text_parts:
                    text = ''.join(text_parts)
                    if text.strip():
                        label = self._create_label(text, use_markup=True)
                        container.append(label)
                    text_parts = []
                
                # Render inline math
                widget = self._render_math(child.get('raw', ''), is_block=False)
                if widget:
                    container.append(widget)
                    
            elif child_type == 'block_math':
                # Flush accumulated text
                if text_parts:
                    text = ''.join(text_parts)
                    if text.strip():
                        label = self._create_label(text, use_markup=True)
                        container.append(label)
                    text_parts = []
                
                # Render block math
                widget = self._render_math(child.get('raw', ''), is_block=True)
                if widget:
                    container.append(widget)
            else:
                # Accumulate text
                text_parts.append(self._render_single_inline(child))
        
        # Flush remaining text
        if text_parts:
            text = ''.join(text_parts)
            if text.strip():
                label = self._create_label(text, use_markup=True)
                container.append(label)
        
        return container
    
    def _render_math(self, latex, is_block=False):
        """Render LaTeX math to a widget."""
        if not latex or not latex.strip():
            return None
        
        try:
            # Get color based on theme
            color = "black"
            try:
                style_manager = Adw.StyleManager.get_default()
                if style_manager.get_dark():
                    color = "white"
            except Exception:
                pass
            
            pixbuf = render_latex_as_pixbuf(
                latex.strip(),
                dpi=120 if is_block else 110,
                font_size=14 if is_block else 12,
                color=color
            )
            
            if pixbuf:
                texture = Gdk.Texture.new_for_pixbuf(pixbuf)
                picture = Gtk.Picture.new_for_paintable(texture)
                picture.set_can_shrink(False)
                
                if is_block:
                    picture.set_halign(Gtk.Align.CENTER)
                    picture.set_margin_top(8)
                    picture.set_margin_bottom(8)
                else:
                    picture.set_halign(Gtk.Align.START)
                    picture.set_margin_top(2)
                    picture.set_margin_bottom(2)
                
                return picture
            else:
                # Fallback to text
                label = Gtk.Label(xalign=0, wrap=True)
                label.add_css_class("dim-label")
                label.set_text(f"${latex}$")
                return label
                
        except Exception as e:
            print(f"Math rendering error: {e}")
            label = Gtk.Label(xalign=0, wrap=True)
            label.add_css_class("dim-label")
            label.set_text(f"${latex}$")
            return label
    
    def render_inline_math(self, token):
        """Render standalone inline math."""
        return self._render_math(token.get('raw', ''), is_block=False)
    
    def render_block_math(self, token):
        """Render standalone block math."""
        return self._render_math(token.get('raw', ''), is_block=True)
    
    def render_heading(self, token):
        """Render a heading (h1-h6)."""
        level = token.get('attrs', {}).get('level', 1)
        children = token.get('children', [])
        text = self._render_inline_children(children)
        
        label = Gtk.Label(xalign=0, wrap=True)
        label.set_selectable(True)
        
        # Scale font based on heading level
        sizes = {1: 'xx-large', 2: 'x-large', 3: 'large', 4: 'medium', 5: 'small', 6: 'small'}
        size = sizes.get(level, 'medium')
        
        try:
            label.set_markup(f'<span size="{size}" weight="bold">{text}</span>')
        except Exception:
            label.set_text(text)
        
        return label
    
    def render_code_block(self, token):
        """Render a fenced code block with syntax highlighting."""
        code = token.get('raw', '')
        info = token.get('attrs', {}).get('info', '')
        language = info.split()[0] if info else None
        
        # Container with overlay for copy button
        overlay = Gtk.Overlay()
        overlay.add_css_class("code-block-container")
        
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        scroll.set_propagate_natural_height(True)
        scroll.set_propagate_natural_width(False)
        scroll.set_min_content_width(100)
        
        label = Gtk.Label(xalign=0)
        label.add_css_class("code-block")
        label.set_selectable(True)
        
        # Syntax highlighting
        if self.streaming:
            escaped = GLib.markup_escape_text(code)
            label.set_markup(f"<tt>{escaped}</tt>")
        else:
            try:
                lexer = None
                if language:
                    try:
                        lexer = get_lexer_by_name(language)
                    except Exception:
                        pass
                
                if not lexer:
                    try:
                        lexer = guess_lexer(code)
                    except Exception:
                        lexer = get_lexer_by_name("text")
                
                formatter = PangoMarkupFormatter()
                markup = highlight(code, lexer, formatter)
                label.set_markup(f"<tt>{markup}</tt>")
            except Exception:
                escaped = GLib.markup_escape_text(code)
                label.set_markup(f"<tt>{escaped}</tt>")
        
        scroll.set_child(label)
        overlay.set_child(scroll)
        
        # Copy button
        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        btn_box.set_halign(Gtk.Align.END)
        btn_box.set_valign(Gtk.Align.START)
        btn_box.set_margin_top(4)
        btn_box.set_margin_end(4)
        
        btn_copy = Gtk.Button(icon_name="edit-copy-symbolic")
        btn_copy.add_css_class("flat")
        btn_copy.add_css_class("code-copy-button")
        btn_copy.set_tooltip_text("Copy Code")
        btn_copy.connect("clicked", lambda b: self._copy_text(code, b))
        
        btn_box.append(btn_copy)
        overlay.add_overlay(btn_box)
        
        return overlay
    
    def render_block_code(self, token):
        """Render indented code block (alias for code_block)."""
        return self.render_code_block(token)
    
    def render_list(self, token):
        """Render ordered or unordered list."""
        children = token.get('children', [])
        ordered = token.get('attrs', {}).get('ordered', False)
        
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.set_margin_start(20)
        
        # Track list type for numbering
        if ordered:
            self.list_stack.append({'type': 'ol', 'count': 1})
        else:
            self.list_stack.append({'type': 'ul'})
        
        for child in children:
            item_widget = self.render_token(child)
            if item_widget:
                box.append(item_widget)
        
        self.list_stack.pop()
        return box
    
    def render_list_item(self, token):
        """Render a list item."""
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        row.set_valign(Gtk.Align.START)
        
        # Marker
        prefix = "•"
        if self.list_stack:
            current = self.list_stack[-1]
            if current['type'] == 'ol':
                prefix = f"{current['count']}."
                current['count'] += 1
        
        marker = Gtk.Label(label=prefix, xalign=0, yalign=0)
        marker.set_valign(Gtk.Align.START)
        marker.add_css_class("list-marker")
        row.append(marker)
        
        # Content
        content_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        
        children = token.get('children', [])
        for child in children:
            widget = self.render_token(child)
            if widget:
                content_box.append(widget)
        
        row.append(content_box)
        return row
    
    def render_table(self, token):
        """Render a table."""
        # ScrolledWindow for horizontal scrolling when table exceeds parent width
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        scroll.set_valign(Gtk.Align.START)
        # Natural content width, parent constrains max
        scroll.set_halign(Gtk.Align.START)
        scroll.set_vexpand(False)
        # This allows natural width up to parent's available space
        scroll.set_propagate_natural_width(True)
        scroll.set_propagate_natural_height(True)
        
        grid = Gtk.Grid(column_spacing=16, row_spacing=4)
        grid.add_css_class("rich-table")
        
        children = token.get('children', [])
        row_idx = 0
        
        for child in children:
            if child['type'] == 'table_head':
                row_idx = self._render_table_head(grid, child, row_idx)
            elif child['type'] == 'table_body':
                row_idx = self._render_table_body(grid, child, row_idx)
        
        scroll.set_child(grid)
        return scroll
    
    def _render_table_head(self, grid, head, row_idx):
        """Render table header row."""
        cells = head.get('children', [])
        
        for col_idx, cell in enumerate(cells):
            if cell['type'] == 'table_cell':
                cell_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                cell_box.set_valign(Gtk.Align.START)
                cell_box.add_css_class("table-header")
                
                cell_children = cell.get('children', [])
                text = self._render_inline_children(cell_children)
                
                label = Gtk.Label(xalign=0, wrap=False)
                label.set_selectable(True)
                
                try:
                    label.set_markup(text)
                except Exception:
                    label.set_text(text)
                
                cell_box.append(label)
                grid.attach(cell_box, col_idx, row_idx, 1, 1)
        
        return row_idx + 1
    
    def _render_table_body(self, grid, body, start_row):
        """Render table body rows."""
        children = body.get('children', [])
        row_idx = start_row
        
        for row in children:
            if row['type'] == 'table_row':
                cells = row.get('children', [])
                for col_idx, cell in enumerate(cells):
                    cell_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                    cell_box.set_valign(Gtk.Align.START)
                    cell_box.add_css_class("table-cell")
                    
                    cell_children = cell.get('children', [])
                    text = self._render_inline_children(cell_children)
                    
                    label = Gtk.Label(xalign=0, wrap=False)
                    label.set_selectable(True)
                    
                    try:
                        label.set_markup(text)
                    except Exception:
                        label.set_text(text)
                    
                    cell_box.append(label)
                    grid.attach(cell_box, col_idx, row_idx, 1, 1)
                
                row_idx += 1
        
        return row_idx
    
    def render_block_quote(self, token):
        """Render a blockquote."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.set_margin_start(16)
        box.add_css_class("blockquote")
        
        # Add left border effect via CSS or box styling
        children = token.get('children', [])
        for child in children:
            widget = self.render_token(child)
            if widget:
                box.append(widget)
        
        return box
    
    def render_thematic_break(self, token):
        """Render a horizontal rule."""
        sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        sep.set_margin_top(8)
        sep.set_margin_bottom(8)
        return sep
    
    def render_block_text(self, token):
        """Render block text (used in list items)."""
        children = token.get('children', [])
        
        # Check for math in block text too
        has_math = any(c.get('type') in ('inline_math', 'block_math') for c in children)
        
        if has_math:
            return self._render_mixed_paragraph(children)
        else:
            markup = self._render_inline_children(children)
            return self._create_label(markup, use_markup=True)
    
    def render_newline(self, token):
        """Render a newline (blank space)."""
        return None  # Skip pure newlines
    
    # --- Inline rendering helpers ---
    
    def _render_single_inline(self, child):
        """Render a single inline element to markup string."""
        child_type = child.get('type')
        
        if child_type == 'text':
            text = child.get('raw', '')
            return GLib.markup_escape_text(text)
        
        elif child_type == 'strong':
            inner = self._render_inline_children(child.get('children', []))
            return f"<b>{inner}</b>"
        
        elif child_type == 'emphasis':
            inner = self._render_inline_children(child.get('children', []))
            return f"<i>{inner}</i>"
        
        elif child_type == 'codespan':
            code = child.get('raw', '')
            escaped = GLib.markup_escape_text(code)
            return f"<tt>{escaped}</tt>"
        
        elif child_type == 'link':
            url = child.get('attrs', {}).get('url', '')
            inner = self._render_inline_children(child.get('children', []))
            escaped_url = GLib.markup_escape_text(url)
            return f'<a href="{escaped_url}">{inner}</a>'
        
        elif child_type == 'linebreak':
            return "\n"
        
        elif child_type == 'softbreak':
            return " "
        
        elif child_type == 'strikethrough':
            inner = self._render_inline_children(child.get('children', []))
            return f"<s>{inner}</s>"
        
        else:
            # Fallback
            text = child.get('raw', child.get('text', ''))
            if text:
                return GLib.markup_escape_text(text)
            return ''
    
    def _render_inline_children(self, children):
        """Convert inline children to Pango markup string (skips math)."""
        parts = []
        
        for child in children:
            child_type = child.get('type')
            
            # Skip math nodes (they need widget rendering, not markup)
            if child_type in ('inline_math', 'block_math'):
                # Placeholder for math (won't look right but won't break)
                raw = child.get('raw', '')
                parts.append(f"[math: {GLib.markup_escape_text(raw)}]")
            else:
                parts.append(self._render_single_inline(child))
        
        return ''.join(parts)
    
    def _create_label(self, text, use_markup=False):
        """Create a standard label widget."""
        label = Gtk.Label(xalign=0, wrap=True)
        label.set_selectable(True)
        label.set_max_width_chars(80)
        
        if use_markup:
            try:
                label.set_markup(text)
            except Exception as e:
                print(f"Markup error: {e}")
                label.set_text(text)
        else:
            label.set_text(text)
        
        return label
    
    def _copy_text(self, text, btn=None):
        """Copy text to clipboard."""
        display = Gdk.Display.get_default()
        if display:
            clipboard = display.get_clipboard()
            clipboard.set(text)
            if btn:
                root = btn.get_root()
                if root and hasattr(root, "add_toast"):
                    root.add_toast("Code copied")


def render_markdown_to_widget(text, streaming=False):
    """
    Main entry point: Convert markdown text to a GTK widget tree.
    
    Args:
        text: Markdown text to render
        streaming: If True, use simpler rendering (for real-time updates)
    
    Returns:
        Gtk.Box containing the rendered content
    """
    if not text:
        return Gtk.Box()
    
    # Preprocess: normalize LaTeX delimiters
    text = _normalize_latex_delimiters(text)
    
    # Preprocess: fix list indentation
    text = _fix_list_indentation(text)
    
    # Parse to AST with math plugin (built-in)
    md = mistune.create_markdown(
        renderer=None,
        plugins=['strikethrough', 'table', 'math']
    )
    tokens = md(text)
    
    # Render AST to widgets
    renderer = ASTRenderer(streaming=streaming)
    root = renderer.render(tokens)
    
    return root


def _normalize_latex_delimiters(text):
    r"""
    Convert alternative LaTeX delimiters to standard $ syntax.
    
    Converts:
        \[...\] -> $$...$$  (block math)
        \(...\) -> $...$    (inline math)
    """
    if not text:
        return ""
    
    # Convert \[...\] to $$...$$ (block math)
    # Use DOTALL so . matches newlines within the block
    text = re.sub(r'\\\[(.+?)\\\]', r'$$\1$$', text, flags=re.DOTALL)
    
    # Convert \(...\) to $...$ (inline math)
    text = re.sub(r'\\\((.+?)\\\)', r'$\1$', text, flags=re.DOTALL)
    
    return text


def _fix_list_indentation(text):
    """Normalize list indentation for proper nesting."""
    if not text:
        return ""
    
    text = re.sub(r'[ \t]+\n', '\n', text)
    return re.sub(r'^(\s{2,3})([*+-] |\d+\. )', r'    \2', text, flags=re.MULTILINE)
