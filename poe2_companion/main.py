from __future__ import annotations

import sys
import traceback
from pathlib import Path


def _install_crash_logger() -> None:
    from .app_security import sanitize_sensitive_text
    from .storage import DATA_DIR, ensure_data_dir

    def _handle_exception(exc_type, exc_value, exc_tb) -> None:
        tb_text = sanitize_sensitive_text("".join(traceback.format_exception(exc_type, exc_value, exc_tb)))
        safe_exc = sanitize_sensitive_text(str(exc_value))
        try:
            ensure_data_dir()
            (DATA_DIR / "crash_error.log").write_text(tb_text, encoding="utf-8")
        except Exception:
            pass
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox

            if QApplication.instance() is not None:
                QMessageBox.critical(
                    None,
                    "PoE 2 Companion — Error inesperado",
                    f"Ocurrió un error al iniciar o ejecutar la aplicación:\n\n{safe_exc}\n\n"
                    f"Detalles guardados en: {DATA_DIR / 'crash_error.log'}",
                )
        except Exception:
            pass
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _handle_exception


def main() -> int:
    # Modo subproceso para abrir la ventana interactiva de captura de Mobalytics desde el .exe
    if len(sys.argv) >= 4 and sys.argv[1] == "--mobalytics-capture":
        try:
            from .webview_capture import run_capture_window

            log_arg = sys.argv[4] if len(sys.argv) > 4 else None
            return run_capture_window(sys.argv[2], sys.argv[3], log_arg)
        except Exception as exc:
            try:
                from .webview_capture import write_capture_error

                write_capture_error(
                    sys.argv[3],
                    f"{type(exc).__name__}: {exc}",
                    sys.argv[4] if len(sys.argv) > 4 else None,
                )
            except Exception:
                pass
            return 3

    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from .app_security import SingleInstanceGuard
    from .theme import APP_STYLESHEET
    from .ui_main import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("PoE 2 Companion")
    # Mantener la app viva en la bandeja del sistema aunque se cierre/oculte la ventana principal con la cruz (✕)
    app.setQuitOnLastWindowClosed(False)
    _install_crash_logger()

    instance_guard = SingleInstanceGuard()
    if not instance_guard.try_acquire():
        return 0

    ico_candidate = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "app_icon.ico"
    if not ico_candidate.is_file():
        ico_candidate = Path(__file__).resolve().parent / "app_icon.ico"
    if ico_candidate.is_file():
        app.setWindowIcon(QIcon(str(ico_candidate)))
    app.setStyleSheet(APP_STYLESHEET)

    win = MainWindow()
    instance_guard.set_activate_callback(win.bring_to_front_from_second_instance)
    app.aboutToQuit.connect(instance_guard.release)
    win.show_initial_window()
    try:
        return app.exec()
    finally:
        instance_guard.release()


if __name__ == "__main__":
    sys.exit(main())
