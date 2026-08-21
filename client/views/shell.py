from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from client.networking.api import APIError, SFOSClient
from client.networking.ws import RealtimeClient
from client.services.sync_engine import LocalIndex
from client.ui.theme import DARK_QSS, LIGHT_QSS
from client.widgets.common import BarChart, Card, StatCard, Toast, TransferRow

NAV = [
    ("Dashboard", "dashboard"),
    ("Files", "files"),
    ("Transfers", "transfers"),
    ("Sync", "sync"),
    ("Security", "security"),
    ("Admin", "admin"),
]


class Shell(QMainWindow):
    def __init__(self, api: SFOSClient, session: dict, insecure: bool) -> None:
        super().__init__()
        self.api = api
        self.session = session
        self.insecure = insecure
        self.dark = True
        self.path = "/"
        self.connection = "CONNECTED"
        self.setWindowTitle("SFOS — Secure File Orchestration")
        self.resize(1280, 820)
        self.toast = Toast(self)
        root = QWidget()
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._sidebar())
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.addWidget(self._topbar())
        self.pages = QStackedWidget()
        self.page_index = {}
        for name, builder in [
            ("dashboard", self._dashboard),
            ("files", self._files),
            ("transfers", self._transfers),
            ("sync", self._sync),
            ("security", self._security),
            ("admin", self._admin),
        ]:
            widget = builder()
            self.page_index[name] = self.pages.addWidget(widget)
        right.addWidget(self.pages, 1)
        wrap = QWidget()
        wrap.setLayout(right)
        layout.addWidget(wrap, 1)
        self._apply_theme()
        self._bind_shortcuts()
        self.refresh_all()
        self.rt = RealtimeClient(api.base_url, api.token or "", insecure, self._on_event)
        self.rt.start()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_dashboard)
        self.timer.start(15000)

    def _sidebar(self) -> QFrame:
        side = QFrame()
        side.setObjectName("Sidebar")
        side.setFixedWidth(220)
        layout = QVBoxLayout(side)
        layout.setContentsMargins(18, 22, 18, 18)
        brand = QLabel("SFOS")
        brand.setObjectName("brand")
        sub = QLabel("Encrypted vault")
        sub.setObjectName("muted")
        layout.addWidget(brand)
        layout.addWidget(sub)
        layout.addSpacing(18)
        self.nav_buttons = {}
        for label, key in NAV:
            btn = QPushButton(label)
            btn.setObjectName("ghost")
            btn.clicked.connect(lambda *_a, k=key: self._goto(k))
            self.nav_buttons[key] = btn
            layout.addWidget(btn)
        layout.addStretch()
        self.role_label = QLabel(self.session.get("role", "user").upper())
        self.role_label.setObjectName("muted")
        layout.addWidget(self.role_label)
        return side

    def _topbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("Topbar")
        bar.setFixedHeight(64)
        layout = QHBoxLayout(bar)
        self.conn_label = QLabel("● CONNECTED")
        self.tls_label = QLabel("Encrypted connection")
        self.tls_label.setObjectName("muted")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search files…")
        self.search.returnPressed.connect(self._search)
        theme = QPushButton("Theme")
        theme.setObjectName("ghost")
        theme.clicked.connect(self._toggle_theme)
        layout.addWidget(self.conn_label)
        layout.addWidget(self.tls_label)
        layout.addWidget(self.search, 1)
        layout.addWidget(theme)
        return bar

    def _goto(self, key: str) -> None:
        if key == "admin" and self.session.get("role") != "admin":
            self.toast.show_message("Admin only")
            return
        self.pages.setCurrentIndex(self.page_index[key])
        if key == "files":
            self.refresh_files()
        if key == "dashboard":
            self.refresh_dashboard()
        if key == "transfers":
            self.refresh_transfers()
        if key == "sync":
            self.refresh_sync()
        if key == "security":
            self.refresh_security()
        if key == "admin":
            self.refresh_admin()

    def _dashboard(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.addWidget(QLabel("Dashboard"))
        grid = QGridLayout()
        self.stat_storage = StatCard("Storage used")
        self.stat_files = StatCard("Files")
        self.stat_sync = StatCard("Sync status", "Idle")
        self.stat_conn = StatCard("Server", "TLS")
        grid.addWidget(self.stat_storage, 0, 0)
        grid.addWidget(self.stat_files, 0, 1)
        grid.addWidget(self.stat_sync, 0, 2)
        grid.addWidget(self.stat_conn, 0, 3)
        layout.addLayout(grid)
        charts = QHBoxLayout()
        chart_card = Card()
        cl = QVBoxLayout(chart_card)
        cl.addWidget(QLabel("File type distribution"))
        self.chart = BarChart()
        cl.addWidget(self.chart)
        recent = Card()
        rl = QVBoxLayout(recent)
        rl.addWidget(QLabel("Recent activity"))
        self.recent_list = QListWidget()
        rl.addWidget(self.recent_list)
        charts.addWidget(chart_card, 2)
        charts.addWidget(recent, 1)
        layout.addLayout(charts, 1)
        return page

    def _files(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        top = QHBoxLayout()
        self.crumbs = QLabel("/")
        upload = QPushButton("Upload")
        folder = QPushButton("New folder")
        folder.setObjectName("ghost")
        upload.clicked.connect(self._upload)
        folder.clicked.connect(self._mkdir)
        top.addWidget(self.crumbs, 1)
        top.addWidget(folder)
        top.addWidget(upload)
        layout.addLayout(top)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Name", "Type", "Size", "Modified", "Hash"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._file_menu)
        self.table.cellDoubleClicked.connect(self._open_item)
        self.table.setAcceptDrops(True)
        layout.addWidget(self.table, 1)
        empty = QLabel("Drop files here or click Upload.")
        empty.setObjectName("muted")
        layout.addWidget(empty)
        return page

    def _transfers(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.addWidget(QLabel("Transfer manager"))
        self.transfer_host = QVBoxLayout()
        box = QWidget()
        box.setLayout(self.transfer_host)
        layout.addWidget(box, 1)
        return page

    def _sync(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        row = QHBoxLayout()
        compare = QPushButton("Compare with server")
        compare.clicked.connect(self.refresh_sync)
        row.addWidget(QLabel("Sync center"))
        row.addStretch()
        row.addWidget(compare)
        layout.addLayout(row)
        self.sync_table = QTableWidget(0, 6)
        self.sync_table.setHorizontalHeaderLabels(
            ["Path", "Status", "Local hash", "Remote hash", "Local size", "Remote size"]
        )
        self.sync_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        layout.addWidget(self.sync_table, 1)
        actions = QHBoxLayout()
        for label, res in [
            ("Keep local", "keep_local"),
            ("Keep remote", "keep_remote"),
            ("Save both", "save_both"),
            ("Rename copy", "rename"),
        ]:
            btn = QPushButton(label)
            btn.setObjectName("ghost")
            btn.clicked.connect(lambda *_a, r=res: self._resolve(r))
            actions.addWidget(btn)
        layout.addLayout(actions)
        return page

    def _security(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.addWidget(QLabel("Profile & security"))
        self.profile = QLabel()
        layout.addWidget(self.profile)
        form = QFormLayout()
        self.cur_pw = QLineEdit()
        self.cur_pw.setEchoMode(QLineEdit.Password)
        self.new_pw = QLineEdit()
        self.new_pw.setEchoMode(QLineEdit.Password)
        form.addRow("Current password", self.cur_pw)
        form.addRow("New password", self.new_pw)
        layout.addLayout(form)
        change = QPushButton("Change password")
        change.clicked.connect(self._change_pw)
        revoke = QPushButton("Log out other sessions")
        revoke.setObjectName("ghost")
        revoke.clicked.connect(self._revoke)
        layout.addWidget(change)
        layout.addWidget(revoke)
        self.sess_table = QTableWidget(0, 4)
        self.sess_table.setHorizontalHeaderLabels(["Created", "Last seen", "IP", "Current"])
        layout.addWidget(self.sess_table, 1)
        return page

    def _admin(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.addWidget(QLabel("Admin control plane"))
        grid = QGridLayout()
        self.a_users = StatCard("Users")
        self.a_sessions = StatCard("Sessions")
        self.a_fails = StatCard("Failed logins (24h)")
        self.a_ws = StatCard("Live sockets")
        grid.addWidget(self.a_users, 0, 0)
        grid.addWidget(self.a_sessions, 0, 1)
        grid.addWidget(self.a_fails, 0, 2)
        grid.addWidget(self.a_ws, 0, 3)
        layout.addLayout(grid)
        self.users_table = QTableWidget(0, 5)
        self.users_table.setHorizontalHeaderLabels(["User", "Email", "Role", "Active", "Storage"])
        layout.addWidget(self.users_table)
        btns = QHBoxLayout()
        disable = QPushButton("Disable selected")
        disable.setObjectName("danger")
        enable = QPushButton("Enable selected")
        disable.clicked.connect(lambda: self._set_active(False))
        enable.clicked.connect(lambda: self._set_active(True))
        btns.addWidget(disable)
        btns.addWidget(enable)
        layout.addLayout(btns)
        self.audit_list = QListWidget()
        layout.addWidget(QLabel("Audit log"))
        layout.addWidget(self.audit_list, 1)
        cfg = QFormLayout()
        self.cfg_size = QSpinBox()
        self.cfg_size.setRange(1024, 2_147_483_647)
        self.cfg_quota = QSpinBox()
        self.cfg_quota.setRange(1024, 2_147_483_647)
        self.cfg_timeout = QSpinBox()
        self.cfg_timeout.setRange(5, 10080)
        self.cfg_lock = QSpinBox()
        self.cfg_lock.setRange(1, 20)
        self.cfg_reg = QCheckBox("Allow public registration")
        cfg.addRow("Max file size", self.cfg_size)
        cfg.addRow("Quota", self.cfg_quota)
        cfg.addRow("Session minutes", self.cfg_timeout)
        cfg.addRow("Lockout threshold", self.cfg_lock)
        cfg.addRow(self.cfg_reg)
        save = QPushButton("Save limits")
        save.clicked.connect(self._save_config)
        layout.addLayout(cfg)
        layout.addWidget(save)
        return page

    def refresh_all(self) -> None:
        self.refresh_dashboard()
        self.refresh_files()

    def refresh_dashboard(self) -> None:
        try:
            stats = self.api.stats()
            me = self.api.me()
            used = stats.get("used", 0)
            quota = stats.get("quota", 1)
            self.stat_storage.value.setText(f"{used / (1024 * 1024):.1f} MB")
            self.stat_storage.hint.setText(f"{used * 100 // max(quota, 1)}% of quota")
            self.stat_files.value.setText(str(stats.get("file_count", 0)))
            self.stat_sync.value.setText("In sync")
            self.stat_conn.value.setText(self.connection)
            self.chart.set_data(stats.get("types") or {"files": stats.get("file_count", 0)})
            self.recent_list.clear()
            for item in self.api.transfers()[:8]:
                self.recent_list.addItem(f"{item['direction']}  {item['filename']}  {item['status']}")
            self.profile_cache = me
        except Exception as exc:
            self.connection = "OFFLINE"
            self.conn_label.setText("● OFFLINE")
            self.toast.show_message(str(exc))

    def refresh_files(self) -> None:
        try:
            items = self.api.list_files(self.path)
        except APIError as exc:
            self.toast.show_message(exc.message)
            return
        self.crumbs.setText(self.path)
        self.table.setRowCount(0)
        if self.path != "/":
            self._add_row("..", "Parent", "", "", "", None)
        self.rows = []
        for item in items:
            self.rows.append(item)
            kind = "Folder" if item["is_dir"] else (item.get("mime_type") or "File")
            self._add_row(
                item["name"],
                kind,
                str(item.get("size") or 0),
                str(item.get("updated_at") or "")[:19],
                (item.get("content_hash") or "")[:12],
                item,
            )

    def _add_row(self, *cols) -> None:
        r = self.table.rowCount()
        self.table.insertRow(r)
        payload = cols[-1]
        for c, value in enumerate(cols[:-1]):
            cell = QTableWidgetItem(str(value))
            if c == 0:
                cell.setData(Qt.UserRole, payload)
            self.table.setItem(r, c, cell)

    def _selected(self) -> dict | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        return item.data(Qt.UserRole) if item else None

    def _open_item(self) -> None:
        item = self._selected()
        if item is None:
            if self.table.item(self.table.currentRow(), 0).text() == "..":
                self.path = str(Path(self.path).parent).replace("\\", "/")
                if not self.path.startswith("/"):
                    self.path = "/"
                if self.path != "/" and self.path.endswith("/"):
                    self.path = self.path[:-1] or "/"
                # parent of /a/b is /a
                if self.path != "/":
                    self.path = "/" + "/".join([p for p in self.path.split("/") if p][:-1]) or "/"
                self.refresh_files()
            return
        if item["is_dir"]:
            self.path = item["logical_path"]
            self.refresh_files()
        else:
            self._preview(item)

    def _file_menu(self, pos) -> None:
        item = self._selected()
        if not item:
            return
        menu = QMenu(self)
        acts = {
            "Download": lambda: self._download(item),
            "Preview": lambda: self._preview(item),
            "Rename": lambda: self._rename(item),
            "Move": lambda: self._move(item),
            "Copy": lambda: self._copy(item),
            "Versions": lambda: self._versions(item),
            "Delete": lambda: self._delete(item),
        }
        for label, fn in acts.items():
            menu.addAction(label, fn)
        menu.exec(self.table.mapToGlobal(pos))

    def _upload(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Upload files")
        for path in files:
            local = Path(path)
            remote = (self.path.rstrip("/") + "/" + local.name) if self.path != "/" else f"/{local.name}"
            try:
                self.api.upload_file(local, remote, progress=lambda p, d, t: None)
                self.toast.show_message(f"Uploaded {local.name}")
            except APIError as exc:
                self.toast.show_message(exc.message)
        self.refresh_files()
        self.refresh_transfers()

    def _mkdir(self) -> None:
        name, ok = QInputDialog.getText(self, "New folder", "Name")
        if ok and name:
            path = f"{self.path.rstrip('/')}/{name}" if self.path != "/" else f"/{name}"
            try:
                self.api.mkdir(path)
                self.refresh_files()
            except APIError as exc:
                self.toast.show_message(exc.message)

    def _download(self, item: dict) -> None:
        dest, _ = QFileDialog.getSaveFileName(self, "Save as", item["name"])
        if dest:
            try:
                self.api.download_file(item["id"], Path(dest))
                self.toast.show_message("Download complete")
            except APIError as exc:
                self.toast.show_message(exc.message)

    def _preview(self, item: dict) -> None:
        try:
            data, mime = self.api.preview(item["id"])
        except APIError as exc:
            self.toast.show_message(exc.message)
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(item["name"])
        dlg.resize(720, 520)
        layout = QVBoxLayout(dlg)
        view = QPlainTextEdit()
        view.setReadOnly(True)
        if mime.startswith("image/"):
            view.setPlainText(f"Image preview ({mime}, {len(data)} bytes). Files are never executed.")
        elif mime == "application/pdf":
            view.setPlainText("PDF preview is shown as raw byte length only in this build.")
        else:
            view.setPlainText(data.decode("utf-8", errors="replace")[:100_000])
        layout.addWidget(view)
        dlg.exec()

    def _rename(self, item: dict) -> None:
        name, ok = QInputDialog.getText(self, "Rename", "New name", text=item["name"])
        if ok and name:
            try:
                self.api.rename(item["id"], name)
                self.refresh_files()
            except APIError as exc:
                self.toast.show_message(exc.message)

    def _move(self, item: dict) -> None:
        dest, ok = QInputDialog.getText(self, "Move to", "Directory", text="/")
        if ok:
            try:
                self.api.move(item["id"], dest)
                self.refresh_files()
            except APIError as exc:
                self.toast.show_message(exc.message)

    def _copy(self, item: dict) -> None:
        dest, ok = QInputDialog.getText(self, "Copy to", "Directory", text=self.path)
        if ok:
            try:
                self.api.copy(item["id"], dest)
                self.refresh_files()
            except APIError as exc:
                self.toast.show_message(exc.message)

    def _delete(self, item: dict) -> None:
        if QMessageBox.question(self, "Delete", f"Delete {item['name']}?") == QMessageBox.Yes:
            try:
                self.api.delete(item["id"])
                self.refresh_files()
            except APIError as exc:
                self.toast.show_message(exc.message)

    def _versions(self, item: dict) -> None:
        try:
            rows = self.api.versions(item["id"])
        except APIError as exc:
            self.toast.show_message(exc.message)
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Version history")
        layout = QVBoxLayout(dlg)
        table = QTableWidget(len(rows), 4)
        table.setHorizontalHeaderLabels(["Version", "Size", "Hash", "Created"])
        for i, row in enumerate(rows):
            table.setItem(i, 0, QTableWidgetItem(str(row["version"])))
            table.setItem(i, 1, QTableWidgetItem(str(row["size"])))
            table.setItem(i, 2, QTableWidgetItem(row["content_hash"][:16]))
            table.setItem(i, 3, QTableWidgetItem(str(row["created_at"])[:19]))
        layout.addWidget(table)
        restore = QPushButton("Restore selected")

        def do_restore():
            r = table.currentRow()
            if r >= 0:
                self.api.restore(item["id"], rows[r]["version"])
                self.refresh_files()
                dlg.accept()

        restore.clicked.connect(do_restore)
        layout.addWidget(restore)
        dlg.resize(640, 360)
        dlg.exec()

    def refresh_transfers(self) -> None:
        while self.transfer_host.count():
            item = self.transfer_host.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        try:
            rows = self.api.transfers()
        except APIError:
            return
        for row in rows:
            widget = TransferRow(row["filename"])
            widget.status.setText(row["status"])
            pct = int(row["bytes_done"] * 100 / row["bytes_total"]) if row["bytes_total"] else 0
            widget.bar.setValue(pct)
            widget.meta.setText(f"{row['bytes_done']} / {row['bytes_total']} bytes")
            self.transfer_host.addWidget(widget)
        self.transfer_host.addStretch()

    def refresh_sync(self) -> None:
        index = LocalIndex(Path.home() / ".sfos-sync")
        local = index.scan()
        try:
            rows = self.api.compare_sync(local)
        except APIError as exc:
            self.toast.show_message(exc.message)
            return
        self.sync_rows = rows
        self.sync_table.setRowCount(0)
        for row in rows:
            r = self.sync_table.rowCount()
            self.sync_table.insertRow(r)
            vals = [
                row["logical_path"],
                row["status"],
                (row.get("local_hash") or "")[:10],
                (row.get("remote_hash") or "")[:10],
                str(row.get("local_size") or ""),
                str(row.get("remote_size") or ""),
            ]
            for c, v in enumerate(vals):
                self.sync_table.setItem(r, c, QTableWidgetItem(v))

    def _resolve(self, resolution: str) -> None:
        row = self.sync_table.currentRow()
        if row < 0:
            return
        item = self.sync_rows[row]
        try:
            self.api.resolve_conflict(item["logical_path"], resolution)
            self.toast.show_message(f"Resolved {item['logical_path']}")
            self.refresh_sync()
        except APIError as exc:
            self.toast.show_message(exc.message)

    def refresh_security(self) -> None:
        try:
            me = self.api.me()
            sessions = self.api.sessions()
        except APIError as exc:
            self.toast.show_message(exc.message)
            return
        self.profile.setText(f"{me['username']}  ·  {me['email']}  ·  last login {me.get('last_login_at')}")
        self.sess_table.setRowCount(0)
        for s in sessions:
            r = self.sess_table.rowCount()
            self.sess_table.insertRow(r)
            self.sess_table.setItem(r, 0, QTableWidgetItem(str(s["created_at"])[:19]))
            self.sess_table.setItem(r, 1, QTableWidgetItem(str(s["last_seen_at"])[:19]))
            self.sess_table.setItem(r, 2, QTableWidgetItem(s.get("ip_address") or ""))
            self.sess_table.setItem(r, 3, QTableWidgetItem("yes" if s.get("current") else ""))

    def _change_pw(self) -> None:
        try:
            self.api.change_password(self.cur_pw.text(), self.new_pw.text())
            self.toast.show_message("Password changed. Sign in again.")
        except APIError as exc:
            self.toast.show_message(exc.message)

    def _revoke(self) -> None:
        try:
            data = self.api.revoke_others()
            self.toast.show_message(f"Revoked {data.get('revoked')} sessions")
            self.refresh_security()
        except APIError as exc:
            self.toast.show_message(exc.message)

    def refresh_admin(self) -> None:
        try:
            overview = self.api.admin_overview()
            users = self.api.admin_users()
            audit = self.api.admin_audit()
            cfg = self.api.admin_config()
        except APIError as exc:
            self.toast.show_message(exc.message)
            return
        self.a_users.value.setText(str(overview.get("total_users")))
        self.a_sessions.value.setText(str(overview.get("active_sessions")))
        self.a_fails.value.setText(str(overview.get("failed_logins_24h")))
        self.a_ws.value.setText(str(overview.get("websocket_clients")))
        self.users_table.setRowCount(0)
        self.admin_users = users
        for u in users:
            r = self.users_table.rowCount()
            self.users_table.insertRow(r)
            self.users_table.setItem(r, 0, QTableWidgetItem(u["username"]))
            self.users_table.setItem(r, 1, QTableWidgetItem(u["email"]))
            self.users_table.setItem(r, 2, QTableWidgetItem(u["role"]))
            self.users_table.setItem(r, 3, QTableWidgetItem("yes" if u["is_active"] else "no"))
            self.users_table.setItem(r, 4, QTableWidgetItem(str(u.get("storage_used", 0))))
        self.audit_list.clear()
        for row in audit[:40]:
            self.audit_list.addItem(
                f"{row['created_at'][:19]}  {row['event']}  {row['result']}  {row.get('resource') or ''}"
            )
        self.cfg_size.setValue(cfg["max_file_size"])
        self.cfg_quota.setValue(cfg["max_storage_per_user"])
        self.cfg_timeout.setValue(cfg["session_timeout_minutes"])
        self.cfg_lock.setValue(cfg["login_attempt_threshold"])
        self.cfg_reg.setChecked(cfg["registration_enabled"])

    def _set_active(self, active: bool) -> None:
        row = self.users_table.currentRow()
        if row < 0:
            return
        user = self.admin_users[row]
        try:
            self.api.admin_set_active(user["id"], active)
            self.refresh_admin()
        except APIError as exc:
            self.toast.show_message(exc.message)

    def _save_config(self) -> None:
        try:
            current = self.api.admin_config()
            current.update(
                {
                    "max_file_size": self.cfg_size.value(),
                    "max_storage_per_user": self.cfg_quota.value(),
                    "session_timeout_minutes": self.cfg_timeout.value(),
                    "login_attempt_threshold": self.cfg_lock.value(),
                    "registration_enabled": self.cfg_reg.isChecked(),
                }
            )
            self.api.admin_save_config(current)
            self.toast.show_message("Limits saved")
        except APIError as exc:
            self.toast.show_message(exc.message)

    def _search(self) -> None:
        q = self.search.text().strip()
        if not q:
            return
        try:
            items = self.api.search(q=q)
        except APIError as exc:
            self.toast.show_message(exc.message)
            return
        self._goto("files")
        self.table.setRowCount(0)
        self.rows = items
        for item in items:
            self._add_row(
                item["name"],
                item.get("mime_type") or "",
                item["size"],
                str(item["updated_at"])[:19],
                (item.get("content_hash") or "")[:12],
                item,
            )

    def _on_event(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "DISCONNECTED":
            self.connection = "RECONNECTING"
            self.conn_label.setText("● RECONNECTING")
            return
        self.connection = "CONNECTED"
        self.conn_label.setText("● CONNECTED")
        if kind in {"FILE_CREATED", "FILE_UPDATED", "FILE_DELETED", "FILE_RENAMED", "FILE_MOVED", "SYNC_REQUIRED"}:
            QTimer.singleShot(0, self.refresh_files)

    def _toggle_theme(self) -> None:
        self.dark = not self.dark
        self._apply_theme()

    def _apply_theme(self) -> None:
        QApplication.instance().setStyleSheet(DARK_QSS if self.dark else LIGHT_QSS)

    def _bind_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+U"), self, self._upload)
        QShortcut(QKeySequence("Ctrl+F"), self, lambda: self.search.setFocus())
        QShortcut(QKeySequence("Ctrl+1"), self, lambda: self._goto("dashboard"))
        QShortcut(QKeySequence("Ctrl+2"), self, lambda: self._goto("files"))

    def closeEvent(self, event) -> None:  # noqa: N802
        self.rt.stop()
        self.api.close()
        return super().closeEvent(event)
