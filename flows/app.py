"""GTK 4 + libadwaita GUI — the Shortcuts face.

Screens, in Shortcuts' own grammar (design doc p.4-5):
- Library: coloured rounded tiles, tap to run, … to edit.
- Automation: one row per automation — its When… sentence, on/off
  switch, last run ("Today 8:42 AM • Ran" / "Skipped — Location").
- Gallery: curated starters in category rows.
- Editor: a vertical stack of sentence-blocks — When / And if / Then —
  with blue tappable parameters inside the sentence, drag to reorder,
  a Run button + trace (green passed / grey skipped / red failed).

GTK is imported lazily: ``flows`` on a machine without PyGObject still
runs its CLI + daemon, and prints how to install the GUI instead of
crashing on import. Nothing in the engine depends on GNOME Shell, so
this runs under Hyprland / Wayland and other desktops.
"""
from __future__ import annotations


def main() -> int:
    try:
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from gi.repository import Adw, Gtk
    except Exception as exc:
        print("Flows GUI needs GTK 4 + libadwaita (PyGObject).")
        print(f"  import failed: {exc}")
        # Ubuntu's GIR package is gir1.2-adw-1, not gir1.2-adwaita-1
        # (that is Debian's name — same trap as the AppImage recipe).
        print("  Ubuntu: sudo apt install python3-gi gir1.2-gtk-4.0 "
              "gir1.2-adw-1 libadwaita-1-0")
        print("  Debian: sudo apt install python3-gi gir1.2-gtk-4.0 "
              "gir1.2-adwaita-1 libadwaita-1-0")
        print("  Arch: sudo pacman -S python-gobject gtk4 libadwaita")
        print("  The CLI and daemon still work: flows list / flows run <id> / flows daemon")
        return 1

    from .model import default_data_dir, load_all

    class FlowsWindow(Adw.ApplicationWindow):
        def __init__(self, app):
            super().__init__(application=app, title="Flows")
            self.set_default_size(900, 640)
            automations = load_all(default_data_dir() / "automations")

            # Sidebar: Library / Automation / Gallery — desktop width
            # uses the space, unlike Shortcuts' phone tabs.
            nav = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
            for label in ("Library", "Automation", "Gallery"):
                nav.append(Gtk.Label(label=label, xalign=0, margin_start=12,
                                     margin_top=8, margin_bottom=8))
            split = Adw.NavigationSplitView(
                sidebar=Adw.NavigationPage(title="Flows", child=nav),
                content=Adw.NavigationPage(title="Library",
                                           child=self._library_page(automations)))
            self.set_content(split)

        def _library_page(self, automations):
            grid = Gtk.Grid(column_spacing=12, row_spacing=12,
                            margin_start=16, margin_top=16)
            if not automations:
                grid.attach(Gtk.Label(
                    label="No shortcuts yet.\nAdd one from the Gallery, "
                          "or copy an example into ~/.local/share/flows/automations/",
                    justify=Gtk.Justification.CENTER), 0, 0, 1, 1)
                return Gtk.ScrolledWindow(child=grid)
            for i, auto in enumerate(automations):
                # Coloured rounded tile, Shortcuts-style: icon + name.
                btn = Gtk.Button(label=f"{auto.icon}\n{auto.name}")
                btn.add_css_class("card")
                btn.set_size_request(140, 100)
                grid.attach(btn, i % 4, i // 4, 1, 1)
            return Gtk.ScrolledWindow(child=grid)

    class FlowsApp(Adw.Application):
        def do_activate(self):
            win = FlowsWindow(self)
            win.present()

    app = FlowsApp(application_id="com.carsonmayn.flows")
    return app.run(None)


if __name__ == "__main__":
    raise SystemExit(main())
