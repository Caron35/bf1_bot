"""第一期：内置规则可视化编辑页。"""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox
from typing import Any, Callable

from ui import theme as T
from ui.rules_contract import BuiltinRulesConfig, RulesBackend, WeaponRuleConfig


class BuiltinRulesPage(tk.Frame):
    def __init__(
        self,
        master: tk.Misc,
        backend: RulesBackend,
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(master, bg=T.BG_ROOT)
        self._backend = backend
        self._on_status = on_status or (lambda _msg: None)

        self._entries: dict[str, tk.Variable] = {}
        self._weapon_list: tk.Listbox | None = None
        self._weapon_selected_index: int | None = None
        self._weapon_code_var = tk.StringVar()
        self._weapon_name_var = tk.StringVar()
        self._weapon_enabled_var = tk.BooleanVar(value=True)
        self._weapon_classes_var = tk.StringVar()
        self._weapon_vehicles_var = tk.StringVar()
        self._weapon_gadgets_var = tk.StringVar()
        self._weapon_weapons_var = tk.StringVar()
        self._weapon_editor_frame: tk.Frame | None = None
        self._config = backend.load_builtin_rules()

        self._build()

    def _build(self) -> None:
        header = tk.Frame(self, bg=T.BG_ROOT)
        header.pack(fill="x", pady=(0, 6))

        tk.Label(
            header,
            text="内置规则参数（第一期 · 可视化编辑）",
            bg=T.BG_ROOT,
            fg=T.FG_TITLE,
            font=T.FONT_EMPHASIS,
            anchor="w",
        ).pack(side="left")

        tk.Label(
            header,
            text=f"后端：{self._backend.get_backend_mode()}",
            bg=T.BG_ROOT,
            fg=T.COLOR_WARN,
            font=T.FONT_FOOTER,
        ).pack(side="right")

        toolbar = tk.Frame(self, bg=T.BG_ROOT)
        toolbar.pack(fill="x", pady=(0, 6))

        for text, cmd in (
            ("保存", self._save),
            ("重新加载", self._reload),
            ("重置为 config 默认", self._reset_defaults),
            ("通知后端热重载", self._reload_runtime),
        ):
            tk.Button(
                toolbar,
                text=text,
                command=cmd,
                bg=T.BG_CARD_ALT,
                fg=T.FG_TEXT,
                relief="flat",
                padx=10,
                pady=4,
            ).pack(side="left", padx=(0, 6))

        canvas = tk.Canvas(
            self,
            bg=T.BG_ROOT,
            highlightthickness=0,
        )
        scrollbar = tk.Scrollbar(self, command=canvas.yview)
        body = tk.Frame(canvas, bg=T.BG_ROOT)

        body.bind(
            "<Configure>",
            lambda _e: canvas.configure(
                scrollregion=canvas.bbox("all")
            ),
        )
        canvas.create_window((0, 0), window=body, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self._build_section(body, "玩家个人违规", (
            ("max_kills", "最大击杀数 (0=禁用)", "int"),
            ("kd_limit", "KD 上限", "float"),
            ("kd_min_kills", "KD 起算最低击杀", "int"),
        ))
        self._build_section(body, "偷家检测", (
            ("enable_home_objective_violation", "启用偷家检测", "bool"),
            ("steal_base_start_score_limit", "开局偷家比分上限", "int"),
            ("steal_base_advantage_score_gap", "优势偷家分差阈值", "int"),
        ))
        self._build_section(body, "服务器不平衡", (
            ("score_imbalance_max_advantage_score", "优势方分数上限(超过则跳过)", "int"),
            ("score_gap_threshold", "比分不平衡分差", "int"),
            ("point_imbalance_score_gap_threshold", "压家分差阈值", "int"),
            ("sustained_imbalance_seconds", "压家持续秒数", "float"),
        ))
        self._build_weapon_section(body)

        tk.Label(
            body,
            text="第三期预留 · 地图规则覆盖（当前仅 UI 展示）",
            bg=T.BG_ROOT,
            fg=T.FG_MUTED,
            font=T.FONT_CARD_TITLE,
            anchor="w",
        ).pack(fill="x", padx=4, pady=(12, 4))

        tk.Label(
            body,
            text="后端接入后可编辑 MAP_POLICIES 级别的 disabled_rules",
            bg=T.BG_CARD,
            fg=T.FG_MUTED,
            font=T.FONT_BODY,
            anchor="w",
            padx=12,
            pady=10,
        ).pack(fill="x", padx=4)

        self._populate_form()

    def _build_section(
        self,
        parent: tk.Misc,
        title: str,
        fields: tuple[tuple[str, str, str], ...],
    ) -> None:
        card = tk.Frame(
            parent,
            bg=T.BG_CARD,
            highlightbackground=T.BORDER,
            highlightthickness=1,
        )
        card.pack(fill="x", padx=4, pady=6)

        tk.Label(
            card,
            text=title,
            bg=T.BG_CARD,
            fg=T.COLOR_INFO,
            font=T.FONT_EMPHASIS,
            anchor="w",
        ).pack(fill="x", padx=12, pady=(10, 6))

        grid = tk.Frame(card, bg=T.BG_CARD)
        grid.pack(fill="x", padx=12, pady=(0, 12))

        for row, (key, label, kind) in enumerate(fields):
            tk.Label(
                grid,
                text=label,
                bg=T.BG_CARD,
                fg=T.FG_MUTED,
                font=T.FONT_BODY,
                anchor="w",
            ).grid(row=row, column=0, sticky="w", pady=3)

            if kind == "bool":
                var = tk.BooleanVar()
                widget = tk.Checkbutton(
                    grid,
                    variable=var,
                    bg=T.BG_CARD,
                    activebackground=T.BG_CARD,
                )
            else:
                var = tk.StringVar()
                widget = tk.Entry(
                    grid,
                    textvariable=var,
                    bg=T.BG_INPUT,
                    fg=T.FG_TEXT,
                    insertbackground=T.FG_TEXT,
                    relief="flat",
                    width=24,
                )

            widget.grid(row=row, column=1, sticky="w", padx=(12, 0))
            self._entries[key] = var

    def _build_weapon_section(self, parent: tk.Misc) -> None:
        card = tk.Frame(
            parent,
            bg=T.BG_CARD,
            highlightbackground=T.BORDER,
            highlightthickness=1,
        )
        card.pack(fill="x", padx=4, pady=6)

        tk.Label(
            card,
            text="武器/载具组合规则 (WEAPON_VIOLATION_RULES)",
            bg=T.BG_CARD,
            fg=T.COLOR_INFO,
            font=T.FONT_EMPHASIS,
            anchor="w",
        ).pack(fill="x", padx=12, pady=(10, 6))

        tk.Label(
            card,
            text="点击列表项在下方编辑；多项用英文逗号分隔",
            bg=T.BG_CARD,
            fg=T.FG_MUTED,
            font=T.FONT_FOOTER,
            anchor="w",
        ).pack(fill="x", padx=12, pady=(0, 6))

        list_row = tk.Frame(card, bg=T.BG_CARD)
        list_row.pack(fill="x", padx=12, pady=(0, 6))

        self._weapon_list = tk.Listbox(
            list_row,
            height=4,
            bg=T.BG_INPUT,
            fg=T.FG_TEXT,
            selectbackground=T.BG_CARD_ALT,
            relief="flat",
        )
        self._weapon_list.pack(side="left", fill="x", expand=True)
        self._weapon_list.bind(
            "<<ListboxSelect>>",
            self._on_weapon_select,
        )

        btn_col = tk.Frame(list_row, bg=T.BG_CARD)
        btn_col.pack(side="left", padx=(8, 0))

        for text, cmd in (
            ("新建", self._add_weapon_rule),
            ("删除", self._delete_weapon_rule),
            ("应用", self._apply_weapon_editor),
        ):
            tk.Button(
                btn_col,
                text=text,
                command=cmd,
                bg=T.BG_CARD_ALT,
                fg=T.FG_TEXT,
                relief="flat",
                padx=8,
                pady=3,
            ).pack(fill="x", pady=2)

        self._weapon_editor_frame = tk.Frame(
            card,
            bg=T.BG_CARD_ALT,
            highlightbackground=T.BORDER,
            highlightthickness=1,
        )
        self._weapon_editor_frame.pack(
            fill="x",
            padx=12,
            pady=(0, 12),
        )

        editor = self._weapon_editor_frame
        self._weapon_field(editor, "规则代码 code", self._weapon_code_var)
        self._weapon_field(editor, "显示名称 name", self._weapon_name_var)

        enabled_row = tk.Frame(editor, bg=T.BG_CARD_ALT)
        enabled_row.pack(fill="x", padx=10, pady=4)
        tk.Checkbutton(
            enabled_row,
            text="启用此规则",
            variable=self._weapon_enabled_var,
            bg=T.BG_CARD_ALT,
            activebackground=T.BG_CARD_ALT,
        ).pack(anchor="w")

        self._weapon_field(
            editor,
            "限定兵种 required_classes",
            self._weapon_classes_var,
            hint="留空=驾驶员/飞行员等载具场景也会检测",
        )
        self._weapon_field(
            editor,
            "禁用载具 banned_vehicles",
            self._weapon_vehicles_var,
            hint="英文标准名，逗号分隔",
        )
        self._weapon_field(
            editor,
            "禁用配备 banned_gadgets",
            self._weapon_gadgets_var,
            hint="英文标准名，逗号分隔",
        )
        self._weapon_field(
            editor,
            "禁用武器 banned_weapons",
            self._weapon_weapons_var,
            hint="英文标准名，逗号分隔",
        )

    def _weapon_field(
        self,
        parent: tk.Misc,
        label: str,
        variable: tk.StringVar,
        hint: str = "",
    ) -> None:
        row = tk.Frame(parent, bg=T.BG_CARD_ALT)
        row.pack(fill="x", padx=10, pady=3)

        tk.Label(
            row,
            text=label,
            bg=T.BG_CARD_ALT,
            fg=T.FG_MUTED,
            font=T.FONT_BODY,
            anchor="w",
        ).pack(fill="x")

        tk.Entry(
            row,
            textvariable=variable,
            bg=T.BG_INPUT,
            fg=T.FG_TEXT,
            insertbackground=T.FG_TEXT,
            relief="flat",
        ).pack(fill="x", pady=(2, 0))

        if hint:
            tk.Label(
                row,
                text=hint,
                bg=T.BG_CARD_ALT,
                fg=T.FG_MUTED,
                font=T.FONT_FOOTER,
                anchor="w",
            ).pack(fill="x")

    def _populate_form(self) -> None:
        cfg = self._config
        mapping = {
            "max_kills": cfg.max_kills,
            "kd_limit": cfg.kd_limit,
            "kd_min_kills": cfg.kd_min_kills,
            "enable_home_objective_violation": cfg.enable_home_objective_violation,
            "steal_base_start_score_limit": cfg.steal_base_start_score_limit,
            "steal_base_advantage_score_gap": cfg.steal_base_advantage_score_gap,
            "score_imbalance_max_advantage_score": cfg.score_imbalance_max_advantage_score,
            "score_gap_threshold": cfg.score_gap_threshold,
            "point_imbalance_score_gap_threshold": cfg.point_imbalance_score_gap_threshold,
            "sustained_imbalance_seconds": cfg.sustained_imbalance_seconds,
        }

        for key, value in mapping.items():
            var = self._entries[key]
            if isinstance(var, tk.BooleanVar):
                var.set(bool(value))
            else:
                var.set(str(value))

        self._refresh_weapon_list()

        if self._config.weapon_rules:
            if self._weapon_list is not None:
                self._weapon_list.selection_set(0)
            self._weapon_selected_index = 0
            self._load_weapon_editor(self._config.weapon_rules[0])
        else:
            self._weapon_selected_index = None
            self._clear_weapon_editor()

    @staticmethod
    def _parse_csv_list(raw: str) -> list[str]:
        return [
            part.strip()
            for part in raw.split(",")
            if part.strip()
        ]

    @staticmethod
    def _join_csv_list(items: list[str]) -> str:
        return ", ".join(items)

    def _refresh_weapon_list(self) -> None:
        if self._weapon_list is None:
            return

        self._weapon_list.delete(0, "end")
        for rule in self._config.weapon_rules:
            flag = "✓" if rule.enabled else "○"
            summary = rule.name or rule.code
            self._weapon_list.insert(
                "end",
                f"{flag} [{rule.code}] {summary}",
            )

    def _clear_weapon_editor(self) -> None:
        self._weapon_code_var.set("")
        self._weapon_name_var.set("")
        self._weapon_enabled_var.set(True)
        self._weapon_classes_var.set("")
        self._weapon_vehicles_var.set("")
        self._weapon_gadgets_var.set("")
        self._weapon_weapons_var.set("")

    def _load_weapon_editor(self, rule: WeaponRuleConfig) -> None:
        self._weapon_code_var.set(rule.code)
        self._weapon_name_var.set(rule.name)
        self._weapon_enabled_var.set(rule.enabled)
        self._weapon_classes_var.set(
            self._join_csv_list(rule.required_classes)
        )
        self._weapon_vehicles_var.set(
            self._join_csv_list(rule.banned_vehicles)
        )
        self._weapon_gadgets_var.set(
            self._join_csv_list(rule.banned_gadgets)
        )
        self._weapon_weapons_var.set(
            self._join_csv_list(rule.banned_weapons)
        )

    def _collect_weapon_editor(self) -> WeaponRuleConfig | None:
        code = self._weapon_code_var.get().strip()
        name = self._weapon_name_var.get().strip()

        if not code:
            messagebox.showwarning("提示", "规则代码不能为空")
            return None
        if not name:
            name = code

        return WeaponRuleConfig(
            code=code,
            name=name,
            enabled=self._weapon_enabled_var.get(),
            required_classes=self._parse_csv_list(
                self._weapon_classes_var.get()
            ),
            banned_vehicles=self._parse_csv_list(
                self._weapon_vehicles_var.get()
            ),
            banned_gadgets=self._parse_csv_list(
                self._weapon_gadgets_var.get()
            ),
            banned_weapons=self._parse_csv_list(
                self._weapon_weapons_var.get()
            ),
        )

    def _on_weapon_select(self, _event: object = None) -> None:
        if self._weapon_list is None:
            return

        selection = self._weapon_list.curselection()
        if not selection:
            return

        if self._weapon_selected_index is not None:
            self._apply_weapon_editor(silent=True)

        self._weapon_selected_index = int(selection[0])
        rule = self._config.weapon_rules[self._weapon_selected_index]
        self._load_weapon_editor(rule)

    def _apply_weapon_editor(self, silent: bool = False) -> None:
        rule = self._collect_weapon_editor()
        if rule is None:
            return

        if self._weapon_selected_index is None:
            self._config.weapon_rules.append(rule)
            self._weapon_selected_index = len(self._config.weapon_rules) - 1
        else:
            self._config.weapon_rules[self._weapon_selected_index] = rule

        self._refresh_weapon_list()
        if self._weapon_list is not None and self._weapon_selected_index is not None:
            self._weapon_list.selection_set(self._weapon_selected_index)

        if not silent:
            self._on_status(f"已更新武器规则：{rule.name}")

    def _add_weapon_rule(self) -> None:
        self._apply_weapon_editor(silent=True)

        new_rule = WeaponRuleConfig(
            code="custom_weapon_rule",
            name="新武器规则",
            enabled=True,
        )
        self._config.weapon_rules.append(new_rule)
        self._weapon_selected_index = len(self._config.weapon_rules) - 1
        self._refresh_weapon_list()

        if self._weapon_list is not None:
            self._weapon_list.selection_clear(0, "end")
            self._weapon_list.selection_set(self._weapon_selected_index)

        self._load_weapon_editor(new_rule)
        self._on_status("已新建武器规则，请编辑后点「应用」或「保存」")

    def _delete_weapon_rule(self) -> None:
        if self._weapon_selected_index is None:
            messagebox.showinfo("提示", "请先选择要删除的规则")
            return

        rule = self._config.weapon_rules[self._weapon_selected_index]
        if not messagebox.askyesno(
            "确认删除",
            f"确定删除规则 [{rule.code}] {rule.name}？",
        ):
            return

        self._config.weapon_rules.pop(self._weapon_selected_index)
        self._weapon_selected_index = None
        self._refresh_weapon_list()
        self._clear_weapon_editor()

        if self._config.weapon_rules:
            self._weapon_selected_index = 0
            if self._weapon_list is not None:
                self._weapon_list.selection_set(0)
            self._load_weapon_editor(self._config.weapon_rules[0])

        self._on_status("已删除武器规则")

    def _collect_form(self) -> BuiltinRulesConfig:
        self._apply_weapon_editor(silent=True)

        def _get_num(key: str, cast: type) -> Any:
            raw = self._entries[key].get().strip()
            return cast(raw)

        return BuiltinRulesConfig(
            max_kills=int(_get_num("max_kills", int)),
            kd_limit=float(_get_num("kd_limit", float)),
            kd_min_kills=int(_get_num("kd_min_kills", int)),
            enable_home_objective_violation=bool(
                self._entries["enable_home_objective_violation"].get()
            ),
            steal_base_start_score_limit=int(
                _get_num("steal_base_start_score_limit", int)
            ),
            steal_base_advantage_score_gap=int(
                _get_num("steal_base_advantage_score_gap", int)
            ),
            score_imbalance_max_advantage_score=int(
                _get_num("score_imbalance_max_advantage_score", int)
            ),
            score_gap_threshold=int(_get_num("score_gap_threshold", int)),
            point_imbalance_score_gap_threshold=int(
                _get_num("point_imbalance_score_gap_threshold", int)
            ),
            sustained_imbalance_seconds=float(
                _get_num("sustained_imbalance_seconds", float)
            ),
            weapon_rules=list(self._config.weapon_rules),
            map_rule_overrides=dict(self._config.map_rule_overrides),
        )

    def _save(self) -> None:
        try:
            config_obj = self._collect_form()
        except ValueError as error:
            messagebox.showerror("保存失败", f"参数格式错误：{error}")
            return

        result = self._backend.save_builtin_rules(config_obj)
        if result.ok:
            self._config = config_obj
            self._on_status(result.message)
            messagebox.showinfo("保存成功", result.message)
        else:
            messagebox.showerror("保存失败", result.message)

    def _reload(self) -> None:
        self._config = self._backend.load_builtin_rules()
        self._populate_form()
        self._on_status("已从后端重新加载内置规则")

    def _reset_defaults(self) -> None:
        from ui.rules_mock_backend import _default_builtin_from_config

        self._config = _default_builtin_from_config()
        self._populate_form()
        self._on_status("已重置为 config.py 默认值（未保存）")

    def _reload_runtime(self) -> None:
        result = self._backend.reload_runtime_rules()
        if result.ok:
            messagebox.showinfo("热重载", result.message)
        else:
            messagebox.showerror("热重载失败", result.message)
        self._on_status(result.message)
