"""Render real Qt controls: readable local styles and distinct interaction states."""
import os,tempfile,unittest
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM','windows')
from PySide6.QtCore import Qt,QPoint,QEvent
from PySide6.QtGui import QColor,QPalette,QPixmap,QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QLineEdit,QComboBox,QTableWidget,QTableWidgetItem,QTabWidget,QStyleOptionButton,QStyle
from idol_manager.ui.theme_manager import ThemeManager


def contrast(a,b):
    def luminance(c):
        rgb=[x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4 for x in (c.redF(),c.greenF(),c.blueF())]
        return sum(x*w for x,w in zip(rgb,(.2126,.7152,.0722)))
    hi,lo=sorted((luminance(a),luminance(b)),reverse=True)
    return (hi+.05)/(lo+.05)


class DarkThemeReadabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.manager=ThemeManager(self.app,Path(self.temp.name)/'appearance.ini')
        self.addCleanup(lambda:self.app.removeEventFilter(self.manager))
        self.addCleanup(lambda:self.manager.set_mode('light',persist=False))
        self.window=QWidget();self.window.resize(850,620);self.layout=QVBoxLayout(self.window);self.addCleanup(self.window.close)
    def show_dark(self):
        self.window.show();self.window.raise_();self.window.activateWindow()
        QTest.qWaitForWindowActive(self.window,3000)
        self.manager.set_mode('dark',persist=False);QTest.qWait(140)

    def test_short_hex_named_foregrounds_and_backgrounds_restore_exactly(self):
        labels=[]
        for style in ('background:#fff;color:#41334f;','background:white;color:black;','background:#eee5f8;color:#704690;','background:#444;color:white;'):
            label=QLabel('계약 기간 · 시즌 3 ~ 4 · 2시즌');label.setStyleSheet(style);self.layout.addWidget(label);labels.append((label,style))
        self.show_dark()
        for label,_ in labels:
            bg=label.palette().color(QPalette.ColorRole.Window);fg=label.palette().color(QPalette.ColorRole.WindowText)
            self.assertLess(bg.lightness(),110);self.assertGreaterEqual(contrast(bg,fg),4.5)
        self.manager.set_mode('light',persist=False);QTest.qWait(120)
        for label,style in labels:self.assertEqual(label.styleSheet(),style)

    def test_palette_text_placeholder_selection_and_disabled_readability(self):
        self.show_dark();p=self.app.palette()
        for bg,fg in ((QPalette.ColorRole.Window,QPalette.ColorRole.WindowText),(QPalette.ColorRole.Base,QPalette.ColorRole.Text),
            (QPalette.ColorRole.Base,QPalette.ColorRole.PlaceholderText),(QPalette.ColorRole.Button,QPalette.ColorRole.ButtonText),
            (QPalette.ColorRole.Highlight,QPalette.ColorRole.HighlightedText)):
            self.assertGreaterEqual(contrast(p.color(bg),p.color(fg)),4.5,(bg,fg))
        self.assertGreaterEqual(contrast(p.color(QPalette.ColorGroup.Disabled,QPalette.ColorRole.Base),p.color(QPalette.ColorGroup.Disabled,QPalette.ColorRole.Text)),3)

    def test_button_gradient_hover_press_and_keyboard_focus_without_size_changes(self):
        button=QPushButton('변경 사항 저장');button.setFixedSize(230,54);self.layout.addWidget(button)
        entry=QLineEdit();self.layout.addWidget(entry);self.show_dark();entry.setFocus();QTest.mouseMove(self.window,QPoint(800,580));QTest.qWait(40)
        def sample(state):
            option=QStyleOptionButton();button.initStyleOption(option);option.state=state
            pixmap=QPixmap(button.size());pixmap.fill(Qt.GlobalColor.transparent);painter=QPainter(pixmap)
            button.style().drawControl(QStyle.ControlElement.CE_PushButton,option,painter,button);painter.end()
            image=pixmap.toImage();return image.pixelColor(35,12).name(),image.pixelColor(35,40).name()
        enabled=QStyle.StateFlag.State_Enabled|QStyle.StateFlag.State_Active
        size=button.size();normal=sample(enabled);self.assertNotEqual(*normal)
        hover=sample(enabled|QStyle.StateFlag.State_MouseOver);self.assertNotEqual(normal,hover)
        pressed=sample(enabled|QStyle.StateFlag.State_Sunken);self.assertNotEqual(hover,pressed)
        clicks=[];button.clicked.connect(lambda:clicks.append(True));QTest.mouseClick(button,Qt.MouseButton.LeftButton);self.assertEqual(clicks,[True])
        button.setFocus();QTest.qWait(30);self.assertTrue(button.hasFocus())
        button.setEnabled(False);disabled=sample(QStyle.StateFlag.State_None);self.assertNotEqual(hover,disabled);self.assertEqual(button.size(),size)

    def test_native_widget_gallery(self):
        title=QLabel('부드러운 다크모드');title.setObjectName('title');self.layout.addWidget(title)
        self.layout.addWidget(QLabel('계약 정보와 선택 상태를 편하게 확인하세요.'))
        row=QHBoxLayout()
        for text in ('일반 버튼','선택됨','사용 불가','하루 진행 →'):
            b=QPushButton(text);row.addWidget(b)
            if text=='선택됨':b.setCheckable(True);b.setChecked(True)
            if text=='사용 불가':b.setEnabled(False)
            if text.startswith('하루'):b.setObjectName('advanceDay')
        self.layout.addLayout(row)
        entry=QLineEdit();entry.setPlaceholderText('아이돌 이름 검색');self.layout.addWidget(entry)
        combo=QComboBox();combo.addItems(['전체 기획사','우리 기획사']);self.layout.addWidget(combo)
        tabs=QTabWidget();table=QTableWidget(3,3);table.setAlternatingRowColors(True);table.setHorizontalHeaderLabels(['이름','계약 기간','연봉'])
        for r in range(3):
            for c,value in enumerate((f'가상 아이돌 {r+1}','시즌 3 ~ 4','4,300만원')):table.setItem(r,c,QTableWidgetItem(value))
        table.selectRow(1);tabs.addTab(table,'종합');tabs.addTab(QWidget(),'계약·경력');self.layout.addWidget(tabs)
        label=QLabel('현재 소속   ·   우리 기획사');label.setStyleSheet('background:#fff;color:#41334f;padding:12px;');self.layout.addWidget(label)
        self.show_dark()
        self.assertGreaterEqual(contrast(entry.palette().color(QPalette.ColorRole.Base),entry.palette().color(QPalette.ColorRole.PlaceholderText)),4.5)
        out=Path(__file__).resolve().parents[1]/'reports/themes';out.mkdir(exist_ok=True)
        self.window.grab().save(str(out/'dark_controls_20261129.png'))


if __name__=='__main__':unittest.main()
