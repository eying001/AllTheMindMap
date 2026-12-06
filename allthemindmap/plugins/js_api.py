"""JS 插件可用的完整宿主 API 模块（文件、HTTP、UI、设置、应用）。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Slot

from ..i18n import translation_manager


class JSFsAPI(QObject):
    @Slot(str, result=str)
    def readText(self, path: str) -> str:
        return Path(path).expanduser().read_text(encoding="utf-8")

    @Slot(str, str)
    def writeText(self, path: str, text: str) -> None:
        target = Path(path).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    @Slot(str, result=str)
    def readBase64(self, path: str) -> str:
        import base64

        return base64.b64encode(Path(path).expanduser().read_bytes()).decode("ascii")

    @Slot(str, str)
    def writeBase64(self, path: str, data: str) -> None:
        import base64

        target = Path(path).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(base64.b64decode(data))

    @Slot(str, result="QVariantList")
    def listDir(self, path: str) -> list:
        return [str(item) for item in Path(path).expanduser().iterdir()]

    @Slot(str, result=bool)
    def exists(self, path: str) -> bool:
        return Path(path).expanduser().exists()

    @Slot(str, result=bool)
    def mkdir(self, path: str) -> bool:
        Path(path).expanduser().mkdir(parents=True, exist_ok=True)
        return True

    @Slot(str, result=bool)
    def remove(self, path: str) -> bool:
        import shutil

        target = Path(path).expanduser()
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()
        return True

    @Slot(str, str, result=bool)
    def copy(self, source: str, target: str) -> bool:
        import shutil

        shutil.copy2(Path(source).expanduser(), Path(target).expanduser())
        return True

    @Slot(str, str, result=bool)
    def move(self, source: str, target: str) -> bool:
        import shutil

        shutil.move(str(Path(source).expanduser()), str(Path(target).expanduser()))
        return True


class JSHttpAPI(QObject):
    @Slot(str, str, "QVariantMap", str, result="QVariantMap")
    def request(self, method: str, url: str, headers: dict, body: str = "") -> dict:
        import urllib.error
        import urllib.request

        req = urllib.request.Request(
            url,
            data=body.encode("utf-8") if body else None,
            method=method.upper(),
        )
        for key, value in (headers or {}).items():
            req.add_header(str(key), str(value))
        try:
            with urllib.request.urlopen(req, timeout=120) as response:
                return {
                    "ok": True,
                    "status": response.status,
                    "body": response.read().decode("utf-8", "replace"),
                }
        except urllib.error.HTTPError as exc:
            return {
                "ok": False,
                "status": exc.code,
                "body": exc.read().decode("utf-8", "replace"),
            }
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "status": 0, "body": "", "error": str(exc)}

    @Slot(str, result="QVariantMap")
    def get(self, url: str) -> dict:
        return self.request("GET", url, {}, "")


class JSUIAPI(QObject):
    @Slot(str, str)
    def message(self, title: str, text: str) -> None:
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.information(None, title, text)

    @Slot(str, str, result=bool)
    def confirm(self, title: str, text: str) -> bool:
        from PySide6.QtWidgets import QMessageBox

        return QMessageBox.question(
            None, title, text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes

    @Slot(str, str, str, result=str)
    def input(self, title: str, label: str, default: str = "") -> str:
        from PySide6.QtWidgets import QInputDialog

        text, ok = QInputDialog.getText(None, title, label, text=default)
        return text if ok else ""

    @Slot(str, result=str)
    def openFile(self, file_filter: str = "") -> str:
        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getOpenFileName(None, "Open", "", file_filter)
        return path

    @Slot(str, result=str)
    def saveFile(self, file_filter: str = "") -> str:
        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getSaveFileName(None, "Save", "", file_filter)
        return path

    @Slot(result=str)
    def selectFolder(self) -> str:
        from PySide6.QtWidgets import QFileDialog

        return QFileDialog.getExistingDirectory(None, "Select Folder")

    @Slot(str)
    def openUrl(self, url: str) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        QDesktopServices.openUrl(QUrl(url))


class JSSettingsAPI(QObject):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        from PySide6.QtCore import QSettings

        self.settings = QSettings("AllTheMindMap", "Plugins")

    @Slot(str, str, result=str)
    def get(self, key: str, default: str = "") -> str:
        return str(self.settings.value(key, default))

    @Slot(str, str)
    def set(self, key: str, value: str) -> None:
        self.settings.setValue(key, value)

    @Slot(str)
    def remove(self, key: str) -> None:
        self.settings.remove(key)


class JSAppAPI(QObject):
    @Slot(result=str)
    def version(self) -> str:
        from .. import __version__

        return __version__

    @Slot(result=str)
    def appDir(self) -> str:
        from .manager import app_dir

        return str(app_dir())

    @Slot(result=str)
    def locale(self) -> str:
        return translation_manager.locale

    @Slot(result=str)
    def systemLocale(self) -> str:
        from PySide6.QtCore import QLocale

        return QLocale.system().name()


class JSPluginsAPI(QObject):
    """插件管理 API。"""

    def __init__(self, bridge, parent=None) -> None:
        super().__init__(parent)
        self.bridge = bridge

    @Slot(result="QVariantList")
    def list(self) -> list:
        return [
            {"name": p.name, "version": p.version, "enabled": p.enabled,
             "source": p.source}
            for p in self.bridge.manager.plugins
        ]

    @Slot()
    def reload(self) -> None:
        self.bridge.manager.load_all(force=True)

    @Slot(str, bool)
    def setEnabled(self, name: str, enabled: bool) -> None:
        self.bridge.manager.set_enabled(name, enabled)

    @Slot(str, result=bool)
    def install(self, path: str) -> bool:
        self.bridge.manager.install(path, overwrite=True)
        return True
