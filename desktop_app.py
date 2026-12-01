from __future__ import annotations

import math
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog
from typing import Any

import app_core
from app_core import (
    ANSWER_MODE_EXPANDED,
    ANSWER_MODE_STRICT,
    APP_ROOT,
    BASE_ROOT,
    ChatHistoryStore,
    DatabaseManager,
    LlamaServerManager,
    ROOT,
    UPDATES_DIR,
    answer_question,
    configure_data_root,
    current_version_info,
    discover_update_packages,
    ensure_structure,
    format_source_reference,
    is_first_run,
    latest_update_package,
    load_config,
    mark_first_run_completed,
    new_session,
    repair_text_encoding,
    seed_data_root_from_base,
    setup_logging,
)


DISPLAY_FONT = "Segoe UI Variable Display"
BODY_FONT = "Segoe UI"


LIGHT_THEME = {
    "bg": "#dfe7f0",
    "panel": "#f7fbff",
    "panel_alt": "#edf3fb",
    "panel_deep": "#e4ebf4",
    "text": "#132033",
    "muted": "#64758a",
    "accent": "#247cff",
    "accent_active": "#166ef0",
    "accent_soft": "#dce9ff",
    "accent_text": "#f8fbff",
    "danger": "#d94b4b",
    "danger_active": "#c43d3d",
    "danger_soft": "#ffdede",
    "danger_text": "#fff9f9",
    "secondary_button": "#eef4fc",
    "secondary_button_active": "#e2ebf8",
    "secondary_text": "#17324d",
    "user_bubble": "#2a7fff",
    "user_bubble_border": "#7fb4ff",
    "user_text": "#f8fbff",
    "assistant_bubble": "#f9fbff",
    "assistant_bubble_border": "#d7e3f1",
    "assistant_text": "#132033",
    "source_bg": "#edf4fc",
    "source_border": "#dbe7f4",
    "input_bg": "#fbfdff",
    "border": "#c8d7e8",
    "border_strong": "#b6cae0",
    "scroll_trough": "#e9f0f8",
    "scroll_thumb": "#c0d2e3",
}


DARK_THEME = {
    "bg": "#0f141b",
    "panel": "#171e28",
    "panel_alt": "#1d2530",
    "panel_deep": "#111821",
    "text": "#eff5ff",
    "muted": "#9fb1c5",
    "accent": "#5ea2ff",
    "accent_active": "#4a8fe8",
    "accent_soft": "#243853",
    "accent_text": "#06111f",
    "danger": "#ff6b6b",
    "danger_active": "#e85b5b",
    "danger_soft": "#4b2a2e",
    "danger_text": "#1b0608",
    "secondary_button": "#222d3a",
    "secondary_button_active": "#2a3849",
    "secondary_text": "#e3eefc",
    "user_bubble": "#317ef7",
    "user_bubble_border": "#5f9cff",
    "user_text": "#f8fbff",
    "assistant_bubble": "#1b2430",
    "assistant_bubble_border": "#314153",
    "assistant_text": "#eff5ff",
    "source_bg": "#202b38",
    "source_border": "#314253",
    "input_bg": "#151c25",
    "border": "#2d3a49",
    "border_strong": "#3c4d60",
    "scroll_trough": "#151d26",
    "scroll_thumb": "#324456",
}


class AgentApp:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("Offline Lehrmittel Agent")
        self._run_first_start_setup()

        ensure_structure()
        self.config = load_config()
        self.logger = setup_logging()
        self.history_store = ChatHistoryStore()
        self.database_manager = DatabaseManager(self.config, self.logger)
        self.database_manager.reload()
        self.server_manager = LlamaServerManager(self.config, self.logger)

        self.root.geometry("1320x860")
        self.root.minsize(1100, 720)

        self.answer_mode_var = tk.StringVar(value=ANSWER_MODE_STRICT)
        self.dark_mode = False
        self.theme = LIGHT_THEME
        self.event_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.current_session = new_session()
        self.sessions = self.history_store.load_all()
        self.is_busy = False
        self.is_canceling = False
        self.is_refreshing = False
        self.last_input_fingerprint = ""
        self.image_refs: list[tk.PhotoImage] = []
        self.database_vars: dict[str, tk.BooleanVar] = {}
        self.model_ready = False
        self.model_warmup_running = False
        self.request_counter = 0
        self.current_request_id: int | None = None
        self.canceled_request_ids: set[int] = set()
        self.input_min_lines = 2
        self.input_max_lines = 8
        self.work_wave_visible = False
        self.work_wave_frame = 0
        self.work_wave_after_id: str | None = None

        self._build_ui()
        self._apply_theme()
        self._load_history_list()
        self._render_database_filters()
        self._load_session(self.current_session)
        self._start_background_tasks()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.deiconify()

    def _sync_app_paths(self) -> None:
        global ROOT, UPDATES_DIR
        ROOT = app_core.ROOT
        UPDATES_DIR = app_core.UPDATES_DIR

    def _run_first_start_setup(self) -> None:
        self._sync_app_paths()
        if not is_first_run():
            return

        default_data_root = BASE_ROOT
        messagebox.showinfo(
            "Willkommen",
            "Willkommen beim Offline Lehrmittel Agent.\n\n"
            "Kurz erklärt:\n"
            "- Links findest du Verlauf, Datenbanken, Updates und den Input-Ordner.\n"
            "- In den Input-Ordner legst du neue PDFs, Texte oder Bilder.\n"
            "- Über Update legst du später ZIP-Dateien wie update_1.0.2_beta.zip ab.\n"
            "- Alles bleibt lokal auf diesem PC.",
            parent=self.root,
        )

        use_default = messagebox.askyesno(
            "Speicherort wählen",
            "Wo sollen Datenbanken, Chatverlauf, Logs, Input-Dateien und Updates gespeichert werden?\n\n"
            f"Vorgeschlagener Ordner:\n{default_data_root}\n\n"
            "Diesen Ordner verwenden?",
            icon="question",
            default="yes",
            parent=self.root,
        )
        data_root = default_data_root
        if not use_default:
            selected = filedialog.askdirectory(
                title="Speicherort für Agent-Daten wählen",
                initialdir=str(default_data_root),
                parent=self.root,
            )
            if selected:
                data_root = Path(selected)

        allow_update_folder = messagebox.askyesno(
            "Update-Ordner einrichten",
            "Darf der Agent den Update-Ordner automatisch am gewählten Speicherort anlegen?\n\n"
            "Dort legst du später Update-ZIP-Dateien hinein. Die ZIPs müssen nicht entpackt werden.",
            icon="question",
            default="yes",
            parent=self.root,
        )

        configure_data_root(data_root)
        self._sync_app_paths()
        ensure_structure()
        seed_data_root_from_base()
        if allow_update_folder:
            UPDATES_DIR.mkdir(parents=True, exist_ok=True)
        mark_first_run_completed(data_root)

        messagebox.showinfo(
            "Einrichtung abgeschlossen",
            f"Der Agent ist eingerichtet.\n\n"
            f"Datenordner:\n{ROOT}\n\n"
            "Du kannst jetzt starten. Viel Spaß beim ersten Release.",
            parent=self.root,
        )

    def _build_ui(self) -> None:
        self.root.grid_columnconfigure(1, weight=1)
        self.root.grid_rowconfigure(0, weight=1)

        self.sidebar = tk.Frame(self.root, width=310, bd=0, highlightthickness=1)
        self.sidebar.grid(row=0, column=0, sticky="nsew", padx=(18, 10), pady=18)
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_rowconfigure(6, weight=1)

        self.title_label = tk.Label(
            self.sidebar,
            text="Mein Agent",
            font=(DISPLAY_FONT, 20, "bold"),
            anchor="w",
        )
        self.title_label.grid(row=0, column=0, sticky="ew", padx=20, pady=(20, 8))

        self.open_input_button = tk.Button(
            self.sidebar,
            text="Input Ordner",
            command=self._open_input_folder,
            cursor="hand2",
            relief="flat",
        )
        self.open_input_button.grid(row=1, column=0, sticky="ew", padx=20, pady=(0, 8))

        self.manage_db_button = tk.Button(
            self.sidebar,
            text="Datenbank hinzufügen/ändern",
            command=self._open_database_manager,
            cursor="hand2",
            relief="flat",
        )
        self.manage_db_button.grid(row=2, column=0, sticky="ew", padx=20, pady=(0, 8))

        self.refresh_button = tk.Button(
            self.sidebar,
            text="Lehrmittel aktualisieren",
            command=self._refresh_materials_manual,
            cursor="hand2",
            relief="flat",
        )
        self.refresh_button.grid(row=3, column=0, sticky="ew", padx=20, pady=(0, 14))

        self.database_section_label = tk.Label(
            self.sidebar,
            text="Aktive Datenbanken",
            font=(BODY_FONT, 10, "bold"),
            anchor="w",
        )
        self.database_section_label.grid(row=4, column=0, sticky="ew", padx=20, pady=(0, 6))

        self.database_frame = tk.Frame(self.sidebar, bd=0, highlightthickness=1)
        self.database_frame.grid(row=5, column=0, sticky="ew", padx=20, pady=(0, 14))

        self.history_list = tk.Listbox(
            self.sidebar,
            activestyle="none",
            borderwidth=0,
            highlightthickness=0,
            selectborderwidth=0,
            exportselection=False,
            font=(BODY_FONT, 10),
        )
        self.history_list.grid(row=6, column=0, sticky="nsew", padx=20, pady=(0, 14))
        self.history_list.bind("<<ListboxSelect>>", self._on_history_select)

        self.history_actions = tk.Frame(self.sidebar)
        self.history_actions.grid(row=7, column=0, sticky="ew", padx=20, pady=(0, 14))
        self.history_actions.grid_columnconfigure(0, weight=1)
        self.history_actions.grid_columnconfigure(1, weight=1)

        self.rename_chat_button = tk.Button(
            self.history_actions,
            text="Umbenennen",
            command=self._rename_selected_chat,
            cursor="hand2",
            relief="flat",
        )
        self.rename_chat_button.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self.delete_chat_button = tk.Button(
            self.history_actions,
            text="Löschen",
            command=self._delete_selected_chat,
            cursor="hand2",
            relief="flat",
        )
        self.delete_chat_button.grid(row=0, column=1, sticky="ew", padx=(6, 0))

        self.sidebar_footer = tk.Frame(self.sidebar)
        self.sidebar_footer.grid(row=8, column=0, sticky="ew", padx=20, pady=(0, 20))
        self.sidebar_footer.grid_columnconfigure(0, weight=1)
        self.sidebar_footer.grid_columnconfigure(1, weight=1)
        self.sidebar_footer.grid_columnconfigure(2, weight=1)

        self.update_button = tk.Button(
            self.sidebar_footer,
            text="Update",
            command=self._open_update_folder,
            cursor="hand2",
            relief="flat",
        )
        self.update_button.grid(row=0, column=0, sticky="ew", padx=(0, 5))

        self.theme_button = tk.Button(
            self.sidebar_footer,
            text="Dunkel",
            command=self._toggle_theme,
            cursor="hand2",
            relief="flat",
        )
        self.theme_button.grid(row=0, column=1, sticky="ew", padx=5)

        self.new_chat_button = tk.Button(
            self.sidebar_footer,
            text="Neues Gespräch",
            command=self._new_chat,
            cursor="hand2",
            relief="flat",
        )
        self.new_chat_button.grid(row=0, column=2, sticky="ew", padx=(5, 0))

        self.main = tk.Frame(self.root)
        self.main.grid(row=0, column=1, sticky="nsew", padx=(0, 18), pady=18)
        self.main.grid_rowconfigure(1, weight=1)
        self.main.grid_columnconfigure(0, weight=1)

        self.header = tk.Frame(self.main, bd=0, highlightthickness=1)
        self.header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        self.header.grid_columnconfigure(0, weight=1)

        self.header_title = tk.Label(
            self.header,
            text="Lehrmittel Chat",
            font=(DISPLAY_FONT, 22, "bold"),
            anchor="w",
        )
        self.header_title.grid(row=0, column=0, sticky="w", padx=(18, 0), pady=16)

        self.mode_frame = tk.Frame(self.header, bd=0, highlightthickness=1)
        self.mode_frame.grid(row=0, column=1, sticky="e", padx=(12, 0), pady=14)

        self.strict_mode_button = tk.Button(
            self.mode_frame,
            text="Strikt",
            command=lambda: self._set_answer_mode(ANSWER_MODE_STRICT),
            cursor="hand2",
            relief="flat",
        )
        self.strict_mode_button.grid(row=0, column=0, sticky="ew")

        self.expanded_mode_button = tk.Button(
            self.mode_frame,
            text="Erweitert",
            command=lambda: self._set_answer_mode(ANSWER_MODE_EXPANDED),
            cursor="hand2",
            relief="flat",
        )
        self.expanded_mode_button.grid(row=0, column=1, sticky="ew")

        self.status_chip = tk.Frame(self.header, bd=0, highlightthickness=1)
        self.status_chip.grid(row=0, column=2, sticky="e", padx=18, pady=14)

        self.status_label = tk.Label(
            self.status_chip,
            text="Bereit.",
            font=(BODY_FONT, 10),
            anchor="e",
        )
        self.status_label.pack(padx=10, pady=6)

        self.chat_panel = tk.Frame(self.main, bd=0, highlightthickness=1)
        self.chat_panel.grid(row=1, column=0, sticky="nsew")
        self.chat_panel.grid_rowconfigure(0, weight=1)
        self.chat_panel.grid_columnconfigure(0, weight=1)

        self.chat_canvas = tk.Canvas(self.chat_panel, highlightthickness=0, borderwidth=0)
        self.chat_scrollbar = tk.Scrollbar(self.chat_panel, orient="vertical", command=self.chat_canvas.yview)
        self.chat_canvas.configure(yscrollcommand=self.chat_scrollbar.set)
        self.chat_canvas.grid(row=0, column=0, sticky="nsew")
        self.chat_scrollbar.grid(row=0, column=1, sticky="ns")

        self.chat_inner = tk.Frame(self.chat_canvas)
        self.chat_window = self.chat_canvas.create_window((0, 0), window=self.chat_inner, anchor="nw")
        self.chat_inner.bind("<Configure>", lambda _: self.chat_canvas.configure(scrollregion=self.chat_canvas.bbox("all")))
        self.chat_canvas.bind("<Configure>", self._on_canvas_resize)
        self.chat_canvas.bind_all("<MouseWheel>", self._on_mousewheel)

        self.input_panel = tk.Frame(self.main, bd=0, highlightthickness=1)
        self.input_panel.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        self.input_panel.grid_columnconfigure(0, weight=1)

        self.work_wave_canvas = tk.Canvas(
            self.input_panel,
            height=20,
            highlightthickness=0,
            borderwidth=0,
            bd=0,
        )
        self.work_wave_canvas.grid(row=0, column=0, columnspan=2, sticky="ew", padx=18, pady=(10, 0))
        self.work_wave_canvas.grid_remove()
        self.work_wave_canvas.bind("<Configure>", lambda _: self._draw_work_wave())

        self.input_box = tk.Text(
            self.input_panel,
            height=self.input_min_lines,
            wrap="word",
            font=(BODY_FONT, 11),
            relief="flat",
            bd=0,
            padx=14,
            pady=14,
        )
        self.input_box.grid(row=1, column=0, sticky="ew", padx=(14, 12), pady=14)
        self.input_box.bind("<Control-Return>", self._send_message_event)
        self.input_box.bind("<KeyRelease>", self._on_input_change)
        self.input_box.bind("<<Paste>>", self._on_input_paste)

        self.send_button = tk.Button(
            self.input_panel,
            text="Senden",
            command=self._send_or_cancel,
            cursor="hand2",
            relief="flat",
            width=14,
        )
        self.send_button.grid(row=1, column=1, sticky="ns", padx=(0, 14), pady=14)

    def _style_card(self, widget: tk.Widget, fill_key: str = "panel", border_key: str = "border") -> None:
        widget.configure(
            bg=self.theme[fill_key],
            bd=0,
            relief="flat",
            highlightthickness=1,
            highlightbackground=self.theme[border_key],
            highlightcolor=self.theme[border_key],
        )

    def _style_button(self, button: tk.Button, kind: str = "secondary") -> None:
        if kind == "primary":
            bg = self.theme["accent"]
            fg = self.theme["accent_text"]
            active_bg = self.theme["accent_active"]
            border = self.theme["accent_soft"]
        elif kind == "danger":
            bg = self.theme["danger"]
            fg = self.theme["danger_text"]
            active_bg = self.theme["danger_active"]
            border = self.theme["danger_soft"]
        else:
            bg = self.theme["secondary_button"]
            fg = self.theme["secondary_text"]
            active_bg = self.theme["secondary_button_active"]
            border = self.theme["border"]

        button.configure(
            bg=bg,
            fg=fg,
            activebackground=active_bg,
            activeforeground=fg,
            bd=0,
            relief="flat",
            highlightthickness=1,
            highlightbackground=border,
            highlightcolor=border,
            font=(BODY_FONT, 10),
            padx=12,
            pady=10,
        )

    def _style_icon_button(self, button: tk.Button, bg: str, fg: str) -> None:
        button.configure(
            bg=bg,
            fg=fg,
            activebackground=bg,
            activeforeground=fg,
            bd=0,
            relief="flat",
            highlightthickness=0,
            font=(BODY_FONT, 9),
            padx=7,
            pady=3,
        )

    def _update_send_button_state(self) -> None:
        if self.is_canceling:
            self._style_button(self.send_button)
            self.send_button.configure(text="Breche ab...", state="disabled")
            return
        if self.is_busy:
            self._style_button(self.send_button, "danger")
            self.send_button.configure(text="Abbrechen", state="normal")
            return
        self._style_button(self.send_button, "primary")
        self.send_button.configure(text="Senden", state="normal")

    def _style_mode_buttons(self) -> None:
        selected = self.answer_mode_var.get()
        for mode, button in (
            (ANSWER_MODE_STRICT, self.strict_mode_button),
            (ANSWER_MODE_EXPANDED, self.expanded_mode_button),
        ):
            active = mode == selected
            button.configure(
                bg=self.theme["accent"] if active else self.theme["secondary_button"],
                fg=self.theme["accent_text"] if active else self.theme["secondary_text"],
                activebackground=self.theme["accent_active"] if active else self.theme["secondary_button_active"],
                activeforeground=self.theme["accent_text"] if active else self.theme["secondary_text"],
                bd=0,
                relief="flat",
                highlightthickness=1,
                highlightbackground=self.theme["accent_soft"] if active else self.theme["border"],
                highlightcolor=self.theme["accent_soft"] if active else self.theme["border"],
                font=(BODY_FONT, 10),
                padx=12,
                pady=7,
            )

    def _start_work_wave(self) -> None:
        if self.work_wave_visible:
            return
        self.work_wave_visible = True
        self.work_wave_frame = 0
        self.work_wave_canvas.grid()
        self._animate_work_wave()

    def _stop_work_wave(self) -> None:
        self.work_wave_visible = False
        if self.work_wave_after_id:
            try:
                self.root.after_cancel(self.work_wave_after_id)
            except tk.TclError:
                pass
            self.work_wave_after_id = None
        self.work_wave_canvas.delete("all")
        self.work_wave_canvas.grid_remove()

    def _sync_work_wave(self) -> None:
        if self.is_busy or self.is_canceling or self.is_refreshing:
            self._start_work_wave()
        else:
            self._stop_work_wave()

    def _animate_work_wave(self) -> None:
        if not self.work_wave_visible:
            return
        self._draw_work_wave()
        self.work_wave_frame = (self.work_wave_frame + 1) % 240
        self.work_wave_after_id = self.root.after(45, self._animate_work_wave)

    def _draw_work_wave(self) -> None:
        if not hasattr(self, "work_wave_canvas"):
            return
        canvas = self.work_wave_canvas
        canvas.configure(bg=self.theme["panel"])
        canvas.delete("all")
        if not self.work_wave_visible:
            return

        width = max(canvas.winfo_width(), 160)
        height = max(canvas.winfo_height(), 20)
        center = height / 2
        amplitude = 3.8
        phase = self.work_wave_frame * 0.22
        points: list[float] = []
        for x in range(-12, width + 16, 4):
            y = center + math.sin((x * 0.045) + phase) * amplitude
            points.extend([x, y])

        canvas.create_line(
            points,
            fill=self.theme["accent"],
            width=2,
            smooth=True,
            capstyle=tk.ROUND,
        )
        glow_points: list[float] = []
        for x in range(-12, width + 16, 6):
            y = center + math.sin((x * 0.045) + phase + 0.9) * (amplitude * 0.65)
            glow_points.extend([x, y])
        canvas.create_line(
            glow_points,
            fill=self.theme["accent_soft"],
            width=1,
            smooth=True,
            capstyle=tk.ROUND,
        )

    def _apply_theme(self) -> None:
        self.theme = DARK_THEME if self.dark_mode else LIGHT_THEME
        theme = self.theme
        self.root.configure(bg=theme["bg"])
        self._style_card(self.sidebar, "panel", "border")
        self.title_label.configure(bg=theme["panel"], fg=theme["text"])
        self.history_actions.configure(bg=theme["panel"])
        self.sidebar_footer.configure(bg=theme["panel"])
        self.database_section_label.configure(bg=theme["panel"], fg=theme["muted"])
        self._style_card(self.database_frame, "panel_alt", "border")
        self.history_list.configure(
            bg=theme["panel_alt"],
            fg=theme["text"],
            selectbackground=theme["accent_soft"],
            selectforeground=theme["text"],
        )
        self.main.configure(bg=theme["bg"])
        self._style_card(self.header, "panel", "border")
        self.header_title.configure(bg=theme["panel"], fg=theme["text"])
        self._style_card(self.mode_frame, "panel_alt", "border")
        self._style_mode_buttons()
        self._style_card(self.status_chip, "panel_alt", "border")
        self.status_label.configure(bg=theme["panel_alt"], fg=theme["muted"])
        self._style_card(self.chat_panel, "panel", "border")
        self.chat_canvas.configure(bg=theme["panel"])
        self.chat_inner.configure(bg=theme["panel"])
        self._style_card(self.input_panel, "panel", "border_strong")
        self.work_wave_canvas.configure(bg=theme["panel"])
        self._draw_work_wave()
        self.input_box.configure(
            bg=theme["input_bg"],
            fg=theme["text"],
            insertbackground=theme["text"],
            selectbackground=theme["accent_soft"],
            selectforeground=theme["text"],
            highlightthickness=1,
            highlightbackground=theme["border_strong"],
            highlightcolor=theme["accent"],
        )
        self.chat_scrollbar.configure(
            troughcolor=theme["scroll_trough"],
            bg=theme["scroll_thumb"],
            activebackground=theme["accent"],
            relief="flat",
            bd=0,
            elementborderwidth=0,
            highlightthickness=0,
            width=10,
        )

        self._style_button(self.new_chat_button, "primary")
        self._style_button(self.manage_db_button)
        self._style_button(self.refresh_button)
        self._style_button(self.rename_chat_button)
        self._style_button(self.delete_chat_button, "danger")
        self._style_button(self.theme_button)
        self._style_button(self.update_button)
        self._style_button(self.open_input_button)
        self._update_send_button_state()

        self.theme_button.configure(text="Hell" if self.dark_mode else "Dunkel")
        self._render_database_filters()
        self._render_messages()

    def _set_answer_mode(self, mode: str) -> None:
        self.answer_mode_var.set(mode)
        self._style_mode_buttons()
        label = "Strikt" if mode == ANSWER_MODE_STRICT else "Erweitert"
        if not self.is_busy and not self.is_canceling:
            self.status_label.configure(text=f"Antwortmodus: {label}")

    def _start_background_tasks(self) -> None:
        self.root.after(200, self._process_events)
        self.root.after(600, self._warm_up_search_index_async)
        self.root.after(1500, self._check_input_changes)
        self.root.after(2500, self._warm_up_model_async)

        if not self.database_manager.has_any_data():
            self._refresh_materials_async()
        else:
            self.last_input_fingerprint = self._compute_input_fingerprint()

    def _warm_up_search_index_async(self) -> None:
        threading.Thread(target=self.database_manager.active_search_index, daemon=True).start()

    def _warm_up_model_async(self) -> None:
        if self.model_ready or self.model_warmup_running:
            return
        self.model_warmup_running = True
        threading.Thread(target=self._warm_up_model, daemon=True).start()

    def _warm_up_model(self) -> None:
        try:
            self.server_manager.start()
            self.event_queue.put(("model_ready", f"Lokales Modell ist bereit ({self.server_manager.active_acceleration})."))
        except Exception as exc:
            self.logger.exception("Model startup failed")
            self.event_queue.put(("model_deferred", str(exc)))
        finally:
            self.event_queue.put(("model_warmup_done", None))

    def _compute_input_fingerprint(self) -> str:
        entries: list[str] = []
        input_root = ROOT / "input"
        for path in sorted(input_root.rglob("*"), key=lambda item: str(item).lower()):
            if not path.is_file():
                continue
            stat = path.stat()
            entries.append(f"{path.relative_to(input_root)}|{stat.st_size}|{int(stat.st_mtime)}")
        return "|".join(entries)

    def _check_input_changes(self) -> None:
        try:
            current = self._compute_input_fingerprint()
            if current != self.last_input_fingerprint and not self.is_refreshing:
                if self._refresh_materials_async(auto=True):
                    self.last_input_fingerprint = current
        finally:
            interval = int(self.config["runtime"]["scan_interval_seconds"]) * 1000
            self.root.after(interval, self._check_input_changes)

    def _process_events(self) -> None:
        while True:
            try:
                event_type, payload = self.event_queue.get_nowait()
            except queue.Empty:
                break

            if event_type == "status":
                self.status_label.configure(text=str(payload))
            elif event_type == "model_ready":
                self.model_ready = True
                if not self.is_busy and not self.is_canceling:
                    self.status_label.configure(text=str(payload))
            elif event_type == "model_deferred":
                self.model_ready = False
                if not self.is_busy and not self.is_canceling:
                    self.status_label.configure(text="Bereit. Das Modell wird bei Bedarf gestartet.")
            elif event_type == "model_warmup_done":
                self.model_warmup_running = False
            elif event_type == "answer":
                request_id = int(payload.get("request_id", -1))
                if request_id in self.canceled_request_ids:
                    continue
                self.is_busy = False
                self.current_request_id = None
                self.model_ready = True
                self._update_send_button_state()
                self._sync_work_wave()
                self._append_message_to_session(
                    str(payload.get("session_id", "")),
                    "assistant",
                    str(payload.get("answer", "")),
                    sources=payload.get("sources", []),
                    elapsed_seconds=payload.get("elapsed_seconds"),
                )
                self.status_label.configure(text="Bereit.")
            elif event_type == "answer_error":
                request_id = int(payload.get("request_id", -1))
                if request_id in self.canceled_request_ids:
                    continue
                self.is_busy = False
                self.current_request_id = None
                self._update_send_button_state()
                self._sync_work_wave()
                message = str(payload.get("message", "Antwort fehlgeschlagen."))
                self.status_label.configure(text=message)
                messagebox.showerror("Fehler", message)
            elif event_type == "cancel_done":
                self.is_canceling = False
                self.model_ready = False
                self._update_send_button_state()
                self._sync_work_wave()
                self.status_label.configure(text="Anfrage abgebrochen.")
            elif event_type == "refresh_done":
                self.is_refreshing = False
                self._sync_work_wave()
                self.last_input_fingerprint = self._compute_input_fingerprint()
                self._render_database_filters()
                self._warm_up_search_index_async()
                report_lines = []
                for item in payload:
                    report_lines.append(
                        f"{item['year']}: {item['status']} | {item['chunks']} Chunks | "
                        f"{item.get('documents', 0)} Dokumente | {item.get('images', 0)} Bilder"
                    )
                status_text = "Lehrmittel aktualisiert." if report_lines else "Keine Lehrmittel gefunden."
                self.status_label.configure(text=status_text)
                if report_lines:
                    self._append_message("assistant", "Lehrmittel wurden aktualisiert.", sources=report_lines)
            elif event_type == "import_done":
                self.is_refreshing = False
                self._sync_work_wave()
                self.last_input_fingerprint = self._compute_input_fingerprint()
                self._render_database_filters()
                self._warm_up_search_index_async()
                database_name = payload["database"]
                imported_count = len(payload.get("imported_files", []))
                self.status_label.configure(text=f"Datenbank {database_name} aktualisiert.")
                self._append_message(
                    "assistant",
                    f"{imported_count} Datei(en) wurden in die Datenbank '{database_name}' importiert.",
                    sources=[
                        f"Modus: {'neu erstellt' if payload.get('create_new') else 'zu bestehender Datenbank hinzugefuegt'}",
                        f"Ziel: {database_name}",
                    ],
                )
            elif event_type == "error":
                self.is_busy = False
                self.is_canceling = False
                self.is_refreshing = False
                self.current_request_id = None
                self._update_send_button_state()
                self._sync_work_wave()
                self.status_label.configure(text=str(payload))
                messagebox.showerror("Fehler", str(payload))

        self.root.after(200, self._process_events)

    def _new_chat(self) -> None:
        self.current_session = new_session()
        self._save_current_session()
        self._load_history_list(select_id=self.current_session["id"])
        self._render_messages()

    def _open_database_manager(self) -> None:
        dialog = tk.Toplevel(self.root)
        dialog.title("Datenbank hinzufügen/ändern")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.resizable(False, False)
        dialog.configure(bg=self.theme["panel"])
        dialog.grid_columnconfigure(0, weight=1)
        dialog.grid_columnconfigure(1, weight=1)

        mode_var = tk.StringVar(value="new")
        available_names = [item["name"] for item in self.database_manager.available_databases()]
        default_new_name = f"datenbank_{len(available_names) + 1}"
        new_name_var = tk.StringVar(value=default_new_name)
        existing_var = tk.StringVar(value=available_names[0] if available_names else "")
        selected_files: list[str] = []

        tk.Label(
            dialog,
            text="Was soll mit den Dateien passieren?",
            bg=self.theme["panel"],
            fg=self.theme["text"],
            font=("Segoe UI Semibold", 11, "bold"),
            anchor="w",
        ).grid(row=0, column=0, columnspan=2, sticky="ew", padx=18, pady=(18, 8))

        new_radio = tk.Radiobutton(
            dialog,
            text="Neue Datenbank erstellen",
            variable=mode_var,
            value="new",
            bg=self.theme["panel"],
            fg=self.theme["text"],
            selectcolor=self.theme["panel_alt"],
            activebackground=self.theme["panel"],
            activeforeground=self.theme["text"],
            command=lambda: update_mode(),
        )
        new_radio.grid(row=1, column=0, columnspan=2, sticky="w", padx=18)

        new_entry = tk.Entry(dialog, textvariable=new_name_var, width=36)
        new_entry.grid(row=2, column=0, columnspan=2, sticky="ew", padx=18, pady=(4, 10))

        existing_radio = tk.Radiobutton(
            dialog,
            text="Zu bestehender Datenbank hinzufügen",
            variable=mode_var,
            value="existing",
            bg=self.theme["panel"],
            fg=self.theme["text"],
            selectcolor=self.theme["panel_alt"],
            activebackground=self.theme["panel"],
            activeforeground=self.theme["text"],
            command=lambda: update_mode(),
        )
        existing_radio.grid(row=3, column=0, columnspan=2, sticky="w", padx=18)

        existing_menu = tk.OptionMenu(dialog, existing_var, *(available_names or [""]))
        existing_menu.grid(row=4, column=0, columnspan=2, sticky="ew", padx=18, pady=(4, 10))

        file_label = tk.Label(
            dialog,
            text="Noch keine Dateien ausgewählt.",
            bg=self.theme["panel"],
            fg=self.theme["muted"],
            justify="left",
            wraplength=420,
            anchor="w",
        )
        file_label.grid(row=5, column=0, columnspan=2, sticky="ew", padx=18, pady=(0, 6))

        def choose_files() -> None:
            nonlocal selected_files
            files = filedialog.askopenfilenames(
                parent=dialog,
                title="Dateien für die Datenbank wählen",
                filetypes=[
                    ("Unterstützte Dateien", "*.pdf *.txt *.docx *.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp"),
                    ("PDF", "*.pdf"),
                    ("Text", "*.txt"),
                    ("Word", "*.docx"),
                    ("Bilder", "*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp"),
                    ("Alle Dateien", "*.*"),
                ],
            )
            if not files:
                return
            selected_files = list(files)
            preview = "\n".join(Path(path).name for path in selected_files[:6])
            if len(selected_files) > 6:
                preview += f"\n... und {len(selected_files) - 6} weitere"
            file_label.configure(text=preview, fg=self.theme["text"])

        def update_mode() -> None:
            is_new = mode_var.get() == "new"
            new_entry.configure(state="normal" if is_new else "disabled")
            existing_menu.configure(state="disabled" if is_new or not available_names else "normal")

        def submit() -> None:
            if not selected_files:
                messagebox.showwarning("Dateien fehlen", "Bitte zuerst mindestens eine Datei auswählen.", parent=dialog)
                return

            create_new = mode_var.get() == "new"
            target_name = new_name_var.get().strip() if create_new else existing_var.get().strip()
            if not target_name:
                messagebox.showwarning("Name fehlt", "Bitte einen Datenbanknamen angeben oder eine bestehende Datenbank wählen.", parent=dialog)
                return

            dialog.destroy()
            self._import_database_files_async(target_name, selected_files, create_new)

        choose_button = tk.Button(
            dialog,
            text="Dateien auswählen",
            command=choose_files,
            relief="flat",
            cursor="hand2",
            bg=self.theme["accent"],
            fg=self.theme["accent_text"],
            activebackground=self.theme["accent"],
            activeforeground=self.theme["accent_text"],
        )
        choose_button.grid(row=6, column=0, sticky="ew", padx=18, pady=(6, 12))

        import_button = tk.Button(
            dialog,
            text="Import starten",
            command=submit,
            relief="flat",
            cursor="hand2",
            bg=self.theme["accent"],
            fg=self.theme["accent_text"],
            activebackground=self.theme["accent"],
            activeforeground=self.theme["accent_text"],
        )
        import_button.grid(row=6, column=1, sticky="ew", padx=18, pady=(6, 12))

        new_entry.configure(
            bg=self.theme["input_bg"],
            fg=self.theme["text"],
            insertbackground=self.theme["text"],
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=self.theme["border_strong"],
            highlightcolor=self.theme["accent"],
        )
        existing_menu.configure(
            bg=self.theme["secondary_button"],
            fg=self.theme["secondary_text"],
            activebackground=self.theme["secondary_button_active"],
            activeforeground=self.theme["secondary_text"],
            highlightthickness=1,
            highlightbackground=self.theme["border"],
            highlightcolor=self.theme["border"],
            relief="flat",
            bd=0,
        )
        existing_menu["menu"].configure(
            bg=self.theme["panel"],
            fg=self.theme["text"],
            activebackground=self.theme["accent_soft"],
            activeforeground=self.theme["text"],
            bd=0,
        )
        self._style_button(choose_button)
        self._style_button(import_button, "primary")

        info = (
            "Regeln:\n"
            "- Textdateien (.txt/.docx/.pdf) werden jeweils in PDFs überführt oder als PDF übernommen.\n"
            "- Bilddateien bleiben eigene Bildquellen und werden nicht mit Textdateien in dieselbe PDF gemischt.\n"
            "- Bildquellen können später direkt im Chat als Hilfe angezeigt werden."
        )
        tk.Label(
            dialog,
            text=info,
            bg=self.theme["panel"],
            fg=self.theme["muted"],
            justify="left",
            wraplength=420,
            anchor="w",
        ).grid(row=7, column=0, columnspan=2, sticky="ew", padx=18, pady=(0, 18))

        update_mode()

    def _on_history_select(self, _event: tk.Event[Any]) -> None:
        selection = self.history_list.curselection()
        if not selection:
            return
        index = selection[0]
        session = self.sessions[index]
        self._load_session(session)

    def _selected_history_session(self) -> dict[str, Any] | None:
        selection = self.history_list.curselection()
        if selection:
            index = selection[0]
            if 0 <= index < len(self.sessions):
                return self.sessions[index]

        current_id = self.current_session.get("id")
        return next((session for session in self.sessions if session.get("id") == current_id), None)

    def _rename_selected_chat(self) -> None:
        session = self._selected_history_session()
        if not session:
            messagebox.showinfo("Chat umbenennen", "Bitte zuerst einen Chat in der History auswählen.")
            return

        old_title = str(session.get("title", "Gespräch")).strip()
        new_title = simpledialog.askstring(
            "Chat umbenennen",
            "Neuer Name:",
            initialvalue=old_title,
            parent=self.root,
        )
        if new_title is None:
            return

        new_title = new_title.strip()
        if not new_title:
            messagebox.showwarning("Chat umbenennen", "Der Name darf nicht leer sein.")
            return

        updated = self.history_store.rename_session(str(session.get("id", "")), new_title)
        if not updated:
            messagebox.showerror("Chat umbenennen", "Der Chat konnte nicht umbenannt werden.")
            return

        if self.current_session.get("id") == updated.get("id"):
            self.current_session["title"] = updated.get("title", new_title)
            self.current_session["updated_at"] = updated.get("updated_at", self.current_session.get("updated_at", ""))
        self._load_history_list(select_id=str(updated.get("id", "")))
        self.status_label.configure(text="Chat wurde umbenannt.")

    def _delete_selected_chat(self) -> None:
        if self.is_busy or self.is_canceling:
            messagebox.showinfo("Chat löschen", "Bitte zuerst die laufende Anfrage beenden oder abbrechen.")
            return

        session = self._selected_history_session()
        if not session:
            messagebox.showinfo("Chat löschen", "Bitte zuerst einen Chat in der History auswählen.")
            return

        title = str(session.get("title", "Gespräch"))
        confirmed = messagebox.askyesno(
            "Chat löschen",
            f"Chat '{title}' wirklich löschen?",
            parent=self.root,
        )
        if not confirmed:
            return

        session_id = str(session.get("id", ""))
        if not self.history_store.delete_session(session_id):
            messagebox.showerror("Chat löschen", "Der Chat konnte nicht gelöscht werden.")
            return

        if self.current_session.get("id") == session_id:
            self.current_session = new_session()
            self._save_current_session()
            self._render_messages()
        else:
            self._load_history_list(select_id=self.current_session.get("id"))
        self.status_label.configure(text="Chat wurde gelöscht.")

    def _load_history_list(self, select_id: str | None = None) -> None:
        self.sessions = self.history_store.load_all()
        current_id = select_id or self.current_session.get("id")
        self.history_list.delete(0, tk.END)
        selected_index = None
        for index, session in enumerate(self.sessions):
            self.history_list.insert(tk.END, session.get("title", "Gespräch"))
            if session.get("id") == current_id:
                selected_index = index
        if selected_index is not None:
            self.history_list.selection_set(selected_index)

    def _load_session(self, session: dict[str, Any]) -> None:
        self.current_session = session
        self._render_messages()
        self._load_history_list(select_id=session.get("id"))

    def _render_database_filters(self) -> None:
        for widget in self.database_frame.winfo_children():
            widget.destroy()

        self.database_vars = {}
        available = self.database_manager.available_databases()
        active = self.database_manager.active_databases()

        if not available:
            label = tk.Label(
                self.database_frame,
                text="Noch keine Datenbanken vorhanden.",
                bg=self.theme["panel_alt"],
                fg=self.theme["muted"],
                justify="left",
                anchor="w",
            )
            label.pack(fill="x")
            return

        for meta in available:
            name = meta["name"]
            text = f"{name} ({meta.get('chunks', 0)} Chunks)"
            var = tk.BooleanVar(value=(name in active))
            self.database_vars[name] = var
            check = tk.Checkbutton(
                self.database_frame,
                text=text,
                variable=var,
                command=self._on_database_toggle,
                bg=self.theme["panel_alt"],
                fg=self.theme["text"],
                activebackground=self.theme["panel_alt"],
                activeforeground=self.theme["text"],
                selectcolor=self.theme["panel"],
                anchor="w",
                justify="left",
                font=(BODY_FONT, 10),
                padx=8,
                pady=6,
                bd=0,
                highlightthickness=0,
            )
            check.pack(fill="x", anchor="w")

    def _on_database_toggle(self) -> None:
        selected = {name for name, var in self.database_vars.items() if var.get()}
        self.database_manager.set_active_databases(selected)
        if selected:
            self._warm_up_search_index_async()
        if selected:
            self.status_label.configure(text=f"Aktive Datenbanken: {', '.join(sorted(selected))}")
        else:
            self.status_label.configure(text="Bitte mindestens eine Datenbank auswählen.")

    def _render_messages(self) -> None:
        self.image_refs = []
        for widget in self.chat_inner.winfo_children():
            widget.destroy()

        for index, message in enumerate(self.current_session.get("messages", [])):
            self._create_message_widget(message, index)

        self.root.after(50, lambda: self.chat_canvas.yview_moveto(1.0))

    def _append_message(
        self,
        role: str,
        text: str,
        sources: list[Any] | None = None,
        elapsed_seconds: Any = None,
    ) -> None:
        text = repair_text_encoding(text).strip()
        message = {
            "role": role,
            "text": text,
            "sources": sources or [],
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        if role == "assistant" and elapsed_seconds is not None:
            try:
                message["elapsed_seconds"] = round(float(elapsed_seconds), 2)
            except (TypeError, ValueError):
                pass
        self.current_session.setdefault("messages", []).append(message)
        message_index = len(self.current_session["messages"]) - 1
        self.current_session["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        if self.current_session.get("title") == "Neues Gespräch" and role == "user":
            title = text.splitlines()[0][:38].strip()
            self.current_session["title"] = title or "Neues Gespräch"
        self._create_message_widget(message, message_index)
        self._save_current_session()
        self.root.after(50, lambda: self.chat_canvas.yview_moveto(1.0))

    def _append_message_to_session(
        self,
        session_id: str,
        role: str,
        text: str,
        sources: list[Any] | None = None,
        elapsed_seconds: Any = None,
    ) -> None:
        text = repair_text_encoding(text).strip()
        if session_id == self.current_session.get("id"):
            self._append_message(role, text, sources=sources, elapsed_seconds=elapsed_seconds)
            return

        sessions = self.history_store.load_all()
        target = next((session for session in sessions if session.get("id") == session_id), None)
        if target is None:
            return

        message = {
            "role": role,
            "text": text,
            "sources": sources or [],
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        if role == "assistant" and elapsed_seconds is not None:
            try:
                message["elapsed_seconds"] = round(float(elapsed_seconds), 2)
            except (TypeError, ValueError):
                pass
        target.setdefault("messages", []).append(message)
        target["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        self.history_store.save_session(target)
        self._load_history_list(select_id=self.current_session.get("id"))

    def _create_message_widget(self, message: dict[str, Any], message_index: int) -> None:
        role = message["role"]
        message_text = repair_text_encoding(str(message.get("text", "")))
        align = "e" if role == "user" else "w"
        row = len(self.chat_inner.winfo_children())

        outer = tk.Frame(self.chat_inner, bg=self.theme["panel"])
        outer.grid(row=row, column=0, sticky="ew", pady=8, padx=12)
        outer.grid_columnconfigure(0, weight=1)

        bubble_color = self.theme["user_bubble"] if role == "user" else self.theme["assistant_bubble"]
        text_color = self.theme["user_text"] if role == "user" else self.theme["assistant_text"]
        border_color = self.theme["user_bubble_border"] if role == "user" else self.theme["assistant_bubble_border"]

        bubble_shell = tk.Frame(outer, bg=border_color, padx=1, pady=1)
        bubble_shell.pack(anchor=align)
        bubble = tk.Frame(bubble_shell, bg=bubble_color, padx=16, pady=12)
        bubble.pack()

        label = tk.Label(
            bubble,
            text=message_text,
            bg=bubble_color,
            fg=text_color,
            justify="left",
            wraplength=760,
            font=(BODY_FONT, 11),
        )
        label.pack(anchor="w")

        if role == "assistant" and message.get("elapsed_seconds") is not None:
            elapsed_label = tk.Label(
                bubble,
                text=f"Antwortzeit: {self._format_elapsed_seconds(message.get('elapsed_seconds'))}",
                bg=bubble_color,
                fg=self.theme["muted"],
                justify="left",
                font=(BODY_FONT, 9),
            )
            elapsed_label.pack(anchor="w", pady=(8, 0))

        action_row = tk.Frame(bubble, bg=bubble_color)
        action_row.pack(anchor="e" if role == "user" else "w", pady=(8, 0))
        if role == "assistant":
            copy_button = tk.Button(
                action_row,
                text="⧉ Kopieren",
                command=lambda index=message_index: self._copy_message(index),
                cursor="hand2",
            )
            copy_button.pack(side="left", padx=(0, 6))
            self._style_icon_button(copy_button, bubble_color, text_color)

            reload_button = tk.Button(
                action_row,
                text="↻ Neu laden",
                command=lambda index=message_index: self._reload_assistant_message(index),
                cursor="hand2",
            )
            reload_button.pack(side="left")
            self._style_icon_button(reload_button, bubble_color, text_color)
        else:
            edit_button = tk.Button(
                action_row,
                text="✎ Bearbeiten",
                command=lambda index=message_index: self._edit_user_message(index),
                cursor="hand2",
            )
            edit_button.pack(side="left", padx=(0, 6))
            self._style_icon_button(edit_button, bubble_color, text_color)

            reload_button = tk.Button(
                action_row,
                text="↻ Neu laden",
                command=lambda index=message_index: self._reload_user_message(index),
                cursor="hand2",
            )
            reload_button.pack(side="left")
            self._style_icon_button(reload_button, bubble_color, text_color)

        if role == "assistant" and message.get("sources"):
            source_shell = tk.Frame(bubble, bg=self.theme["source_border"], padx=1, pady=1)
            source_shell.pack(anchor="w", fill="x", pady=(10, 0))
            source_box = tk.Frame(source_shell, bg=self.theme["source_bg"], padx=10, pady=8)
            source_box.pack(anchor="w", fill="x")

            source_title = tk.Label(
                source_box,
                text="Quellen",
                bg=self.theme["source_bg"],
                fg=self.theme["text"],
                font=(BODY_FONT, 9, "bold"),
                justify="left",
                anchor="w",
            )
            source_title.pack(anchor="w")

            shown_previews: set[str] = set()
            for source in message["sources"]:
                if isinstance(source, dict):
                    database_name = str(source.get("year", "")).strip()
                    source_label = format_source_reference(source)
                    line = f"{database_name}: {source_label}" if database_name else source_label
                else:
                    line = str(source)
                line = repair_text_encoding(line)

                source_label = tk.Label(
                    source_box,
                    text=line,
                    bg=self.theme["source_bg"],
                    fg=self.theme["muted"],
                    font=(BODY_FONT, 9),
                    justify="left",
                    wraplength=700,
                )
                source_label.pack(anchor="w")

                if isinstance(source, dict):
                    thumb_rel = str(source.get("thumbnail_path", "")).strip()
                    if thumb_rel and thumb_rel not in shown_previews:
                        shown_previews.add(thumb_rel)
                        self._create_image_preview(source_box, source)

    def _create_image_preview(self, parent: tk.Widget, source: dict[str, Any]) -> None:
        thumb_path = self._resolve_project_path(str(source.get("thumbnail_path", "")))
        if not thumb_path or not thumb_path.exists():
            return

        try:
            photo = tk.PhotoImage(file=str(thumb_path))
        except tk.TclError:
            return

        max_width = 220
        max_height = 180
        subsample_x = max(1, (photo.width() + max_width - 1) // max_width)
        subsample_y = max(1, (photo.height() + max_height - 1) // max_height)
        photo = photo.subsample(subsample_x, subsample_y)
        self.image_refs.append(photo)

        open_target = source.get("visual_path") or source.get("original_path") or source.get("converted_pdf") or ""
        preview_button = tk.Button(
            parent,
            image=photo,
            text="Bild öffnen",
            compound="top",
            command=lambda value=open_target: self._open_path(value),
            relief="flat",
            cursor="hand2",
            bg=self.theme["source_bg"],
            fg=self.theme["text"],
            activebackground=self.theme["source_bg"],
            activeforeground=self.theme["text"],
            bd=0,
            highlightthickness=1,
            highlightbackground=self.theme["source_border"],
            highlightcolor=self.theme["source_border"],
            font=(BODY_FONT, 9),
            padx=8,
            pady=8,
        )
        preview_button.pack(anchor="w", pady=(6, 0))

    def _message_at(self, index: int) -> dict[str, Any] | None:
        messages = self.current_session.get("messages", [])
        if index < 0 or index >= len(messages):
            return None
        return messages[index]

    def _format_elapsed_seconds(self, value: Any) -> str:
        try:
            seconds = max(0.0, float(value))
        except (TypeError, ValueError):
            return "unbekannt"

        if seconds < 1:
            return "< 1 s"
        if seconds < 60:
            return f"{seconds:.1f} s"

        minutes = int(seconds // 60)
        rest = int(round(seconds % 60))
        return f"{minutes} min {rest:02d} s"

    def _copy_message(self, index: int) -> None:
        message = self._message_at(index)
        if not message:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(repair_text_encoding(str(message.get("text", ""))))
        self.status_label.configure(text="Antwort kopiert.")

    def _edit_user_message(self, index: int) -> None:
        if self.is_busy or self.is_canceling:
            messagebox.showinfo("Bitte warten", "Bitte zuerst die laufende Anfrage beenden oder abbrechen.")
            return
        message = self._message_at(index)
        if not message or message.get("role") != "user":
            return
        self.input_box.delete("1.0", "end")
        self.input_box.insert("1.0", repair_text_encoding(str(message.get("text", ""))))
        self._resize_input_box()
        self.input_box.focus_set()
        self.status_label.configure(text="Frage zum Bearbeiten in das Eingabefeld gelegt.")

    def _reload_user_message(self, index: int) -> None:
        message = self._message_at(index)
        if not message or message.get("role") != "user":
            return
        self._resend_question(repair_text_encoding(str(message.get("text", ""))))

    def _reload_assistant_message(self, index: int) -> None:
        messages = self.current_session.get("messages", [])
        for previous_index in range(index - 1, -1, -1):
            previous = messages[previous_index]
            if previous.get("role") == "user":
                self._resend_question(repair_text_encoding(str(previous.get("text", ""))))
                return
        messagebox.showinfo("Neu laden", "Zu dieser Antwort wurde keine vorherige Frage gefunden.")

    def _resend_question(self, question: str) -> None:
        question = repair_text_encoding(question).strip()
        if not question:
            return
        if self.is_busy or self.is_canceling:
            messagebox.showinfo("Bitte warten", "Bitte zuerst die laufende Anfrage beenden oder abbrechen.")
            return
        self._start_answer_request(question)

    def _send_message_event(self, event: tk.Event[Any]) -> str:
        self._send_message()
        return "break"

    def _on_input_change(self, _event: tk.Event[Any] | None = None) -> None:
        self._resize_input_box()

    def _on_input_paste(self, _event: tk.Event[Any]) -> None:
        self.root.after(1, self._resize_input_box)

    def _resize_input_box(self) -> None:
        text = self.input_box.get("1.0", "end-1c")
        line_count = text.count("\n") + 1 if text else self.input_min_lines
        line_count = min(line_count, self.input_max_lines)
        line_count = max(self.input_min_lines, line_count)
        if int(self.input_box.cget("height")) != line_count:
            self.input_box.configure(height=line_count)

    def _build_effective_question(self, question: str, answer_mode: str) -> str:
        question = repair_text_encoding(question).strip()
        if answer_mode != ANSWER_MODE_EXPANDED:
            return question

        previous_user_messages = [
            repair_text_encoding(str(message.get("text", ""))).strip()
            for message in self.current_session.get("messages", [])
            if message.get("role") == "user" and str(message.get("text", "")).strip()
        ]
        recent_context = previous_user_messages[-2:]
        if not recent_context:
            return question

        return (
            "Bisheriges Thema im Chat:\n"
            + "\n".join(f"- {item}" for item in recent_context)
            + f"\n\nAktuelle Frage:\n{question}"
        )

    def _send_message(self) -> None:
        question = repair_text_encoding(self.input_box.get("1.0", "end")).strip()
        if not question:
            return
        if self._start_answer_request(question):
            self.input_box.delete("1.0", "end")
            self._resize_input_box()

    def _send_or_cancel(self) -> None:
        if self.is_busy:
            self._cancel_current_request()
            return
        if self.is_canceling:
            return
        self._send_message()

    def _start_answer_request(self, question: str) -> bool:
        if self.is_busy or self.is_canceling:
            return False
        if not self.database_manager.active_databases():
            messagebox.showwarning("Keine Datenbank aktiv", "Bitte zuerst mindestens eine Datenbank per Haken auswählen.")
            return False

        answer_mode = self.answer_mode_var.get()
        effective_question = self._build_effective_question(question, answer_mode)
        self.request_counter += 1
        request_id = self.request_counter
        self.current_request_id = request_id
        self.canceled_request_ids.discard(request_id)
        self.is_busy = True
        self._update_send_button_state()
        self._sync_work_wave()
        self._append_message("user", question)
        session_id = str(self.current_session.get("id", ""))
        if self.model_ready:
            mode_label = "erweitert" if answer_mode == ANSWER_MODE_EXPANDED else "strikt"
            self.status_label.configure(text=f"Suche im Lehrmittel ({mode_label})...")
        else:
            self.status_label.configure(text="Starte lokales Modell und suche im Lehrmittel...")
        threading.Thread(
            target=self._answer_in_background,
            args=(request_id, session_id, effective_question, answer_mode, time.perf_counter()),
            daemon=True,
        ).start()
        return True

    def _cancel_current_request(self) -> None:
        request_id = self.current_request_id
        if request_id is None:
            return
        self.canceled_request_ids.add(request_id)
        self.current_request_id = None
        self.is_busy = False
        self.is_canceling = True
        self.status_label.configure(text="Breche Anfrage ab...")
        self._update_send_button_state()
        self._sync_work_wave()
        threading.Thread(target=self._stop_model_after_cancel, args=(request_id,), daemon=True).start()

    def _stop_model_after_cancel(self, request_id: int) -> None:
        try:
            self.server_manager.stop()
        except Exception:
            self.logger.exception("Model stop after cancel failed")
        finally:
            self.event_queue.put(("cancel_done", {"request_id": request_id}))

    def _answer_in_background(
        self,
        request_id: int,
        session_id: str,
        question: str,
        answer_mode: str,
        started_at: float,
    ) -> None:
        try:
            answer, sources = answer_question(
                question=question,
                config=self.config,
                database_manager=self.database_manager,
                server_manager=self.server_manager,
                answer_mode=answer_mode,
            )
            elapsed_seconds = max(0.0, time.perf_counter() - started_at)
            self.event_queue.put(
                (
                    "answer",
                    {
                        "request_id": request_id,
                        "session_id": session_id,
                        "answer": answer,
                        "sources": sources,
                        "elapsed_seconds": elapsed_seconds,
                    },
                )
            )
        except Exception as exc:
            self.logger.exception("Answer generation failed")
            message = str(exc)
            if "Modell-Server" in message or "Modellstart" in message:
                message = (
                    "Antwort fehlgeschlagen: Das lokale Modell konnte nicht gestartet werden. "
                    "Bitte schließe andere speicherintensive Programme und versuche es erneut."
                )
            message = repair_text_encoding(message)
            self.event_queue.put(
                (
                    "answer_error",
                    {
                        "request_id": request_id,
                        "session_id": session_id,
                        "message": message,
                    },
                )
            )

    def _refresh_materials_manual(self) -> None:
        if self.is_busy or self.is_canceling:
            messagebox.showwarning(
                "Aktualisieren nicht möglich",
                "Der Agent beantwortet gerade eine Frage. Bitte zuerst warten oder die Anfrage abbrechen.",
                parent=self.root,
            )
            return
        if self.is_refreshing:
            messagebox.showinfo(
                "Lehrmittel aktualisieren",
                "Die Lehrmittel werden bereits aktualisiert.",
                parent=self.root,
            )
            return

        confirmed = messagebox.askyesno(
            "Lehrmittel aktualisieren",
            "Achtung: Die Lehrmittel werden neu eingelesen und die Datenbank wird aktualisiert.\n\n"
            "Das kann je nach Dateien einige Minuten dauern. Jetzt fortfahren?",
            icon="warning",
            default="no",
            parent=self.root,
        )
        if confirmed:
            self._refresh_materials_async(auto=False)

    def _refresh_materials_async(self, auto: bool = False) -> bool:
        if self.is_refreshing:
            return False
        if self.is_busy or self.is_canceling:
            if not auto:
                messagebox.showwarning(
                    "Aktualisieren nicht möglich",
                    "Der Agent beantwortet gerade eine Frage. Bitte zuerst warten oder die Anfrage abbrechen.",
                    parent=self.root,
                )
            return False
        self.is_refreshing = True
        self._sync_work_wave()
        status = "Neue Dateien erkannt. Lehrmittel werden aktualisiert..." if auto else "Lehrmittel werden aktualisiert..."
        self.status_label.configure(text=status)
        threading.Thread(target=self._refresh_materials, daemon=True).start()
        return True

    def _refresh_materials(self) -> None:
        try:
            reports = self.database_manager.refresh_all()
            self.event_queue.put(("refresh_done", reports))
        except Exception as exc:
            self.logger.exception("Material refresh failed")
            self.event_queue.put(("error", f"Lehrmittel-Update fehlgeschlagen: {exc}"))

    def _import_database_files_async(self, target_name: str, file_paths: list[str], create_new: bool) -> None:
        if self.is_refreshing:
            return
        self.is_refreshing = True
        self._sync_work_wave()
        self.status_label.configure(text="Dateien werden in die Datenbank importiert...")
        threading.Thread(
            target=self._import_database_files,
            args=(target_name, file_paths, create_new),
            daemon=True,
        ).start()

    def _import_database_files(self, target_name: str, file_paths: list[str], create_new: bool) -> None:
        try:
            result = self.database_manager.import_files(target_name, file_paths, create_new)
            result["create_new"] = create_new
            self.event_queue.put(("import_done", result))
        except Exception as exc:
            self.logger.exception("Database import failed")
            self.event_queue.put(("error", f"Datenbank-Import fehlgeschlagen: {exc}"))

    def _toggle_theme(self) -> None:
        self.dark_mode = not self.dark_mode
        self._apply_theme()

    def _open_input_folder(self) -> None:
        try:
            os.startfile(str(ROOT / "input"))
        except Exception as exc:
            messagebox.showerror("Fehler", f"Ordner konnte nicht geöffnet werden: {exc}")

    def _open_update_folder(self) -> None:
        UPDATES_DIR.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(UPDATES_DIR))
        except Exception as exc:
            messagebox.showerror("Fehler", f"Update-Ordner konnte nicht geöffnet werden: {exc}")
            return

        packages = discover_update_packages()
        current = current_version_info()
        latest = latest_update_package(require_newer=True)
        invalid_count = len([package for package in packages if not package.get("valid")])

        if latest is None:
            note = (
                f"Update-Ordner wurde geöffnet.\n\n"
                f"Aktuelle Version: {current['version']}\n\n"
                "Lege eine ZIP-Datei nach diesem Schema hinein:\n"
                "update_1.[Versionsnummer].[Hotfix]_[alpha|beta|voll].zip\n\n"
                "Beispiel: update_1.0.2_beta.zip"
            )
            if packages:
                note += "\n\nEs wurde kein neueres gültiges Update gefunden."
            if invalid_count:
                note += f"\nUngültige Update-Dateien: {invalid_count}"
            messagebox.showinfo("Update", note, parent=self.root)
            return

        if self.is_busy or self.is_canceling or self.is_refreshing:
            messagebox.showwarning(
                "Update nicht möglich",
                "Der Agent arbeitet gerade. Bitte zuerst warten oder die laufende Anfrage abbrechen.",
                parent=self.root,
            )
            return

        confirmed = messagebox.askyesno(
            "Update installieren",
            f"Neues Update gefunden:\n\n"
            f"{latest['file_name']}\n"
            f"Version: {latest['version']}\n"
            f"Dateien: {latest.get('file_count', 0)}\n\n"
            "Jetzt installieren? Die App wird dafür kurz beendet und danach neu gestartet.",
            icon="question",
            default="no",
            parent=self.root,
        )
        if confirmed:
            self._install_update_package(latest)

    def _install_update_package(self, package: dict[str, Any]) -> None:
        package_path = Path(package.get("path", ""))
        updater_script = APP_ROOT / "updater.py"
        if not package_path.exists():
            messagebox.showerror("Update", "Die Update-Datei wurde nicht gefunden.", parent=self.root)
            return
        if not updater_script.exists():
            messagebox.showerror("Update", "Der lokale Updater wurde nicht gefunden.", parent=self.root)
            return

        try:
            self.server_manager.stop()
        except Exception:
            self.logger.exception("Model stop before update failed")

        pythonw = APP_ROOT / "runtime" / "python" / "pythonw.exe"
        python_exe = pythonw if pythonw.exists() else Path(sys.executable)
        command = [
            str(python_exe),
            str(updater_script),
            "--root",
            str(APP_ROOT),
            "--data-root",
            str(ROOT),
            "--package",
            str(package_path),
            "--pid",
            str(os.getpid()),
            "--restart",
        ]
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        try:
            subprocess.Popen(
                command,
                cwd=str(APP_ROOT),
                close_fds=True,
                creationflags=creationflags,
            )
        except Exception as exc:
            messagebox.showerror("Update", f"Updater konnte nicht gestartet werden: {exc}", parent=self.root)
            return

        self.status_label.configure(text="Update wird installiert. Die App startet gleich neu.")
        self.root.after(300, self._on_close)

    def _resolve_project_path(self, relative_or_absolute: str) -> Path | None:
        if not relative_or_absolute:
            return None
        path = Path(relative_or_absolute)
        if path.is_absolute():
            return path
        return ROOT / path

    def _open_path(self, relative_or_absolute: str) -> None:
        target = self._resolve_project_path(relative_or_absolute)
        if not target or not target.exists():
            return
        try:
            os.startfile(str(target))
        except Exception as exc:
            messagebox.showerror("Fehler", f"Datei konnte nicht geöffnet werden: {exc}")

    def _save_current_session(self) -> None:
        self.history_store.save_session(self.current_session)
        self._load_history_list(select_id=self.current_session.get("id"))

    def _on_canvas_resize(self, event: tk.Event[Any]) -> None:
        self.chat_canvas.itemconfigure(self.chat_window, width=event.width)

    def _on_mousewheel(self, event: tk.Event[Any]) -> None:
        try:
            self.chat_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        except Exception:
            pass

    def _on_close(self) -> None:
        try:
            self._stop_work_wave()
            self.server_manager.stop()
        finally:
            self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    AgentApp().run()
