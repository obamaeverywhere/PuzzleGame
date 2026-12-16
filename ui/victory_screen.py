"""Victory: confetti, the reconstructed photo and the final statistics."""

from __future__ import annotations

import math

import pygame

from config import Colors
from effects.animations import ease_out_back, ease_out_cubic
from game.game_state import GameState
from game.statistics import GameStats, format_time
from ui.base import Screen
from ui.theme import draw_panel, draw_text, glow_text
from vision.gesture_recognizer import Gesture, GestureEvent

MESSAGES = ["Brilliant!", "Masterpiece!", "Flawless hands!", "You nailed it!", "Picture perfect!"]


class VictoryScreen(Screen):
    def enter(self, stats: GameStats | None = None, best: bool = False, **kwargs) -> None:
        super().enter()
        self.stats = stats or GameStats()
        self.best = best
        sess = self.app.session
        self.photo = None
        if sess is not None:
            img = sess.photo
            surf = pygame.image.frombuffer(img.tobytes(), img.shape[1::-1], "RGB").convert()
            self.photo = pygame.transform.smoothscale(surf, (420, 420))
        self.message = MESSAGES[(self.stats.moves + int(self.stats.elapsed)) % len(MESSAGES)]
        self._confetti_timer = 0.0
        self.app.particles.confetti(self.app.size[0], 160)
        self._build()

    def _build(self) -> None:
        self.buttons.clear()
        x, y = 700, 560
        self.button(pygame.Rect(x, y, 480, 60), "PLAY AGAIN", self._again, size=24, hint="ENTER")
        self.button(pygame.Rect(x, y + 72, 234, 52), "New photo",
                    lambda: self.app.switch(GameState.CAPTURE), style="ghost", size=19)
        self.button(pygame.Rect(x + 246, y + 72, 234, 52), "Main menu",
                    lambda: self.app.switch(GameState.MENU), style="danger", size=19, hint="ESC")

    def _again(self) -> None:
        self.app.switch(GameState.PLAYING, new_board=True)

    def on_escape(self) -> None:
        self.app.switch(GameState.MENU)

    def on_key(self, key: int) -> None:
        if key in (pygame.K_RETURN, pygame.K_SPACE):
            self._again()

    def on_gesture(self, event: GestureEvent) -> bool:
        if event.gesture == Gesture.THUMBS_UP:
            self.app.particles.confetti(self.app.size[0], 120)
            self.app.celebrate()
            return True
        return False

    def update(self, dt: float) -> None:
        super().update(dt)
        self._confetti_timer += dt
        if self._confetti_timer > 1.4 and self.t < 6:
            self._confetti_timer = 0
            self.app.particles.confetti(self.app.size[0], 50)

    def draw(self, screen: pygame.Surface) -> None:
        # Photo with a pop-in and a glowing frame
        if self.photo is not None:
            k = ease_out_back(min(1.0, self.t / 0.7))
            size = max(1, int(420 * k))
            img = pygame.transform.smoothscale(self.photo, (size, size)) if size != 420 else self.photo
            rect = img.get_rect(center=(340, 420))
            glow = (*Colors.GREEN, 80 + 10 * round(4 * math.sin(self.t * 3)))  # quantised: cached
            draw_panel(screen, rect.inflate(28, 28), glow=glow)
            screen.blit(img, rect)

        a = ease_out_cubic(min(1.0, self.t / 0.6))
        title = glow_text("PUZZLE COMPLETE!", 52, Colors.WHITE, Colors.GREEN, spacing=4)
        screen.blit(title, title.get_rect(midleft=(680 - 26, 110 - 20 * (1 - a))))
        draw_text(screen, self.message, (684, 160), 26, Colors.CYAN, bold=True)

        card = pygame.Rect(700, 210, 480, 320)
        draw_panel(screen, card)
        s = self.stats
        rows = [("Completion time", format_time(s.elapsed)), ("Moves", str(s.moves)),
                ("Correct placements", str(s.correct_placements)),
                ("Accuracy", f"{int(round(s.accuracy * 100))}%"),
                ("Hints used", str(s.hints_used))]
        sess = self.app.session
        best = self.app.stats_store.best_time(sess.difficulty, sess.jigsaw) if sess else None
        rows.append(("Best time", format_time(best) if best is not None else "--:--"))
        for i, (k, v) in enumerate(rows):
            y = card.y + 24 + i * 48
            draw_text(screen, k, (card.x + 28, y + 6), 18, Colors.TEXT_DIM)
            draw_text(screen, v, (card.right - 28, y), 28, Colors.TEXT, bold=True, mono=True, anchor="topright")
        if self.best:
            pulse = 1 + 0.06 * math.sin(self.t * 6)
            badge = pygame.transform.smoothscale_by(
                glow_text("NEW RECORD", 22, Colors.WHITE, Colors.AMBER, spacing=3), pulse)
            screen.blit(badge, badge.get_rect(center=(card.right - 110, card.y - 4)))
        self.buttons.draw(screen)
