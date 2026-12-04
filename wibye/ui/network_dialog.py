"""Add a network, or change a saved network's password (its name can't be changed)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
)

from ..store import Network, validate


class NetworkDialog(QDialog):
    def __init__(self, parent=None, network: Network | None = None, nearby: list[str] | None = None):
        super().__init__(parent)
        self.editing = network is not None
        self.setWindowTitle("Change password" if self.editing else "Add network")
        self.setMinimumWidth(380)

        form = QFormLayout()
        if self.editing:
            # The name identifies the saved network, so it is shown, not edited.
            self.ssid = None
            self._fixed_ssid = network.ssid
            name = QLabel(network.ssid, objectName="ssidLabel")
            name.setAccessibleName("Network name")
            form.addRow("Network name", name)
        else:
            self._fixed_ssid = None
            self.ssid = QComboBox()
            self.ssid.setEditable(True)
            self.ssid.addItems(nearby or [])
            self.ssid.setCurrentText("")
            self.ssid.lineEdit().setPlaceholderText("Network name (SSID)")
            self.ssid.setAccessibleName("Network name")
            form.addRow("&Network name", self.ssid)

        self.password = QLineEdit(network.password if network else "")
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setPlaceholderText("Leave empty for an open network")
        self.password.setAccessibleName("New password" if self.editing else "Password")
        self._toggle = self.password.addAction(self.style().standardIcon(self.style().StandardPixmap.SP_FileDialogContentsView),
                                               QLineEdit.TrailingPosition)
        self._toggle.setToolTip("Show password")
        self._toggle.triggered.connect(self._toggle_password)
        form.addRow("New &password" if self.editing else "&Password", self.password)

        hint = QLabel("After saving, Wi-Bye reconnects to check the new password.", objectName="hint") if self.editing else None

        self.error = QLabel()
        self.error.setObjectName("hint")
        self.error.setStyleSheet("color: #dc2626;")
        self.error.setWordWrap(True)
        self.error.setAccessibleName("Validation error")
        self.error.hide()

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        if hint:
            layout.addWidget(hint)
        layout.addWidget(self.error)
        layout.addWidget(buttons)

        (self.password if self.editing else self.ssid).setFocus()
        if self.editing:
            self.password.selectAll()

    def _toggle_password(self) -> None:
        hidden = self.password.echoMode() == QLineEdit.Password
        self.password.setEchoMode(QLineEdit.Normal if hidden else QLineEdit.Password)
        self._toggle.setToolTip("Hide password" if hidden else "Show password")

    def value(self) -> Network:
        ssid = self._fixed_ssid if self.editing else self.ssid.currentText().strip()
        return Network(ssid, self.password.text())

    def accept(self) -> None:
        network = self.value()
        problem = validate(network.ssid, network.password)
        if problem:
            self.error.setText(problem)
            self.error.show()
            return
        super().accept()
