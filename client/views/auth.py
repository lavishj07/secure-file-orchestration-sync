from __future__ import annotations

from PySide6.QtCore import QSettings, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from client.networking.api import APIError, SFOSClient
from client.widgets.common import Card


class LoginWorker(QThread):
    ok = Signal(object, dict)
    fail = Signal(str)

    def __init__(self, url: str, insecure: bool, username: str, password: str, remember: bool, register: dict | None):
        super().__init__()
        self.url = url
        self.insecure = insecure
        self.username = username
        self.password = password
        self.remember = remember
        self.register = register

    def run(self) -> None:
        try:
            client = SFOSClient(self.url, insecure=self.insecure)
            if self.register:
                client.register(**self.register)
            data = client.login(self.username, self.password, self.remember)
            self.ok.emit(client, data)
        except APIError as exc:
            self.fail.emit(exc.message)
        except Exception as exc:
            self.fail.emit(str(exc))


class AuthView(QWidget):
    authenticated = Signal(object, dict)

    def __init__(self) -> None:
        super().__init__()
        self.settings = QSettings("SFOS", "Desktop")
        self.stack = QStackedWidget()
        root = QVBoxLayout(self)
        root.addWidget(self.stack, alignment=Qt.AlignCenter)
        self.stack.addWidget(self._login_card())
        self.stack.addWidget(self._register_card())

    def _login_card(self) -> QWidget:
        card = Card()
        card.setFixedWidth(440)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(28, 28, 28, 28)
        brand = QLabel("SFOS")
        brand.setObjectName("brand")
        title = QLabel("Sign in to your vault")
        title.setObjectName("title")
        hint = QLabel("TLS-protected file orchestration")
        hint.setObjectName("muted")
        self.server = QLineEdit(self.settings.value("server", "https://127.0.0.1:8443"))
        self.username = QLineEdit(self.settings.value("username", "demo"))
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setPlaceholderText("Password")
        show = QCheckBox("Show password")
        show.toggled.connect(lambda on: self.password.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        self.remember = QCheckBox("Remember session")
        self.insecure = QCheckBox("Trust self-signed development certificate")
        self.insecure.setChecked(True)
        self.status = QLabel("Connection: not checked")
        self.status.setObjectName("muted")
        self.error = QLabel("")
        self.error.setStyleSheet("color:#f87171")
        form = QFormLayout()
        form.addRow("Server", self.server)
        form.addRow("Username", self.username)
        form.addRow("Password", self.password)
        login = QPushButton("Continue")
        login.clicked.connect(self._login)
        self.login_btn = login
        go_reg = QPushButton("Create an account")
        go_reg.setObjectName("ghost")
        go_reg.clicked.connect(lambda: self.stack.setCurrentIndex(1))
        for w in (brand, title, hint):
            layout.addWidget(w)
        layout.addSpacing(8)
        layout.addLayout(form)
        layout.addWidget(show)
        layout.addWidget(self.remember)
        layout.addWidget(self.insecure)
        layout.addWidget(self.status)
        layout.addWidget(self.error)
        layout.addWidget(login)
        layout.addWidget(go_reg)
        return card

    def _register_card(self) -> QWidget:
        card = Card()
        card.setFixedWidth(440)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(28, 28, 28, 28)
        title = QLabel("Create account")
        title.setObjectName("title")
        self.r_user = QLineEdit()
        self.r_email = QLineEdit()
        self.r_pass = QLineEdit()
        self.r_pass.setEchoMode(QLineEdit.Password)
        self.r_pass2 = QLineEdit()
        self.r_pass2.setEchoMode(QLineEdit.Password)
        self.strength = QLabel("Password strength: —")
        self.strength.setObjectName("muted")
        self.r_pass.textChanged.connect(self._strength)
        self.terms = QCheckBox("I understand this is a private vault and files are encrypted at rest.")
        self.r_error = QLabel("")
        self.r_error.setStyleSheet("color:#f87171")
        form = QFormLayout()
        form.addRow("Username", self.r_user)
        form.addRow("Email", self.r_email)
        form.addRow("Password", self.r_pass)
        form.addRow("Confirm", self.r_pass2)
        submit = QPushButton("Register and sign in")
        submit.clicked.connect(self._register)
        back = QPushButton("Back to sign in")
        back.setObjectName("ghost")
        back.clicked.connect(lambda: self.stack.setCurrentIndex(0))
        layout.addWidget(title)
        layout.addLayout(form)
        layout.addWidget(self.strength)
        layout.addWidget(self.terms)
        layout.addWidget(self.r_error)
        layout.addWidget(submit)
        layout.addWidget(back)
        return card

    def _strength(self, text: str) -> None:
        score = 0
        if len(text) >= 10:
            score += 1
        if any(c.isupper() for c in text) and any(c.islower() for c in text):
            score += 1
        if any(c.isdigit() for c in text):
            score += 1
        if any(not c.isalnum() for c in text):
            score += 1
        labels = ["very weak", "weak", "fair", "good", "strong"]
        self.strength.setText("Password strength: " + labels[min(score, 4)])

    def _login(self) -> None:
        self.error.setText("")
        self.login_btn.setEnabled(False)
        self.login_btn.setText("Signing in…")
        self._worker = LoginWorker(
            self.server.text().strip(),
            self.insecure.isChecked(),
            self.username.text().strip(),
            self.password.text(),
            self.remember.isChecked(),
            None,
        )
        self._worker.ok.connect(self._ok)
        self._worker.fail.connect(self._fail)
        self._worker.start()

    def _register(self) -> None:
        self.r_error.setText("")
        if not self.terms.isChecked():
            self.r_error.setText("Please confirm the terms.")
            return
        if self.r_pass.text() != self.r_pass2.text():
            self.r_error.setText("Passwords do not match.")
            return
        self._worker = LoginWorker(
            self.server.text().strip(),
            self.insecure.isChecked(),
            self.r_user.text().strip(),
            self.r_pass.text(),
            True,
            {
                "username": self.r_user.text().strip(),
                "email": self.r_email.text().strip(),
                "password": self.r_pass.text(),
            },
        )
        self._worker.ok.connect(self._ok)
        self._worker.fail.connect(lambda m: self.r_error.setText(m))
        self._worker.start()

    def _ok(self, client: SFOSClient, data: dict) -> None:
        self.settings.setValue("server", self.server.text().strip())
        self.settings.setValue("username", data.get("username", ""))
        self.login_btn.setEnabled(True)
        self.login_btn.setText("Continue")
        self.authenticated.emit(client, data)

    def _fail(self, message: str) -> None:
        self.login_btn.setEnabled(True)
        self.login_btn.setText("Continue")
        self.error.setText(message)
        self.status.setText("Connection: failed")
