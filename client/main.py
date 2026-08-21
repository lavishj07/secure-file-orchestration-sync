from __future__ import annotations

import sys

from client.ui.theme import DARK_QSS
from client.views.auth import AuthView
from client.views.shell import Shell


def run() -> None:
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    app.setApplicationName("SFOS")
    app.setStyleSheet(DARK_QSS)
    auth = AuthView()
    windows: list = []

    def on_auth(client, session):
        shell = Shell(client, session, auth.insecure.isChecked())
        windows.append(shell)
        shell.show()
        auth.close()

    auth.authenticated.connect(on_auth)
    auth.resize(960, 640)
    auth.show()
    sys.exit(app.exec())
