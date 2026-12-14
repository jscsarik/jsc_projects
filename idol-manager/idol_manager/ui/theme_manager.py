"""Application-wide, reversible UI themes; preferences never touch save databases."""
import re
from functools import lru_cache
from PySide6.QtCore import QObject,QEvent,QSettings,Signal,Qt,QTimer
from PySide6.QtGui import QColor,QPalette
from PySide6.QtWidgets import QApplication,QWidget,QPushButton,QMenu,QTableView,QMainWindow
from shiboken6 import isValid
from .theme import STYLE


def dark_color(value,kind='foreground'):
    color=QColor(value)
    hue,saturation,lightness,alpha=color.getHslF()
    if kind=='background':
        if lightness>.86:return '#393d4d' if saturation<.35 else '#403c51'
        if lightness>.65:return '#575064'
        color.setHslF(hue,saturation*.55,min(.31,max(.22,lightness)),alpha)
    elif kind=='border':
        return '#6e647f' if lightness>.65 else '#897a9b'
    else:
        # Foreground white must stay white; background white must turn dark.
        color.setHslF(hue if hue>=0 else 0,saturation*.55,max(.79,lightness),alpha)
    return color.name()


@lru_cache(maxsize=256)
def dark_style(style):
    def declaration(match):
        prop,separator,value=match.groups();name=prop.lower()
        if 'background' in name:kind='background'
        elif name.startswith('border'):kind='border'
        elif name in ('color','selection-color'):kind='foreground'
        else:return match[0]
        value=re.sub(r'#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b|\b(?:white|black)\b',
            lambda token:dark_color(token[0],kind),value,flags=re.I)
        return prop+separator+value
    return re.sub(r'([\w-]+)(\s*:\s*)([^;{}]+)',declaration,style)


DARK_EXTRA='''
QWidget {background:#303342;color:#f0edf6;}
QLabel {background:transparent;}
QFrame#sidebar {background:#383446;border-color:#625a71;}
QFrame#game_header {background:#393648;border-color:#655b75;}
QLabel#brand,QLabel#title,QLabel#game_date {color:#ddbfef;}
QPushButton {background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #655875,stop:1 #50465f);
 border-color:#82728f;border-top-color:#9b88aa;border-bottom-color:#3b3447;color:#f5f0fa;}
QPushButton:hover {background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #79668c,stop:1 #635474);border-color:#bea1d1;}
QPushButton:pressed {background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #493f59,stop:1 #605170);border-top-color:#393243;border-bottom-color:#a58cb8;}
QPushButton:focus {border-color:#d7b4ef;}
QPushButton:checked,QPushButton[navActive="true"] {background:#725886;color:#fff7ff;border-color:#ccace2;}
QPushButton:disabled,QPushButton#advanceDay:disabled {background:#3c3d4b;color:#aaa6b7;border-color:#575565;}
QPushButton#advanceDay {background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #49695e,stop:1 #385247);color:#d7f5e9;border-color:#72968a;}
QPushButton#advanceDay:hover {background:#537d6d;border-color:#a3d2bd;}
QPushButton#advanceDay:pressed {background:#324f44;}
QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox,QTextEdit,QPlainTextEdit,QTextBrowser {
 background:#393d4d;color:#f0edf6;border-color:#736981;selection-background-color:#755b8b;selection-color:#fff;}
QLineEdit {placeholder-text-color:#c0b7cd;}
QLineEdit:focus,QComboBox:focus,QSpinBox:focus,QDoubleSpinBox:focus,QTextEdit:focus,QPlainTextEdit:focus {border-color:#cfafe6;}
QLineEdit:disabled,QComboBox:disabled,QSpinBox:disabled,QDoubleSpinBox:disabled {background:#353746;color:#aaa6b7;border-color:#575565;}
QTableView,QListView {background:#393d4d;alternate-background-color:#424657;color:#f0edf6;
 selection-background-color:#755b8b;selection-color:#fff;border-color:#655d75;}
QTableView::item {background:#393d4d;color:#f0edf6;border-bottom-color:#505064;}
QTableView::item:alternate {background:#424657;}
QTableView::item:selected,QListView::item:selected {background:#755b8b;color:#fff;}
QTableView::item:focus {color:#fff7ff;}
QHeaderView::section {background:#4c425b;color:#eadcf5;border-color:#71627f;}
QTableCornerButton::section {background:#4c425b;border:1px solid #71627f;}
QTabWidget::pane {background:#353747;border-color:#655d75;}
QTabBar::tab {background:#454152;color:#ded7e9;}
QTabBar::tab:selected {background:#725886;color:#fff7ff;}
QTabBar::tab:hover:!selected {background:#5e506d;}
QMenu,QComboBox QAbstractItemView {background:#3c3b4d;color:#f0edf6;border:1px solid #857294;}
QMenu::item:selected,QComboBox QAbstractItemView::item:selected {background:#755b8b;color:#fff;}
QMenu::item:disabled {color:#a9a4b5;}
QToolTip {background:#393046;color:#f3eafa;border-color:#8d6aa5;}
QScrollBar {background:#333646;}
QScrollBar::handle {background:#8d7b9d;}
QScrollBar::handle:hover {background:#b29ac5;}
QScrollBar::add-line,QScrollBar::sub-line,QScrollBar::add-page,QScrollBar::sub-page {background:#333646;}
QCheckBox,QRadioButton,QGroupBox {color:#e9e6f0;}
QCheckBox::indicator,QRadioButton::indicator {border:1px solid #b69bca;background:#393d4d;}
QCheckBox::indicator:checked,QRadioButton::indicator:checked {background:#b995d9;}
QCheckBox:focus,QRadioButton:focus {color:#e6c9fa;}
QCheckBox:disabled,QRadioButton:disabled {color:#aaa6b7;}
QCheckBox::indicator:disabled,QRadioButton::indicator:disabled {border-color:#706b7e;background:#484654;}
QProgressBar {background:#464052;color:#f6f0fc;}
'''


class ThemeManager(QObject):
    changed=Signal(str)

    def __init__(self,application,settings_path):
        super().__init__(application)
        self.app=application;self.settings=QSettings(str(settings_path),QSettings.Format.IniFormat)
        self.light_palette=QPalette(application.palette());self._busy=False
        self._layout_snapshot=None;self._layout_generation=0
        self.mode='light';application.theme_manager=self
        application.installEventFilter(self)
        self.set_mode(str(self.settings.value('appearance/theme','light')),persist=False)

    def _stage(self,widget):
        current=widget
        while current:
            if current.objectName()=='battleStage':return True
            current=current.parentWidget()
        return False

    def _style_widget(self,widget):
        if self._stage(widget):return
        current=widget.styleSheet()
        applied=getattr(widget,'_theme_applied_style',None)
        if current!=applied:widget._theme_light_style=current
        original=getattr(widget,'_theme_light_style',current)
        # Start/main windows repeat the application stylesheet in light mode.
        # In dark mode inherit the same application rules instead of installing
        # another full copy and repolishing every descendant a second time.
        rendered=('' if original==STYLE else dark_style(original)) if self.mode=='dark' else original
        widget._theme_applied_style=rendered
        if current!=rendered:widget.setStyleSheet(rendered)

    def eventFilter(self,obj,event):
        if not self._busy and isinstance(obj,QWidget) and event.type() in (QEvent.Type.Polish,QEvent.Type.Show,QEvent.Type.StyleChange):
            self._busy=True
            try:self._style_widget(obj)
            finally:self._busy=False
        return False

    def _hold_layout(self):
        self._layout_generation+=1
        if self._layout_snapshot is None:
            tables=[];docks=[];windows=[]
            for widget in self.app.allWidgets():
                if not widget.isVisible():continue
                if widget.isWindow():
                    windows.append((widget,widget.size(),widget.updatesEnabled()));widget.setUpdatesEnabled(False)
                if isinstance(widget,QMainWindow):docks.append((widget,widget.saveState()))
                if isinstance(widget,QTableView):
                    headers=[]
                    for header in (widget.horizontalHeader(),widget.verticalHeader()):
                        headers.append((header,header.saveState(),header.blockSignals(True)))
                    tables.append((widget,widget.window().size(),headers,widget.horizontalScrollBar().value(),widget.verticalScrollBar().value()))
            self._layout_snapshot=(tables,docks,windows)
        self.app.setProperty('themeLayoutChanging',bool(self._layout_snapshot[0]))
        return self._layout_generation

    def _restore_layout(self,generation,finish=False):
        if generation!=self._layout_generation or self._layout_snapshot is None:return
        tables,docks,windows=self._layout_snapshot
        sizes={w:size for w,size,_ in windows if isValid(w)}
        for widget,state in docks:
            if isValid(widget) and widget.window().size()==sizes.get(widget.window(),widget.window().size()):widget.restoreState(state)
        for table,window_size,headers,hscroll,vscroll in tables:
            if not isValid(table):continue
            if table.window().size()==window_size:
                previous=getattr(table,'_restoring_columns',False);table._restoring_columns=True
                try:
                    for header,state,_ in headers:
                        if isValid(header):header.restoreState(state)
                    table.horizontalScrollBar().setValue(hscroll);table.verticalScrollBar().setValue(vscroll)
                finally:table._restoring_columns=previous
        if not finish:return
        self._layout_snapshot=None;self.app.setProperty('themeLayoutChanging',False)
        for table,window_size,headers,_,_ in tables:
            for header,_,blocked in headers:
                if isValid(header):header.blockSignals(blocked)
            if isValid(table) and table.window().size()!=window_size:
                table._queue_uniform_columns() if hasattr(table,'_queue_uniform_columns') else None
                pager=getattr(table,'_portrait_pager',None)
                if pager:pager.signature=None;pager.queue()
        for window,_,enabled in windows:
            if isValid(window):window.setUpdatesEnabled(enabled)

    def set_mode(self,mode,persist=True):
        mode=mode if mode in ('light','dark') else 'light'
        generation=self._hold_layout()
        self.mode=mode;self._busy=True
        try:
            palette=QPalette(self.light_palette)
            if mode=='dark':
                for role,color in ((QPalette.ColorRole.Window,'#303342'),(QPalette.ColorRole.WindowText,'#f0edf6'),
                    (QPalette.ColorRole.Base,'#393d4d'),(QPalette.ColorRole.AlternateBase,'#424657'),
                    (QPalette.ColorRole.Text,'#f0edf6'),(QPalette.ColorRole.Button,'#5b4f6b'),
                    (QPalette.ColorRole.ButtonText,'#f5f0fa'),(QPalette.ColorRole.Highlight,'#755b8b'),
                    (QPalette.ColorRole.HighlightedText,'#ffffff'),(QPalette.ColorRole.PlaceholderText,'#c0b7cd'),
                    (QPalette.ColorRole.Link,'#dcc0f5'),(QPalette.ColorRole.LinkVisited,'#d2b9df'),
                    (QPalette.ColorRole.ToolTipBase,'#393046'),(QPalette.ColorRole.ToolTipText,'#f3eafa'),
                    (QPalette.ColorRole.Light,'#9b88aa'),(QPalette.ColorRole.Mid,'#82728f'),
                    (QPalette.ColorRole.Dark,'#3b3447'),(QPalette.ColorRole.Shadow,'#292534')):
                    palette.setColor(role,QColor(color))
                palette.setColor(QPalette.ColorGroup.Disabled,QPalette.ColorRole.Text,QColor('#aaa4b5'))
                palette.setColor(QPalette.ColorGroup.Disabled,QPalette.ColorRole.ButtonText,QColor('#aaa4b5'))
            self.app.setPalette(palette)
            self.app.setStyleSheet(dark_style(STYLE)+DARK_EXTRA if mode=='dark' else STYLE)
            for widget in self.app.allWidgets():self._style_widget(widget)
        finally:
            self._busy=False
            QTimer.singleShot(0,lambda:self._restore_layout(generation))
            QTimer.singleShot(75,lambda:self._restore_layout(generation,True))
        if persist:self.settings.setValue('appearance/theme',mode);self.settings.sync()
        self.changed.emit(mode)


def settings_button(parent):
    button=QPushButton('⚙',parent);button.setAccessibleName('화면 테마 설정')
    button.setToolTip('화면 설정');button.setFixedSize(30,30)
    button.setStyleSheet('padding:0;border-radius:8px;font-size:18px;')
    menu=QMenu(button)
    manager=getattr(QApplication.instance(),'theme_manager',None)
    for mode,title in (('light','라이트 모드'),('dark','다크 모드')):
        action=menu.addAction(title);action.setCheckable(True)
        action.setData(mode)
        action.triggered.connect(lambda checked=False,m=mode:manager and manager.set_mode(m))
        if manager:
            action.setChecked(manager.mode==mode)
    menu.aboutToShow.connect(lambda:[action.setChecked(manager.mode==action.data()) for action in menu.actions()] if manager else None)
    if manager:
        from .broadcast_settings import presentation_settings,add_presentation_menu
        add_presentation_menu(menu,presentation_settings(manager.settings.fileName()))
    button.setMenu(menu)
    return button
