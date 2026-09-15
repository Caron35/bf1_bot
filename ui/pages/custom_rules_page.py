"""第二期/第三期：自定义规则组合编辑器。"""

from __future__ import annotations

import json
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Callable
from uuid import uuid4

from ui import theme as T
from ui.rules_contract import (
    CustomRule,
    LogicMode,
    RuleCondition,
    RuleScope,
    RulesBackend,
    RulesBundle,
)


class CustomRulesPage(tk.Frame):
    def __init__(
        self,
        master: tk.Misc,
        backend: RulesBackend,
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(master, bg=T.BG_ROOT)
        self._backend = backend
        self._on_status = on_status or (lambda _msg: None)

        self._rules: list[CustomRule] = backend.load_custom_rules()
        self._catalog = backend.get_condition_catalog()
        self._selected_index: int | None = None

        self._rule_list: tk.Listbox | None = None
        self._name_var = tk.StringVar()
        self._enabled_var = tk.BooleanVar(value=True)
        self._scope_var = tk.StringVar(value=RuleScope.PLAYER.value)
        self._logic_var = tk.StringVar(value=LogicMode.ALL.value)
        self._report_var = tk.StringVar()
        self._message_var = tk.StringVar()
        self._conditions_frame: tk.Frame | None = None
        self._condition_rows: list[dict] = []

        self._build()

    def _build(self) -> None:
        header = tk.Frame(self, bg=T.BG_ROOT)
        header.pack(fill="x", pady=(0, 6))

        tk.Label(
            header,
            text="自定义规则（第二/三期 · 条件组合）",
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

        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True)

        editor_tab = tk.Frame(notebook, bg=T.BG_ROOT)
        advanced_tab = tk.Frame(notebook, bg=T.BG_ROOT)
        notebook.add(editor_tab, text="规则编辑 (第二期)")
        notebook.add(advanced_tab, text="高级功能 (第三期)")

        self._build_editor_tab(editor_tab)
        self._build_advanced_tab(advanced_tab)

        self._refresh_rule_list()

    def _build_editor_tab(self, parent: tk.Misc) -> None:
        paned = tk.PanedWindow(
            parent,
            orient="horizontal",
            bg=T.BG_ROOT,
            sashwidth=4,
        )
        paned.pack(fill="both", expand=True, padx=4, pady=4)

        left = tk.Frame(paned, bg=T.BG_CARD, width=220)
        right = tk.Frame(paned, bg=T.BG_ROOT)
        paned.add(left)
        paned.add(right)

        tk.Label(
            left,
            text="规则列表",
            bg=T.BG_CARD,
            fg=T.FG_MUTED,
            font=T.FONT_CARD_TITLE,
        ).pack(fill="x", padx=8, pady=(8, 4))

        self._rule_list = tk.Listbox(
            left,
            bg=T.BG_INPUT,
            fg=T.FG_TEXT,
            selectbackground=T.BG_CARD_ALT,
            relief="flat",
        )
        self._rule_list.pack(fill="both", expand=True, padx=8, pady=4)
        self._rule_list.bind("<<ListboxSelect>>", self._on_select_rule)

        btn_row = tk.Frame(left, bg=T.BG_CARD)
        btn_row.pack(fill="x", padx=8, pady=8)

        for text, cmd in (
            ("新建", self._new_rule),
            ("删除", self._delete_rule),
            ("保存全部", self._save_all),
        ):
            tk.Button(
                btn_row,
                text=text,
                command=cmd,
                bg=T.BG_CARD_ALT,
                fg=T.FG_TEXT,
                relief="flat",
                padx=8,
                pady=3,
            ).pack(side="left", padx=(0, 4))

        form = tk.Frame(right, bg=T.BG_ROOT)
        form.pack(fill="both", expand=True)

        self._field(form, "规则名称", self._name_var)
        self._checkbox(form, "启用", self._enabled_var)

        row = tk.Frame(form, bg=T.BG_ROOT)
        row.pack(fill="x", pady=4)
        tk.Label(row, text="作用域", bg=T.BG_ROOT, fg=T.FG_MUTED, width=12, anchor="w").pack(side="left")
        ttk.Combobox(
            row,
            textvariable=self._scope_var,
            values=[RuleScope.PLAYER.value, RuleScope.SERVER.value],
            state="readonly",
            width=18,
        ).pack(side="left")

        row2 = tk.Frame(form, bg=T.BG_ROOT)
        row2.pack(fill="x", pady=4)
        tk.Label(row2, text="组合逻辑", bg=T.BG_ROOT, fg=T.FG_MUTED, width=12, anchor="w").pack(side="left")
        logic_box = ttk.Combobox(
            row2,
            textvariable=self._logic_var,
            values=[LogicMode.ALL.value, LogicMode.ANY.value],
            state="readonly",
            width=18,
        )
        logic_box.pack(side="left")
        tk.Label(
            row2,
            text="(OR=第三期，Mock 校验会提示)",
            bg=T.BG_ROOT,
            fg=T.FG_MUTED,
            font=T.FONT_FOOTER,
        ).pack(side="left", padx=8)

        self._field(form, "report_as (rule_code)", self._report_var)
        self._field(form, "消息模板", self._message_var)

        tk.Label(
            form,
            text="条件列表（AND 组合 · 第二期）",
            bg=T.BG_ROOT,
            fg=T.COLOR_INFO,
            font=T.FONT_EMPHASIS,
            anchor="w",
        ).pack(fill="x", pady=(12, 4))

        self._conditions_frame = tk.Frame(form, bg=T.BG_CARD)
        self._conditions_frame.pack(fill="x", pady=4)

        tk.Button(
            form,
            text="+ 添加条件",
            command=self._add_condition_row,
            bg=T.BG_CARD_ALT,
            fg=T.FG_TEXT,
            relief="flat",
        ).pack(anchor="w", pady=4)

        action_row = tk.Frame(form, bg=T.BG_ROOT)
        action_row.pack(fill="x", pady=(8, 0))

        for text, cmd in (
            ("校验规则", self._validate_current),
            ("模拟触发", self._preview_current),
            ("应用到表单", self._apply_editor_to_rule),
        ):
            tk.Button(
                action_row,
                text=text,
                command=cmd,
                bg=T.BG_CARD_ALT,
                fg=T.FG_TEXT,
                relief="flat",
                padx=10,
                pady=4,
            ).pack(side="left", padx=(0, 6))

    def _build_advanced_tab(self, parent: tk.Misc) -> None:
        card = tk.Frame(
            parent,
            bg=T.BG_CARD,
            highlightbackground=T.BORDER,
            highlightthickness=1,
        )
        card.pack(fill="both", expand=True, padx=8, pady=8)

        tk.Label(
            card,
            text="第三期 · 规则包管理 & 模拟",
            bg=T.BG_CARD,
            fg=T.FG_TITLE,
            font=T.FONT_EMPHASIS,
            anchor="w",
        ).pack(fill="x", padx=16, pady=(16, 8))

        tk.Label(
            card,
            text=(
                "以下功能 UI 已就绪，等待后端 LiveRulesBackend 对接：\n"
                "· 导入/导出 JSON 规则包\n"
                "· 地图级 disabled_rules 编辑\n"
                "· OR/NOT 复杂逻辑\n"
                "· 基于真实 RuntimeStatus 的在线预览"
            ),
            bg=T.BG_CARD,
            fg=T.FG_MUTED,
            font=T.FONT_BODY,
            justify="left",
        ).pack(fill="x", padx=16, pady=(0, 12))

        row = tk.Frame(card, bg=T.BG_CARD)
        row.pack(fill="x", padx=16, pady=8)

        for text, cmd in (
            ("导出规则包 JSON", self._export_json),
            ("导入规则包 JSON", self._import_json),
            ("导出到剪贴板", self._export_clipboard),
        ):
            tk.Button(
                row,
                text=text,
                command=cmd,
                bg=T.BG_CARD_ALT,
                fg=T.FG_TEXT,
                relief="flat",
                padx=12,
                pady=6,
            ).pack(side="left", padx=(0, 8))

        self._preview_text = tk.Text(
            card,
            height=12,
            bg=T.BG_INPUT,
            fg=T.FG_TEXT,
            font=T.FONT_LOG,
            relief="flat",
        )
        self._preview_text.pack(
            fill="both",
            expand=True,
            padx=16,
            pady=(8, 16),
        )
        self._preview_text.insert(
            "end",
            json.dumps(
                {
                    "schema_version": 1,
                    "builtin": {"kd_limit": 4.0},
                    "custom_rules": [],
                },
                ensure_ascii=False,
                indent=2,
            ),
        )

    def _field(
        self,
        parent: tk.Misc,
        label: str,
        variable: tk.StringVar,
    ) -> None:
        row = tk.Frame(parent, bg=T.BG_ROOT)
        row.pack(fill="x", pady=4)
        tk.Label(
            row,
            text=label,
            bg=T.BG_ROOT,
            fg=T.FG_MUTED,
            width=18,
            anchor="w",
        ).pack(side="left")
        tk.Entry(
            row,
            textvariable=variable,
            bg=T.BG_INPUT,
            fg=T.FG_TEXT,
            insertbackground=T.FG_TEXT,
            relief="flat",
        ).pack(side="left", fill="x", expand=True)

    def _checkbox(
        self,
        parent: tk.Misc,
        label: str,
        variable: tk.BooleanVar,
    ) -> None:
        row = tk.Frame(parent, bg=T.BG_ROOT)
        row.pack(fill="x", pady=4)
        tk.Checkbutton(
            row,
            text=label,
            variable=variable,
            bg=T.BG_ROOT,
            activebackground=T.BG_ROOT,
        ).pack(anchor="w")

    def _refresh_rule_list(self) -> None:
        if self._rule_list is None:
            return

        self._rule_list.delete(0, "end")
        for rule in self._rules:
            flag = "✓" if rule.enabled else "○"
            self._rule_list.insert(
                "end",
                f"{flag} {rule.name}",
            )

    def _on_select_rule(self, _event: object = None) -> None:
        if self._rule_list is None:
            return

        selection = self._rule_list.curselection()
        if not selection:
            return

        self._selected_index = int(selection[0])
        rule = self._rules[self._selected_index]
        self._load_rule_to_editor(rule)

    def _load_rule_to_editor(self, rule: CustomRule) -> None:
        self._name_var.set(rule.name)
        self._enabled_var.set(rule.enabled)
        self._scope_var.set(rule.scope.value)
        self._logic_var.set(rule.logic.value)
        self._report_var.set(rule.report_as)
        self._message_var.set(rule.message_template)

        for row in self._condition_rows:
            row["frame"].destroy()
        self._condition_rows.clear()

        for cond in rule.conditions:
            self._add_condition_row(cond)

        if not rule.conditions:
            self._add_condition_row()

    def _add_condition_row(
        self,
        existing: RuleCondition | None = None,
    ) -> None:
        if self._conditions_frame is None:
            return

        frame = tk.Frame(self._conditions_frame, bg=T.BG_CARD_ALT, pady=4)
        frame.pack(fill="x", pady=2, padx=4)

        signal_var = tk.StringVar(
            value=existing.signal_id if existing else self._catalog[0].signal_id
        )
        op_var = tk.StringVar(
            value=existing.operator if existing else ">="
        )
        value_var = tk.StringVar(
            value=self._value_to_str(existing.value) if existing else "0"
        )

        signals = [f"{c.signal_id} ({c.label})" for c in self._catalog]
        signal_map = {
            f"{c.signal_id} ({c.label})": c.signal_id
            for c in self._catalog
        }

        ttk.Combobox(
            frame,
            textvariable=signal_var,
            values=signals,
            width=28,
            state="readonly",
        ).pack(side="left", padx=4)

        ttk.Combobox(
            frame,
            textvariable=op_var,
            values=[">=", ">", "<=", "<", "==", "!=", "in", "not_in"],
            width=8,
            state="readonly",
        ).pack(side="left", padx=4)

        tk.Entry(
            frame,
            textvariable=value_var,
            bg=T.BG_INPUT,
            fg=T.FG_TEXT,
            width=24,
            relief="flat",
        ).pack(side="left", padx=4)

        tk.Button(
            frame,
            text="×",
            command=lambda: self._remove_condition_row(frame),
            bg=T.BG_CARD_ALT,
            fg=T.COLOR_ERROR,
            relief="flat",
        ).pack(side="left", padx=4)

        self._condition_rows.append({
            "frame": frame,
            "signal_var": signal_var,
            "signal_map": signal_map,
            "op_var": op_var,
            "value_var": value_var,
        })

    def _remove_condition_row(self, frame: tk.Frame) -> None:
        for row in self._condition_rows:
            if row["frame"] is frame:
                row["frame"].destroy()
                self._condition_rows.remove(row)
                break

    @staticmethod
    def _value_to_str(value: object) -> str:
        if isinstance(value, list):
            return ", ".join(str(v) for v in value)
        return str(value)

    def _parse_value(self, raw: str, signal_id: str) -> object:
        catalog = {c.signal_id: c for c in self._catalog}
        info = catalog.get(signal_id)
        if info and info.value_type == "string_list":
            if raw.startswith("["):
                return json.loads(raw)
            return [part.strip() for part in raw.split(",") if part.strip()]
        if info and info.value_type == "number":
            if "." in raw:
                return float(raw)
            return int(raw)
        if info and info.value_type == "boolean":
            return raw.lower() in ("1", "true", "yes")
        return raw

    def _collect_editor_rule(self) -> CustomRule | None:
        if self._selected_index is None and not self._name_var.get().strip():
            messagebox.showwarning("提示", "请先新建或选择一条规则")
            return None

        conditions: list[RuleCondition] = []
        try:
            for row in self._condition_rows:
                display = row["signal_var"].get()
                signal_id = row["signal_map"].get(
                    display,
                    display.split(" ", 1)[0],
                )
                op = row["op_var"].get()
                value = self._parse_value(
                    row["value_var"].get().strip(),
                    signal_id,
                )
                conditions.append(
                    RuleCondition(
                        signal_id=signal_id,
                        operator=op,
                        value=value,
                    )
                )
        except (ValueError, json.JSONDecodeError) as error:
            messagebox.showerror("格式错误", str(error))
            return None

        rule_id = (
            self._rules[self._selected_index].id
            if self._selected_index is not None
            else str(uuid4())
        )

        return CustomRule(
            id=rule_id,
            name=self._name_var.get().strip() or "未命名规则",
            enabled=self._enabled_var.get(),
            scope=RuleScope(self._scope_var.get()),
            logic=LogicMode(self._logic_var.get()),
            conditions=conditions,
            report_as=self._report_var.get().strip() or f"custom_{rule_id[:8]}",
            message_template=self._message_var.get().strip(),
            phase=3 if self._logic_var.get() == LogicMode.ANY.value else 2,
        )

    def _apply_editor_to_rule(self) -> None:
        rule = self._collect_editor_rule()
        if rule is None:
            return

        if self._selected_index is None:
            self._rules.append(rule)
            self._selected_index = len(self._rules) - 1
        else:
            self._rules[self._selected_index] = rule

        self._refresh_rule_list()
        if self._rule_list is not None:
            self._rule_list.selection_set(self._selected_index)
        self._on_status(f"已更新规则：{rule.name}")

    def _new_rule(self) -> None:
        rule = CustomRule(
            id=str(uuid4()),
            name="新规则",
            report_as="custom_new",
            message_template="触发自定义规则：{player_id}",
            conditions=[
                RuleCondition("score_gap", ">=", 200),
            ],
        )
        self._rules.append(rule)
        self._selected_index = len(self._rules) - 1
        self._refresh_rule_list()
        if self._rule_list is not None:
            self._rule_list.selection_clear(0, "end")
            self._rule_list.selection_set(self._selected_index)
        self._load_rule_to_editor(rule)

    def _delete_rule(self) -> None:
        if self._selected_index is None:
            return
        self._rules.pop(self._selected_index)
        self._selected_index = None
        self._refresh_rule_list()

    def _save_all(self) -> None:
        self._apply_editor_to_rule()
        result = self._backend.save_custom_rules(self._rules)
        if result.ok:
            messagebox.showinfo("保存", result.message)
        else:
            messagebox.showerror("保存失败", result.message)
        self._on_status(result.message)

    def _validate_current(self) -> None:
        rule = self._collect_editor_rule()
        if rule is None:
            return
        result = self._backend.validate_custom_rule(rule)
        if result.ok:
            messagebox.showinfo("校验", result.message)
        else:
            messagebox.showwarning("校验", result.message)

    def _preview_current(self) -> None:
        rule = self._collect_editor_rule()
        if rule is None:
            return
        result = self._backend.preview_custom_rule(rule)
        messagebox.showinfo("模拟", result.message)
        self._on_status(result.message)

    def _export_json(self) -> None:
        bundle = self._backend.export_rules_bundle()
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON", "*.json")],
            title="导出规则包",
        )
        if not path:
            return

        from dataclasses import asdict

        from ui.rules_mock_backend import _builtin_to_dict, _custom_to_dict

        payload = {
            "schema_version": bundle.schema_version,
            "builtin": (
                _builtin_to_dict(bundle.builtin)
                if bundle.builtin
                else None
            ),
            "custom_rules": [
                _custom_to_dict(r) for r in bundle.custom_rules
            ],
        }
        with open(path, "w", encoding="utf-8") as fp:
            json.dump(payload, fp, ensure_ascii=False, indent=2)
        self._on_status(f"已导出：{path}")

    def _import_json(self) -> None:
        path = filedialog.askopenfilename(
            filetypes=[("JSON", "*.json")],
            title="导入规则包",
        )
        if not path:
            return

        with open(path, encoding="utf-8") as fp:
            payload = json.load(fp)

        from ui.rules_mock_backend import _dict_to_builtin, _dict_to_custom

        bundle = RulesBundle(
            schema_version=int(payload.get("schema_version", 1)),
            builtin=(
                _dict_to_builtin(payload["builtin"])
                if payload.get("builtin")
                else None
            ),
            custom_rules=[
                _dict_to_custom(item)
                for item in payload.get("custom_rules", [])
            ],
        )
        result = self._backend.import_rules_bundle(bundle)
        if result.ok:
            self._rules = self._backend.load_custom_rules()
            self._refresh_rule_list()
            messagebox.showinfo("导入", result.message)
        else:
            messagebox.showerror("导入失败", result.message)

    def _export_clipboard(self) -> None:
        bundle = self._backend.export_rules_bundle()
        from dataclasses import asdict

        text = json.dumps(asdict(bundle), ensure_ascii=False, indent=2, default=str)
        self.clipboard_clear()
        self.clipboard_append(text)
        self._on_status("规则包 JSON 已复制到剪贴板")
