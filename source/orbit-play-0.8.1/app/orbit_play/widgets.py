"""Upvo remote's native controls: frosted panels over a landscape, drawn by Qt on every system."""
from PyQt6.QtCore import QEvent, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPainterPath, QPixmap, QRegion
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from .i18n import tr
from .runtime import ROOT

ASSETS = ROOT / 'assets'
NIGHT, TEXT, SOFT, VIOLET, LILAC, ERROR = '#0B0616', '#F8F5FF', '#CFC5E2', '#873BFF', '#CDB4FF', '#FFC2AE'

STYLE = f'''
* {{ font-family: "Outfit"; font-size: 15px; color: {TEXT}; }}
QWidget#clear, QScrollArea, QScrollArea > QWidget > QWidget, QLabel {{ background: transparent; border: 0; }}
QLabel#soft, QCheckBox#soft {{ color: {SOFT}; }}
QLabel#small {{ color: {SOFT}; font-size: 13px; }}
QLabel#lilac {{ color: {LILAC}; }}
QLabel#error {{ color: {ERROR}; font-size: 14px; }}
QLabel#title {{ font-family: "Outfit SemiBold"; font-size: 27px; }}
QLabel#hero {{ font-family: "Outfit SemiBold"; font-size: 46px; }}
QLabel#heroSoft {{ color: #E9DFFF; font-size: 18px; }}
QLabel#heading {{ font-family: "Outfit SemiBold"; font-size: 17px; }}
QLabel#clock {{ font-size: 17px; color: {SOFT}; }}
QLabel#pill {{ background: rgba(255,255,255,28); border-radius: 19px; padding: 8px 18px; }}
/* One surface for what belongs together, and thin lines between its parts. */
QFrame#panel, QFrame#card, QFrame#rail {{ background: rgba(22,10,50,150); border: 0; }}
QFrame#panel, QFrame#card {{ border-radius: 30px; }}
QFrame#rail {{ border-radius: 44px; }}
QFrame#cell {{ background: rgba(255,255,255,16); border-radius: 24px; }}
QFrame#cellOn {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 rgba(150,84,255,150), stop:1 rgba(104,42,214,110)); border-radius: 24px; }}
QFrame#rule {{ background: rgba(207,178,255,38); max-height: 1px; min-height: 1px; border: 0; }}
QFrame#gap {{ background: rgba(207,178,255,60); border: 0; }}
QFrame#sheet {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #3B2170, stop:.75 #1D0F38); border: 0; border-radius: 36px; }}
QFrame#stage {{ background: #07030F; border-radius: 30px; }}
QFrame#stageFull {{ background: black; border-radius: 0; }}
QFrame#hubBar {{ background: rgba(22,10,50,170); border-radius: 34px; }}
QFrame#hubFloat {{ background: rgba(22,10,50,225); border-radius: 34px; }}
QLabel#warning {{ background: rgba(255,180,154,30); color: {ERROR}; border-radius: 20px; padding: 14px 18px; }}
QLabel#message {{ background: rgba(22,10,50,205); border-radius: 22px; padding: 13px 22px; }}
QLabel#messageError {{ background: rgba(58,18,40,215); color: {ERROR}; border-radius: 22px; padding: 13px 22px; }}
QLabel#step {{ color: {SOFT}; background: rgba(255,255,255,16); border-radius: 18px; padding: 9px 18px; }}
QLabel#stepOn {{ font-family: "Outfit SemiBold"; background: {VIOLET}; color: white; border-radius: 18px; padding: 9px 18px; }}
QLabel#stepDone {{ background: rgba(135,59,255,80); border-radius: 18px; padding: 9px 18px; }}

QPushButton {{ min-height: 22px; padding: 12px 22px; border-radius: 23px; font-size: 16px;
    background: rgba(255,255,255,30); border: 1px solid transparent; }}
QPushButton:hover {{ background: rgba(255,255,255,50); }}
QPushButton:pressed {{ background: rgba(255,255,255,22); }}
QPushButton:disabled {{ color: rgba(248,245,255,110); background: rgba(255,255,255,14); }}
QPushButton#solid {{ font-family: "Outfit SemiBold"; color: white; background: {VIOLET}; }}
QPushButton#solid:hover {{ background: #7A2FF0; }}
QPushButton#solid:pressed {{ background: #6A22DC; }}
QPushButton#solid:disabled {{ color: rgba(255,255,255,130); background: rgba(135,59,255,90); }}
QPushButton#big {{ font-family: "Outfit SemiBold"; font-size: 19px; min-height: 28px; padding: 16px 34px; border-radius: 30px; color: white; background: {VIOLET}; }}
QPushButton#big:hover {{ background: #7A2FF0; }}
QPushButton#big:pressed {{ background: #6A22DC; }}
QPushButton#big:disabled {{ color: rgba(255,255,255,130); background: rgba(135,59,255,90); }}
QPushButton#bigSoft {{ font-size: 18px; min-height: 28px; padding: 16px 28px; border-radius: 30px; background: rgba(255,255,255,34); }}
QPushButton#bigSoft:hover {{ background: rgba(255,255,255,54); }}
QPushButton#link {{ color: {LILAC}; background: transparent; padding: 8px 10px; border-radius: 19px; }}
QPushButton#link:hover {{ color: white; background: rgba(255,255,255,16); }}
QPushButton#link:disabled {{ color: rgba(205,180,255,110); }}
QPushButton#pick {{ text-align: left; padding: 0; min-height: 58px; border-radius: 24px; background: rgba(255,255,255,16); }}
QPushButton#pickOn {{ text-align: left; padding: 0; min-height: 58px; border-radius: 24px; background: rgba(135,59,255,100); }}
QPushButton#go {{ padding: 0; min-width: 34px; max-width: 34px; min-height: 34px; max-height: 34px; border-radius: 18px; background: rgba(255,255,255,20); }}
QPushButton#go:hover {{ background: rgba(255,255,255,50); }}
QPushButton#may, QPushButton#mayNot {{ padding: 0; min-width: 38px; max-width: 38px; min-height: 38px; max-height: 38px; border-radius: 20px; background: {VIOLET}; }}
QPushButton#mayNot {{ background: rgba(11,6,22,120); border: 1px dashed rgba(255,255,255,70); }}
QPushButton#may:hover {{ background: #7A2FF0; }}
QPushButton#mayNot:hover {{ background: rgba(255,255,255,40); }}
QLabel#avatar {{ font-family: "Outfit SemiBold"; font-size: 19px; background: {VIOLET}; color: white; border-radius: 23px; }}
QPushButton#key {{ padding: 6px 14px; border-radius: 15px; font-size: 14px; min-height: 18px; }}
QPushButton#keyOn {{ padding: 6px 14px; border-radius: 15px; font-size: 14px; min-height: 18px; background: {VIOLET}; color: white; }}
QPushButton#segment {{ color: {SOFT}; background: transparent; border-radius: 20px; padding: 9px 14px; min-height: 22px; }}
QPushButton#segment:hover {{ background: rgba(255,255,255,18); }}
QPushButton#segment:checked {{ font-family: "Outfit SemiBold"; background: {VIOLET}; color: white; }}
QPushButton#segment:checked:disabled {{ background: rgba(135,59,255,110); }}
QPushButton#fold {{ text-align: left; background: transparent; padding: 14px 20px; border-radius: 23px; }}
QToolButton {{ color: {SOFT}; background: transparent; border: 1px solid transparent; border-radius: 34px; font-size: 12px; padding: 9px 2px 8px; }}
QToolButton:hover {{ background: rgba(255,255,255,20); color: {TEXT}; }}
QToolButton:checked {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #9450FF, stop:1 #6A22DC); color: white; }}
QToolButton#hub, QToolButton#hubOn, QToolButton#hubOff, QToolButton#hubLeave {{ color: {TEXT}; border-radius: 25px; padding: 9px 12px 8px; }}
QToolButton#hubOn {{ background: rgba(135,59,255,120); }}
QToolButton#hubOff {{ background: rgba(255,255,255,12); color: {SOFT}; }}
QToolButton#hub:hover {{ background: rgba(255,255,255,26); }}
QToolButton#hubOn:hover {{ background: rgba(135,59,255,170); }}
QToolButton#hubOff:hover {{ background: rgba(255,255,255,30); }}
QToolButton#hubLeave:hover {{ background: rgba(224,70,96,170); }}
QToolButton#hub:disabled, QToolButton#hubOn:disabled, QToolButton#hubOff:disabled {{ color: rgba(248,245,255,90); background: transparent; }}
QPushButton:focus, QPushButton#solid:focus, QPushButton#big:focus, QPushButton#bigSoft:focus, QPushButton#link:focus, QPushButton#go:focus, QPushButton#segment:focus, QPushButton#fold:focus,
QToolButton:focus, QComboBox:focus {{ border: 1px solid white; }}

QFrame#track {{ background: rgba(8,3,20,120); border-radius: 25px; }}
QLineEdit, QComboBox {{ min-height: 26px; padding: 12px 20px; border-radius: 25px; font-size: 17px; background: rgba(8,3,20,130);
    border: 1px solid rgba(207,178,255,45); selection-background-color: {VIOLET}; }}
QLineEdit:focus {{ border: 1px solid {LILAC}; }}
QLineEdit:disabled, QComboBox:disabled {{ color: rgba(248,245,255,120); }}
QLineEdit[bad="true"] {{ border: 1px solid {ERROR}; }}
QLineEdit#code {{ font-size: 23px; letter-spacing: 8px; }}
QComboBox::drop-down {{ border: 0; width: 42px; }}
QComboBox::down-arrow {{ image: url("{(ASSETS / 'icons/down.png').as_posix()}"); width: 18px; height: 18px; }}
QComboBox QAbstractItemView {{ background: #241640; border: 1px solid rgba(207,178,255,60); outline: 0; padding: 6px; selection-background-color: {VIOLET}; }}
QComboBox#compact {{ padding: 7px 16px; font-size: 14px; border-radius: 18px; min-height: 22px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 6px 2px; }}
QScrollBar::handle:vertical {{ background: rgba(255,255,255,60); border-radius: 3px; min-height: 40px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; height: 0; }}
QToolTip {{ color: {TEXT}; background: #241640; border: 1px solid rgba(207,178,255,60); padding: 6px; }}
'''


def load_fonts():
    for path in sorted((ASSETS / 'fonts').glob('*.ttf')):
        QFontDatabase.addApplicationFont(str(path))


def font(size, weight=''):
    face = QFont('Outfit' + (f' {weight}' if weight else ''))
    face.setPixelSize(size)
    return face


def icon(name):
    return QIcon(str(ASSETS / f'icons/{name}.png'))


def picture(name, width, ratio=1.0, crop=False):
    """An image scaled for the screen it is shown on, without its empty edges when asked."""
    source = QPixmap(str(ASSETS / 'brand' / name))
    if crop:
        source = source.copy(QRegion(source.mask()).boundingRect())
    source = source.scaledToWidth(round(width * ratio), Qt.TransformationMode.SmoothTransformation)
    source.setDevicePixelRatio(ratio)
    return source


def column(parent=None, spacing=0, margins=(0, 0, 0, 0)):
    layout = QVBoxLayout(parent) if parent is not None else QVBoxLayout()
    layout.setSpacing(spacing)
    layout.setContentsMargins(*margins)
    return layout


def row(parent=None, spacing=0, margins=(0, 0, 0, 0)):
    layout = QHBoxLayout(parent) if parent is not None else QHBoxLayout()
    layout.setSpacing(spacing)
    layout.setContentsMargins(*margins)
    return layout


class Words(QLabel):
    """Text that wraps and takes the height its width needs, and no more."""

    def __init__(self, value):
        super().__init__(value)
        self.setWordWrap(True)
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        policy.setHorizontalStretch(1)
        self.setSizePolicy(policy)

    def minimumSizeHint(self):
        # QLabel's own is the height of its narrowest column, which would stretch every page.
        return QSize(40, self.heightForWidth(max(40, self.width())) if self.testAttribute(Qt.WidgetAttribute.WA_Resized) else self.fontMetrics().height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.updateGeometry()


def text(value='', name='', wrap=True):
    label = Words(value) if wrap else QLabel(value)
    label.setObjectName(name)
    return label


def button(label, name='', action=None):
    made = QPushButton(label)
    made.setObjectName(name)
    # A click never leaves a focus ring; the Tab key still reaches every control.
    made.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    made.setCursor(Qt.CursorShape.PointingHandCursor)
    made.setAutoDefault(False)
    if action is not None:
        made.clicked.connect(lambda *_: action())
    return made


def go(label, action):
    made = button('', 'go', action)
    made.setIcon(icon('arrow'))
    made.setIconSize(QSize(18, 18))
    made.setAccessibleName(label)
    made.setToolTip(label)
    return made


def frame(name):
    made = QFrame()
    made.setObjectName(name)
    return made


def rename(widget, name):
    """Give a widget another style of the sheet, drawn again only when it changes."""
    if widget.objectName() != name:
        widget.setObjectName(name)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


def empty(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget() is not None:
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout() is not None:
            empty(item.layout())


class Backdrop(QWidget):
    """The landscape, filling the window whatever its shape."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.source = QPixmap(str(ASSETS / 'brand/bitpress-background.png'))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        size = self.source.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding)
        painter.drawPixmap((self.width() - size.width()) // 2, (self.height() - size.height()) // 2, size.width(), size.height(), self.source)


class NavButton(QToolButton):
    def __init__(self, name, label, action):
        super().__init__()
        self.setIcon(icon(name))
        self.setIconSize(QSize(24, 24))
        self.setText(label)
        self.setToolTip(label)
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.setFixedSize(100, 70)
        self.clicked.connect(lambda *_: action())

    def paintEvent(self, event):
        # The style draws the button; the label is drawn here so a long one can take two lines.
        label, picture_ = self.text(), self.icon()
        self.blockSignals(True)
        super().setText('')
        super().setIcon(QIcon())
        super().paintEvent(event)
        super().setText(label)
        super().setIcon(picture_)
        self.blockSignals(False)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setOpacity(1 if self.isChecked() or self.underMouse() else .82)
        picture_.paint(painter, self.width() // 2 - 12, 9, 24, 24)
        painter.setFont(font(12))
        painter.setPen(QColor(TEXT))
        painter.drawText(QRectF(3, 35, self.width() - 6, self.height() - 38),
                         int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap), label)


class Switch(QCheckBox):
    def __init__(self):
        super().__init__()
        self.setFixedSize(46, 28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def hitButton(self, position):
        return self.rect().contains(position)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(1 if self.isEnabled() else .45)
        painter.setPen(QColor('white') if self.hasFocus() else Qt.PenStyle.NoPen)
        painter.setBrush(QColor(VIOLET) if self.isChecked() else QColor(255, 255, 255, 46))
        painter.drawRoundedRect(QRectF(.5, .5, 45, 27), 13.5, 13.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor('white'))
        right = self.isChecked() != (self.layoutDirection() == Qt.LayoutDirection.RightToLeft)
        painter.drawEllipse(QRectF(22 if right else 4, 4, 20, 20))


class SwitchRow(QWidget):
    """A setting that is on or off, with what it does under its name. The whole row answers a click."""

    def __init__(self, label, detail=''):
        super().__init__()
        self.setObjectName('clear')
        layout = row(self, 18, (0, 14, 0, 14))
        words = column(spacing=3)
        words.addWidget(text(label))
        self.detail = text(detail, 'small')
        words.addWidget(self.detail)
        if not detail:
            self.detail.hide()
        layout.addLayout(words, 1)
        self.box = Switch()
        self.box.setAccessibleName(label)
        layout.addWidget(self.box, 0, Qt.AlignmentFlag.AlignTop)

    def mouseReleaseEvent(self, event):
        if self.box.isEnabled() and self.rect().contains(event.position().toPoint()):
            self.box.click()


class Segments(QFrame):
    """One choice of a few, side by side."""

    def __init__(self, options, label):
        super().__init__()
        self.setObjectName('track')
        self.setAccessibleName(label)
        layout = row(self, 4, (5, 5, 5, 5))
        self.group, self.buttons = QButtonGroup(self), {}
        for value, name in options:
            made = button(name, 'segment')
            made.setCheckable(True)
            made.setAccessibleName(f'{label}: {name}')
            self.group.addButton(made)
            self.buttons[value] = made
            layout.addWidget(made, 1)

    def value(self):
        return next((value for value, made in self.buttons.items() if made.isChecked()), None)

    def choose(self, value):
        if value in self.buttons:
            self.buttons[value].setChecked(True)


class Field(QLineEdit):
    def __init__(self, placeholder='', limit=0, name=''):
        super().__init__()
        self.setObjectName(name)
        self.setPlaceholderText(placeholder)
        if limit:
            self.setMaxLength(limit)
        self.fault = text('', 'error')
        self.fault.hide()
        self.textEdited.connect(lambda *_: self.complain(''))

    def complain(self, message):
        """Show what is wrong with the entry, or clear it. True when nothing is."""
        self.fault.setText(message)
        self.fault.setVisible(bool(message))
        self.setProperty('bad', bool(message))
        self.style().unpolish(self)
        self.style().polish(self)
        if message:
            self.setFocus()
        return not message


class Stepper(QWidget):
    """A number with buttons and arrow keys to change it."""

    def __init__(self, low, high, step, label):
        super().__init__()
        self.setObjectName('clear')
        self.low, self.high, self.step = low, high, step
        layout = column(self)
        line = row(spacing=8)
        self.field = Field()
        self.field.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.field.setAccessibleName(label)
        self.field.installEventFilter(self)
        self.less, self.more = button('−', '', lambda: self.move(-1)), button('+', '', lambda: self.move(1))
        for made in (self.less, self.more):
            made.setFixedWidth(56)
            made.setAccessibleName(f'{label} {made.text()}')
        line.addWidget(self.less)
        line.addWidget(self.field, 1)
        line.addWidget(self.more)
        layout.addLayout(line)
        layout.addWidget(self.field.fault)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.move(1 if event.key() == Qt.Key.Key_Up else -1)
            return True
        return super().eventFilter(watched, event)

    def value(self):
        """The number typed, or None when it is not one the setting takes."""
        try:
            number = float(self.field.text().strip().replace(',', '.'))
        except ValueError:
            return None
        return number if self.low <= number <= self.high and (number / self.step).is_integer() else None

    def set(self, number):
        self.field.setText(f'{number:g}')
        self.field.complain('')

    def move(self, direction):
        now = self.value()
        self.set(min(self.high, max(self.low, (self.low if now is None else now) + direction * self.step)))


class Fold(QFrame):
    """A part of the screen that opens under its title."""

    def __init__(self, title):
        super().__init__()
        self.setObjectName('cell')
        layout = column(self)
        self.head = button(title, 'fold', self.toggle)
        self.body = QWidget()
        self.body.setObjectName('clear')
        self.content = column(self.body, 12, (18, 2, 18, 18))
        self.arrow = QLabel()
        head = row()
        head.addWidget(self.head, 1)
        head.addWidget(self.arrow)
        head.addSpacing(18)
        layout.addLayout(head)
        layout.addWidget(self.body)
        self.open(False)

    def open(self, shown):
        self.body.setVisible(shown)
        self.arrow.setPixmap(icon('up' if shown else 'down').pixmap(QSize(18, 18)))

    def toggle(self):
        self.open(self.body.isHidden())


class Scroll(QScrollArea):
    """A page as wide as the window allows, up to a comfortable width, in the middle. high: it begins at the top."""

    def __init__(self, inner, width, high=False):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        holder = QWidget()
        holder.setObjectName('clear')
        line = row(holder, 0, (4, 4, 8, 4))
        inner.setMaximumWidth(width)
        line.addStretch(1)
        middle = column()
        if not high:
            middle.addStretch(1)
        middle.addWidget(inner)
        middle.addStretch(1)
        line.addLayout(middle, 1000)
        line.addStretch(1)
        self.setWidget(holder)


class Sheet(QWidget):
    """A question over the window. What is behind it is out of reach until it is answered."""
    closed = pyqtSignal()

    def __init__(self, parent, behind, title, width=560):
        super().__init__(parent)
        self.behind, self.width_ = behind, width
        self.panel = QFrame(self)
        self.panel.setObjectName('sheet')
        self.content = column(self.panel, 14, (30, 28, 30, 28))
        heading = text(title, 'title')
        heading.setStyleSheet('font-size: 25px;')
        self.content.addWidget(heading)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        parent.installEventFilter(self)

    def buttons(self, confirm, action, danger=False):
        line = row(spacing=14)
        self.confirm = button(confirm, 'solid', action)
        line.addWidget(self.confirm)
        line.addWidget(button(tr('Cancel'), 'link', self.close))
        line.addStretch(1)
        self.content.addSpacing(6)
        self.content.addLayout(line)

    def open(self):
        self.behind.setEnabled(False)
        self.place()
        self.show()
        self.raise_()
        self.setFocus()

    def place(self):
        self.setGeometry(self.parent().rect())
        width = min(self.width_, self.width() - 48)
        self.panel.setFixedWidth(width)
        layout = self.panel.layout()
        layout.activate()
        height = layout.totalHeightForWidth(width)
        self.panel.setGeometry((self.width() - width) // 2, max(12, (self.height() - height) // 2), width, height)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize and self.isVisible():
            self.place()
        return False

    def paintEvent(self, event):
        QPainter(self).fillRect(self.rect(), QColor(11, 6, 22, 185))

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        self.behind.setEnabled(True)
        self.parent().removeEventFilter(self)
        self.closed.emit()
        self.deleteLater()
        super().closeEvent(event)


class Stick(QWidget):
    """Where a controller's stick is."""

    def __init__(self, label):
        super().__init__()
        self.setFixedSize(72, 72)
        self.setAccessibleName(label)
        self.at = (0, 0)

    def move_to(self, position):
        if tuple(position) != self.at:
            self.at = tuple(position)
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor(255, 255, 255, 60))
        painter.setBrush(QColor(11, 6, 22, 115))
        painter.drawEllipse(QRectF(.5, .5, 71, 71))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(LILAC))
        painter.drawEllipse(QRectF(27 + self.at[0] * 24, 27 + self.at[1] * 24, 18, 18))


class Level(QWidget):
    """How far a trigger is pressed."""

    def __init__(self, label):
        super().__init__()
        self.setFixedSize(130, 12)
        self.setAccessibleName(label)
        self.amount = 0

    def set(self, amount):
        if amount != self.amount:
            self.amount = amount
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(11, 6, 22, 130))
        painter.drawRoundedRect(QRectF(self.rect()), 6, 6)
        if self.amount > .02:
            painter.setBrush(QColor(LILAC))
            painter.drawRoundedRect(QRectF(0, 0, max(12, self.width() * min(1, self.amount)), 12), 6, 6)


class Lamp(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(10, 10)
        self.on = False

    def set(self, on):
        if on != self.on:
            self.on = on
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(LILAC) if self.on else QColor(255, 255, 255, 50))
        painter.drawEllipse(self.rect())
