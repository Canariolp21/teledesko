"""Pone en el idioma de Teledesko los textos que son de Qt: diálogos de ficheros y menús de los campos."""
from PySide6.QtCore import QCoreApplication, QLibraryInfo, QTranslator

# Qt solo trae portugués de Brasil: aquí, lo que en Portugal se dice de otra forma y lo que le falta.
PORTUGUESE = {
    "&Look in:": "&Procurar em:", "Files of &type:": "&Tipo de ficheiros:", "File &name:": "&Nome do ficheiro:",
    "Files": "Ficheiros", "All Files (*)": "Todos os ficheiros (*)",
    "Save": "Guardar", "&Save": "&Guardar", "Back": "Retroceder", "Go back": "Retroceder", "Alt+Up": "Alt+Cima",
    "Create a New Folder": "Criar uma nova pasta", "List View": "Vista de lista", "Detail View": "Vista detalhada",
    "Change to list view mode": "Mudar para a vista de lista",
    "Change to detail view mode": "Mudar para a vista detalhada", "Drive": "Unidade", "&Rename": "&Mudar o nome",
    "&Delete": "&Eliminar", "Delete": "Eliminar", "Show &hidden files": "Mostrar ficheiros &ocultos",
    "%1 already exists.\nDo you want to replace it?": "%1 já existe.\nPretende substituí-lo?",
    "&Undo": "&Anular", "Cu&t": "Cor&tar",
}

FILES = {"es": "qtbase_es", "pt": "qtbase_pt_BR"}


class QtTexts(QTranslator):
    def __init__(self, code):
        super().__init__()
        self.own = PORTUGUESE if code == "pt" else {}
        self.load(FILES[code], QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath))

    def translate(self, context, text, disambiguation=None, n=-1):
        # Sin traducción se devuelve el original: un texto vacío saldría en blanco.
        return self.own.get(text) or super().translate(context, text, disambiguation, n) or text


_installed = None


def translate_qt(code):
    global _installed
    if _installed:
        QCoreApplication.removeTranslator(_installed)
    _installed = QtTexts(code) if code in FILES else None  # en inglés no hace falta
    if _installed:
        QCoreApplication.installTranslator(_installed)
