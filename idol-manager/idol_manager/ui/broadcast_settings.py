"""User presentation preferences. No database or game-service dependency."""
from pathlib import Path
from PySide6.QtCore import QObject,QSettings,Signal
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QActionGroup

MODES=(('classic','포토 콜라주 무대'),('broadcast','음악방송형 화면 (실험)'))
LEVELS=(('off','끔'),('low','낮음'),('normal','보통'),('high','높음'))
SPEEDS=(('normal','보통'),('fast','빠르게'),('slow','느리게'),('manual','수동 진행'))

class BattlePresentationSettings(QObject):
    changed=Signal()
    def __init__(self,path,parent=None):
        super().__init__(parent)
        self.settings=QSettings(str(path),QSettings.Format.IniFormat)
    def value(self,key):
        choices={'mode':MODES,'intensity':LEVELS,'speed':SPEEDS}[key]
        fallback={'mode':'classic','intensity':'normal','speed':'normal'}[key]
        value=str(self.settings.value('battle/'+key,fallback))
        return value if value in dict(choices) else fallback
    def update(self,**values):
        changed=False
        for key,value in values.items():
            choices={'mode':MODES,'intensity':LEVELS,'speed':SPEEDS}[key]
            if value in dict(choices) and self.value(key)!=value:
                self.settings.setValue('battle/'+key,value);changed=True
        if changed:self.settings.sync();self.changed.emit()

def presentation_settings(settings_dir):
    app=QApplication.instance()
    manager=getattr(app,'theme_manager',None)
    folder=Path(manager.settings.fileName()).parent if manager else Path(settings_dir)
    path=(folder/'battle_presentation.ini').resolve()
    registry=getattr(app,'_battle_preferences',None)
    if registry is None:registry={};app._battle_preferences=registry
    key=str(path)
    if key not in registry:registry[key]=BattlePresentationSettings(path,app)
    return registry[key]

def add_presentation_menu(menu,prefs):
    menu.addSeparator()
    for key,title,choices in (('mode','대결 화면',MODES),('intensity','대결 연출 강도',LEVELS),('speed','대결 재생 속도',SPEEDS)):
        sub=menu.addMenu(title);group=QActionGroup(sub);group.setExclusive(True)
        actions=[]
        for value,label in choices:
            action=sub.addAction(label);action.setCheckable(True);action.setData(value);group.addAction(action)
            action.triggered.connect(lambda checked=False,k=key,v=value:prefs.update(**{k:v}))
            actions.append(action)
        def sync(actions=actions,key=key):
            for action in actions:action.setChecked(action.data()==prefs.value(key))
        sub.aboutToShow.connect(sync);sync()
