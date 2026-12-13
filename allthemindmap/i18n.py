"""运行时翻译管理：插件注册语言与词条，宿主负责替换界面文字。"""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, QObject, QSettings, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QGroupBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
    QMenuBar,
    QTabWidget,
    QTableWidget,
    QTreeWidget,
    QWidget,
)

_SOURCE_PROP = "_i18n_source"
_ITEM_SOURCE_ROLE = int(Qt.ItemDataRole.UserRole) + 991


class TranslationManager(QObject):
    """保存插件词条，按当前 locale 替换静态界面文字。"""

    def __init__(self) -> None:
        super().__init__()
        self.locales: dict[str, str] = {"zh-CN": "中文"}
        self.catalog: dict[str, dict[str, str]] = {}
        self.locale = "zh-CN"
        self._plugin_locales: dict[str, list[str]] = {}
        self._seen: set[int] = set()

    def register_locale(self, code: str, label: str, plugin: str = "") -> None:
        code = str(code).strip()
        if not code or code == "ar" or code.startswith("ar-"):
            # 本项目明确不包含阿拉伯语
            return
        self.locales[code] = str(label or code)
        if plugin:
            values = self._plugin_locales.setdefault(plugin, [])
            if code not in values:
                values.append(code)

    def register_translations(self, code: str, strings: dict, plugin: str = "") -> None:
        code = str(code).strip()
        if not code or code == "ar" or code.startswith("ar-"):
            return
        if not isinstance(strings, dict):
            return
        target = self.catalog.setdefault(code, {})
        for source, translated in strings.items():
            if source and translated:
                target[str(source)] = str(translated)
        self.register_locale(code, self.locales.get(code, code), plugin)

    def unregister_plugin(self, plugin: str) -> None:
        for code in self._plugin_locales.pop(plugin, []):
            # 简化处理：若没有其他插件提供该语言，保留词条但语言菜单仍可存在；
            # 词条来源无法逐条追踪，重新加载时会重建。
            self.catalog.pop(code, None)
            if code != "zh-CN":
                self.locales.pop(code, None)

    def available(self) -> list[tuple[str, str]]:
        return list(self.locales.items())

    def apply_locale(self, code: str) -> None:
        self.locale = code if code in self.locales else "zh-CN"

    def set_locale(self, code: str) -> None:
        self.apply_locale(code)
        settings = QSettings("AllTheMindMap", "AllTheMindMap")
        settings.setValue("preferences/locale", self.locale)
        settings.sync()

    def resolve_locale(self, preference: str | None = None) -> str:
        """把 system/具体语言解析成可用 locale；不支持的系统语言回退英语。"""
        settings = QSettings("AllTheMindMap", "AllTheMindMap")
        preference = str(preference or settings.value("preferences/locale", "system"))
        if preference and preference != "system" and preference in self.locales:
            return preference
        if preference and preference != "system":
            return "en-US" if "en-US" in self.locales else "zh-CN"

        from PySide6.QtCore import QLocale

        system = QLocale.system().name().replace("_", "-")
        language = system.split("-", 1)[0].lower()
        aliases = {
            "zh": "zh-CN", "en": "en-US", "fr": "fr-FR",
            "ru": "ru-RU", "es": "es-ES",
        }
        if system in self.locales:
            return system
        for code in self.locales:
            if code.split("-", 1)[0].lower() == language:
                return code
        return aliases.get(language, "en-US") if aliases.get(language, "en-US") in self.locales else "zh-CN"

    def saved_locale(self) -> str:
        return self.resolve_locale()

    def translate(self, text: str) -> str:
        if not text or self.locale == "zh-CN":
            return text
        catalog = self.catalog.get(self.locale, {})
        if text in catalog:
            return catalog[text]
        # 动态句子（例如窗口标题）按短语替换，长词条优先
        result = text
        for source in sorted(catalog, key=len, reverse=True):
            if len(source) >= 2 and source in result:
                result = result.replace(source, catalog[source])
        return result

    def _translate_obj(self, obj: Any, prop: str, getter, setter) -> None:
        if obj is None:
            return
        source = obj.property(prop)
        if not source:
            source = getter()
            if not source:
                return
            obj.setProperty(prop, source)
        translated = self.translate(str(source))
        if getter() != translated:
            setter(translated)

    def _translate_action(self, action: QAction) -> None:
        if action is None:
            return
        self._translate_obj(action, "_i18n_action_text", action.text, action.setText)
        self._translate_obj(action, "_i18n_action_tooltip", action.toolTip, action.setToolTip)
        menu = action.menu()
        if menu is not None:
            self._translate_menu(menu)

    def _translate_menu(self, menu: QMenu | QMenuBar) -> None:
        for action in menu.actions():
            self._translate_action(action)

    def _translate_combo(self, combo: QComboBox) -> None:
        for index in range(combo.count()):
            source = combo.itemData(index, _ITEM_SOURCE_ROLE)
            if not source:
                source = combo.itemText(index)
                if not source:
                    continue
                combo.setItemData(index, source, _ITEM_SOURCE_ROLE)
            translated = self.translate(str(source))
            if combo.itemText(index) != translated:
                combo.setItemText(index, translated)

    def _translate_list(self, widget: QListWidget) -> None:
        for index in range(widget.count()):
            item = widget.item(index)
            if item is None:
                continue
            source = item.data(_ITEM_SOURCE_ROLE)
            if not source:
                source = item.text()
                if not source:
                    continue
                item.setData(_ITEM_SOURCE_ROLE, source)
            translated = self.translate(str(source))
            if item.text() != translated:
                item.setText(translated)

    def _translate_table(self, table: QTableWidget) -> None:
        for column in range(table.columnCount()):
            item = table.horizontalHeaderItem(column)
            if item is None:
                continue
            source = item.data(_ITEM_SOURCE_ROLE)
            if not source:
                source = item.text()
                if source:
                    item.setData(_ITEM_SOURCE_ROLE, source)
            if source:
                item.setText(self.translate(str(source)))

    def _translate_tree(self, tree: QTreeWidget) -> None:
        header = tree.headerItem()
        if header is None:
            return
        for column in range(tree.columnCount()):
            source = header.data(column, _ITEM_SOURCE_ROLE)
            if not source:
                source = header.text(column)
                if source:
                    header.setData(column, _ITEM_SOURCE_ROLE, source)
            if source:
                header.setText(column, self.translate(str(source)))

    def _translate_tabs(self, tabs: QTabWidget) -> None:
        sources = tabs.property("_i18n_tab_sources")
        if not isinstance(sources, dict):
            sources = {}
        changed = False
        for index in range(tabs.count()):
            source = sources.get(index) or tabs.tabText(index)
            if not source:
                continue
            if sources.get(index) != source:
                sources[index] = source
                changed = True
            translated = self.translate(str(source))
            if tabs.tabText(index) != translated:
                tabs.setTabText(index, translated)
        if changed:
            tabs.setProperty("_i18n_tab_sources", sources)

    def retranslate_widget(self, root: QWidget | None) -> None:
        if root is None:
            return
        source_title = root.property("_i18n_window_title")
        if not source_title and root.windowTitle():
            root.setProperty("_i18n_window_title", root.windowTitle())
            source_title = root.windowTitle()
        if source_title:
            root.setWindowTitle(self.translate(str(source_title)))

        for widget in [root, *root.findChildren(QWidget)]:
            if isinstance(widget, QLabel) and not isinstance(widget, QGroupBox):
                self._translate_obj(widget, "_i18n_text", widget.text, widget.setText)
            elif isinstance(widget, QAbstractButton):
                self._translate_obj(widget, "_i18n_text", widget.text, widget.setText)
            elif isinstance(widget, QGroupBox):
                self._translate_obj(widget, "_i18n_title", widget.title, widget.setTitle)
            elif isinstance(widget, QLineEdit):
                placeholder = widget.placeholderText()
                if placeholder:
                    key = "_i18n_placeholder"
                    source = widget.property(key) or placeholder
                    if not widget.property(key):
                        widget.setProperty(key, source)
                    widget.setPlaceholderText(self.translate(str(source)))
            if isinstance(widget, QTabWidget):
                self._translate_tabs(widget)
            elif isinstance(widget, QComboBox):
                self._translate_combo(widget)
            elif isinstance(widget, QListWidget):
                self._translate_list(widget)
            elif isinstance(widget, QTableWidget):
                self._translate_table(widget)
            elif isinstance(widget, QTreeWidget):
                self._translate_tree(widget)

            for action in widget.actions():
                self._translate_action(action)
            menu = widget.findChild(QMenu)
            if menu is not None:
                self._translate_menu(menu)

        menu_bar = root.findChild(QMenuBar)
        if menu_bar is not None:
            self._translate_menu(menu_bar)
        for action in root.actions():
            self._translate_action(action)

    def retranslate_all(self, root: QWidget | None = None) -> None:
        app = QApplication.instance()
        if app is None:
            return
        if root is not None:
            self.retranslate_widget(root)
            return
        for widget in app.topLevelWidgets():
            if widget.isVisible():
                self.retranslate_widget(widget)

    def install_event_filter(self, app: QApplication) -> None:
        manager = self

        class _Filter(QObject):
            def eventFilter(self, obj, event):
                if event.type() == QEvent.Type.Show and isinstance(obj, QWidget):
                    # 对话框在显示后补一次翻译；已处理的主窗口不会重复覆盖源文本
                    if not obj.property("_i18n_done"):
                        obj.setProperty("_i18n_done", True)
                        manager.retranslate_widget(obj)
                return False

        self._filter = _Filter(app)
        app.installEventFilter(self._filter)


translation_manager = TranslationManager()
