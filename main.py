import sys
import gi

gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')

from gi.repository import Gtk, Adw, Gdk, Gio
from moss.ui.main_window import MainWindow

class MossApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id='com.kraii.moss',
                         flags=0)

    def do_activate(self):
        # Load CSS
        # Load CSS from file
        css_provider = Gtk.CssProvider()
        css_file = Gio.File.new_for_path("style.css")
        
        # If running from a different dir, you might want to resolve path relative to __file__
        # For now, assuming CWD or simple relative path
        import os
        base_dir = os.path.dirname(os.path.abspath(__file__))
        css_path = os.path.join(base_dir, "style.css")
        
        try:
            css_provider.load_from_path(css_path)
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(), 
                css_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
        except Exception as e:
            print(f"Failed to load CSS: {e}")

        # Initialize Style Manager
        style_manager = Adw.StyleManager.get_default()
        style_manager.set_color_scheme(Adw.ColorScheme.PREFER_DARK) # Optional: User preference or default
        
        win = self.props.active_window
        if not win:
            win = MainWindow(application=self)
        win.present()

def main():
    app = MossApp()
    return app.run(sys.argv)

if __name__ == '__main__':
    sys.exit(main())
