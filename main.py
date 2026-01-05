import os
import threading
import time
import queue

import speech_recognition as sr
import keyboard
import openai
from PyQt5 import QtCore, QtWidgets


class TranscriptionWorker(QtCore.QObject):
    transcript_signal = QtCore.pyqtSignal(str)
    note_signal = QtCore.pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.recognizer = sr.Recognizer()
        self.mic = None
        self.stop_listening = None
        self.listening = False

    def start(self):
        if self.listening:
            return
        try:
            self.mic = sr.Microphone()
        except Exception as e:
            self.transcript_signal.emit(f"Microphone error: {e}")
            return

        with self.mic as source:
            self.recognizer.adjust_for_ambient_noise(source, duration=1)

        self.stop_listening = self.recognizer.listen_in_background(self.mic, self._callback)
        self.listening = True
        self.transcript_signal.emit("Listening started...")

    def stop(self):
        if self.stop_listening:
            # stop background listener
            self.stop_listening(wait_for_stop=False)
            self.stop_listening = None
        if self.listening:
            self.listening = False
            self.transcript_signal.emit("Listening stopped.")

    def _callback(self, recognizer, audio):
        try:
            text = recognizer.recognize_google(audio)
        except sr.UnknownValueError:
            return
        except Exception as e:
            self.transcript_signal.emit(f"Recognition error: {e}")
            return

        # emit the raw transcript chunk
        self.transcript_signal.emit(text)

        # summarize the chunk (sync call, but short)
        summary = summarize_text(text)
        if summary:
            self.note_signal.emit(summary)


def summarize_text(text: str) -> str:
    key = os.environ.get('OPENAI_API_KEY')
    if key:
        try:
            openai.api_key = key
            prompt = (
                "You are a helpful assistant. Summarize the following spoken text into one concise bullet or short sentence:\n\n" + text
            )
            resp = openai.ChatCompletion.create(
                model="gpt-4",
                messages=[{"role":"user","content":prompt}],
                max_tokens=60,
                temperature=0.3,
            )
            out = resp['choices'][0]['message']['content'].strip()
            return out
        except Exception:
            # don't fail hard if OpenAI errors
            pass

    # fallback lightweight summarization
    if len(text) > 200:
        return text[:197].rsplit(' ', 1)[0] + '...'
    return text


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('Live Voice Notes')
        self.resize(900, 600)

        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        layout = QtWidgets.QHBoxLayout(central)

        # Left: Live transcript
        left = QtWidgets.QVBoxLayout()
        left_label = QtWidgets.QLabel('Live Transcript')
        self.transcript_view = QtWidgets.QTextEdit()
        self.transcript_view.setReadOnly(True)
        left.addWidget(left_label)
        left.addWidget(self.transcript_view)

        # Right: Notes / Summary
        right = QtWidgets.QVBoxLayout()
        right_label = QtWidgets.QLabel('Notes / Summaries')
        self.notes_view = QtWidgets.QTextEdit()
        self.notes_view.setReadOnly(True)
        right.addWidget(right_label)
        right.addWidget(self.notes_view)

        layout.addLayout(left, 2)
        layout.addLayout(right, 2)

        # Bottom controls
        controls = QtWidgets.QHBoxLayout()
        self.toggle_btn = QtWidgets.QPushButton('Start (Ctrl+Q)')
        self.toggle_btn.clicked.connect(self.toggle_listening)
        clear_btn = QtWidgets.QPushButton('Clear')
        clear_btn.clicked.connect(self.clear_views)
        controls.addWidget(self.toggle_btn)
        controls.addWidget(clear_btn)

        main_v = QtWidgets.QVBoxLayout()
        main_v.addLayout(layout)
        main_v.addLayout(controls)
        central.setLayout(main_v)

        # worker
        self.worker = TranscriptionWorker()
        self.worker.transcript_signal.connect(self.append_transcript)
        self.worker.note_signal.connect(self.append_note)

        self.listening = False
        # setup global hotkey
        try:
            keyboard.add_hotkey('ctrl+q', lambda: QtCore.QMetaObject.invokeMethod(self, 'toggle_listening'))
        except Exception:
            # keyboard may require admin or not be available; ignore for now
            pass

    @QtCore.pyqtSlot()
    def toggle_listening(self):
        if not self.listening:
            self.worker.start()
            self.listening = True
            self.toggle_btn.setText('Stop (Ctrl+Q)')
        else:
            self.worker.stop()
            self.listening = False
            self.toggle_btn.setText('Start (Ctrl+Q)')

    @QtCore.pyqtSlot(str)
    def append_transcript(self, text: str):
        self.transcript_view.append(text)

    @QtCore.pyqtSlot(str)
    def append_note(self, note: str):
        t = f"- {note}"
        self.notes_view.append(t)

    def clear_views(self):
        self.transcript_view.clear()
        self.notes_view.clear()


def main():
    import sys

    app = QtWidgets.QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())


if __name__ == '__main__':
    main()
