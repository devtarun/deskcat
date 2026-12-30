"""Questions for the AI chosen in the menu, and what becomes of its answers. No Tk in here."""

import threading

from . import ask
from .diary import Diary
from .helpers import Question, name
from .inbox import Message

LONGEST = 600  # characters of an answer that fit in the bubble


class Answers(Diary):
    """Needs what Diary does, and `_copy(text)`."""

    question = note = None  # what the AI is thinking about, and what the bubble says meanwhile

    def _ask_question(self, text):
        self._drop_question()
        self.mail = [m for m in self.mail if not m.asked]
        if helper := self.settings["helper"]:
            self.question = Question(text, helper, self.settings["server"])
            self.note = Message("Let me think...", f"asking {name(helper)}", mark="")
            threading.Thread(target=self.question.ask, daemon=True).start()

    def _drop_question(self):
        if self.question:
            self.question.cancel()
        self.question = self.note = None

    def _pondering(self):
        return self.note is not None and self.cat.thought is self.note

    def _sticky(self):
        """Whether only the cross should send the bubble away, as a stray click would lose the answer."""
        message = None if self.cat.thought else self._mail() if self.cat.speaking else None
        return self._pondering() or message is not None and message.copy is not None

    def _dismiss(self):
        if self._pondering():
            self._drop_question()
        super()._dismiss()

    def _press_button(self):
        if (message := self._mail()) and message.copy:
            self._copy(message.copy)
            self._dismiss()
        else:
            super()._press_button()

    def _hear(self):
        """The answer, if it is in. All it can bring about is what the user could have typed."""
        question = self.question
        if not question or not question.done:
            return
        self.question = self.note = None
        if question.trouble:
            self.mail.insert(0, Message(name(question.helper), question.trouble, False, asked=True))
            return
        if question.answer.startswith("DO "):
            request = ask.understand(question.answer.split("\n")[0][3:])
            if request.does in ("remind", "focus"):
                self._asked(request)
                message = Message("Done!", request.reply, asked=True)
            else:
                message = Message("I didn't get that", "Try something like: call mum at 5", False, "", asked=True)
        else:
            full = question.answer
            short = full if len(full) <= LONGEST else full[:LONGEST].rsplit(" ", 1)[0] + "…"
            title = question.text if len(question.text) <= 60 else question.text[:59] + "…"
            message = Message(title, short, mark="", button="Copy", asked=True, copy=full)
        self.mail.insert(0, message)
