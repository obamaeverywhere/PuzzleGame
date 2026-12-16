"""Gameplay screen: puzzle board, HUD, camera preview, hint, pause overlay."""

from __future__ import annotations

import math

import cv2
import numpy as np
import pygame

from config import BOARD_POS, BOARD_SIZE, Colors
from effects.animations import EffectLayer, FloatingText, RectPulse, Shake
from game.game_state import GameState
from game.interaction_manager import InteractionManager
from game.statistics import GameStats, format_time
from puzzle.puzzle_manager import DropOutcome, PuzzleBoard
from puzzle.puzzle_piece import PuzzlePiece
from ui.base import Screen, draw_camera_view
from ui.theme import Fonts, draw_panel, draw_text, glow_text
from vision.gesture_recognizer import Gesture, GestureEvent

SIDEBAR_X = 728
SIDEBAR_W = 512
HINT_AUTO_HIDE_S = 5.0   # limited hints show for this long


def _to_surface(img: np.ndarray) -> pygame.Surface:
    h, w = img.shape[:2]
    if img.shape[2] == 4:
        return pygame.image.frombuffer(img.tobytes(), (w, h), "RGBA").convert_alpha()
    return pygame.image.frombuffer(img.tobytes(), (w, h), "RGB").convert()


class PieceSprites:
    """Pre-rendered surfaces per piece: normal, lifted (scaled) and outline."""

    def __init__(self, board: PuzzleBoard):
        self.normal: dict[int, pygame.Surface] = {}
        self.lifted: dict[int, pygame.Surface] = {}
        self.shadow: dict[int, pygame.Surface] = {}
        for p in board.pieces:
            surf = _to_surface(p.image)
            if board.jigsaw:
                surf = self._outline_jigsaw(surf, p.image[:, :, 3])
            self.normal[p.id] = surf
            w, h = surf.get_size()
            self.lifted[p.id] = pygame.transform.smoothscale(surf, (int(w * 1.08), int(h * 1.08)))
            self.shadow[p.id] = self._make_shadow(p, board)

    @staticmethod
    def _outline_jigsaw(surf: pygame.Surface, alpha: np.ndarray) -> pygame.Surface:
        """Bevel-like edge: bright inner rim + dark outer rim around the mask."""
        kernel = np.ones((3, 3), np.uint8)
        inner = alpha - cv2.erode(alpha, kernel, iterations=2)
        rim = np.zeros((*alpha.shape, 4), np.uint8)
        rim[inner > 0] = (255, 255, 255, 90)
        out = surf.copy()
        rim_surf = pygame.image.frombuffer(rim.tobytes(), alpha.shape[::-1], "RGBA").convert_alpha()
        out.blit(rim_surf, (0, 0))
        return out

    @staticmethod
    def _make_shadow(piece: PuzzlePiece, board: PuzzleBoard) -> pygame.Surface:
        if board.jigsaw:
            a = piece.image[:, :, 3]
        else:
            a = np.full(piece.image.shape[:2], 255, np.uint8)
        a = cv2.GaussianBlur(cv2.copyMakeBorder(a, 12, 12, 12, 12, cv2.BORDER_CONSTANT), (0, 0), 7)
        rgba = np.zeros((*a.shape, 4), np.uint8)
        rgba[:, :, 3] = (a * 0.55).astype(np.uint8)
        return pygame.image.frombuffer(rgba.tobytes(), a.shape[::-1], "RGBA").convert_alpha()


class GameScreen(Screen):
    def __init__(self, app):
        super().__init__(app)
        self.board: PuzzleBoard | None = None
        self.im: InteractionManager | None = None
        self.sprites: PieceSprites | None = None
        self.fx = EffectLayer()
        self.paused = False
        self.hint_on = False
        self.hint_timer = 0.0
        self.shake = Shake(amplitude=0)
        self.complete_timer: float | None = None
        self.board_origin = BOARD_POS
        self._ghost: pygame.Surface | None = None
        self._thumb: pygame.Surface | None = None
        self._grid_surf: pygame.Surface | None = None

    # ------------------------------------------------------------------ #
    # Lifecycle
    # ------------------------------------------------------------------ #
    def enter(self, new_board: bool = False, **kwargs) -> None:
        super().enter()
        if new_board or self.board is None:
            self._new_board()
        self._build_buttons()

    def _new_board(self) -> None:
        app = self.app
        sess = app.session
        assert sess is not None, "game started without a photo"
        d = app.settings.difficulty_preset
        sess.difficulty, sess.jigsaw = d.key, app.settings.jigsaw
        self.board = PuzzleBoard(
            sess.photo, d.grid, BOARD_SIZE, jigsaw=sess.jigsaw,
            lock_correct=app.settings.lock_enabled(), snap_tolerance=d.snap_tolerance,
            strict=app.settings.placement_mode == "strict", rng=app.random_seed(),
        )
        off = (BOARD_SIZE - self.board.size) // 2
        self.board_origin = (BOARD_POS[0] + off, BOARD_POS[1] + off)
        self.im = InteractionManager(self.board, self.board_origin, GameStats())
        self.sprites = PieceSprites(self.board)
        self._make_hint_surfaces()
        self.fx.clear()
        self.paused = False
        self.hint_on = False
        self.complete_timer = None
        self.hints_left = d.hint_limit

    def _make_hint_surfaces(self) -> None:
        img = _to_surface(self.board.image)
        self._ghost = img.copy()
        self._ghost.set_alpha(110)
        self._thumb = pygame.transform.smoothscale(img, (150, 150))
        g = pygame.Surface((self.board.size, self.board.size), pygame.SRCALPHA)
        t = self.board.tile
        for i in range(1, self.board.grid):
            pygame.draw.line(g, (140, 160, 255, 40), (i * t, 0), (i * t, self.board.size))
            pygame.draw.line(g, (140, 160, 255, 40), (0, i * t), (self.board.size, i * t))
        self._grid_surf = g

    def restart(self) -> None:
        self.board.reshuffle(self.app.random_seed())
        for p in self.board.pieces:  # fly out from the centre for a fresh feel
            c = self.board.size / 2 - self.board.tile / 2
            p.pos = [c, c]
        self.im.cancel()
        self.im.stats = GameStats()
        self.hints_left = self.app.settings.difficulty_preset.hint_limit
        self.hint_on = False
        self.complete_timer = None
        self.set_paused(False)
        self.app.toast("Shuffled!", self._board_center(), Colors.CYAN)
        self.app.sound.play("move")

    def _build_buttons(self) -> None:
        self.buttons.clear()
        y = 700
        w = (SIDEBAR_W - 3 * 10) // 4
        x = SIDEBAR_X
        if self.paused:
            cx = BOARD_POS[0] + BOARD_SIZE // 2 - 140
            self.button(pygame.Rect(cx, 380, 280, 58), "Resume", lambda: self.set_paused(False),
                        size=22, hint="SPACE")
            self.button(pygame.Rect(cx, 448, 280, 52), "Restart puzzle", self.restart,
                        style="ghost", size=19, hint="R")
            self.button(pygame.Rect(cx, 510, 280, 52), "New photo",
                        lambda: self.app.switch(GameState.CAPTURE), style="ghost", size=19)
            self.button(pygame.Rect(cx, 572, 280, 52), "Main menu",
                        lambda: self.app.switch(GameState.MENU), style="danger", size=19, hint="ESC")
            return
        self.button(pygame.Rect(x, y, w, 52), "Pause", lambda: self.set_paused(True),
                    style="ghost", size=18, hint="SPC")
        self.button(pygame.Rect(x + (w + 10), y, w, 52), "Restart", self.restart,
                    style="ghost", size=18, hint="R")
        hint_btn = self.button(pygame.Rect(x + 2 * (w + 10), y, w, 52), self._hint_label(),
                               self.toggle_hint, style="ghost", size=18, hint="H",
                               selected=self.hint_on)
        hint_btn.enabled = self._hint_available() or self.hint_on
        self.button(pygame.Rect(x + 3 * (w + 10), y, w, 52), "Menu",
                    lambda: self.app.switch(GameState.MENU), style="danger", size=18)

    def _hint_label(self) -> str:
        if self.hints_left is None:
            return "Hint"
        return f"Hint ({self.hints_left})"

    def _hint_available(self) -> bool:
        return self.hints_left is None or self.hints_left > 0

    # ------------------------------------------------------------------ #
    # Actions
    # ------------------------------------------------------------------ #
    def set_paused(self, paused: bool) -> None:
        if self.paused == paused or self.complete_timer is not None:
            return
        self.paused = paused
        if paused:
            self.im.cancel()
            self.im.stats.pause()
        else:
            self.im.stats.resume()
        self.app.sound.play("click")
        self._build_buttons()

    def toggle_hint(self) -> None:
        if self.paused:
            return
        if self.hint_on:
            self.hint_on = False
        elif self._hint_available():
            self.hint_on = True
            self.hint_timer = 0.0
            self.im.stats.hints_used += 1
            if self.hints_left is not None:
                self.hints_left -= 1
        else:
            self.app.toast("No hints on this difficulty", self._board_center(), Colors.AMBER, 24)
            self.app.sound.play("wrong", 0.5)
            return
        self.app.sound.play("click")
        self._build_buttons()

    def on_escape(self) -> None:
        if self.paused:
            self.app.switch(GameState.MENU)
        else:
            self.set_paused(True)

    def on_key(self, key: int) -> None:
        if key == pygame.K_SPACE:
            self.set_paused(not self.paused)
        elif key == pygame.K_r:
            self.restart()
        elif key == pygame.K_h:
            self.toggle_hint()

    def on_gesture(self, event: GestureEvent) -> bool:
        g = event.gesture
        if g == Gesture.FIST:
            if self.paused:
                self.restart()
            else:
                self.set_paused(True)
            return True
        if g == Gesture.OPEN_PALM and self.paused:
            self.set_paused(False)
            return True
        if g == Gesture.TWO_FINGERS:
            self.toggle_hint()
            return True
        return False  # thumbs up falls through to the global celebration

    # ------------------------------------------------------------------ #
    # Update
    # ------------------------------------------------------------------ #
    def update(self, dt: float) -> None:
        super().update(dt)
        self.fx.update(dt)
        self.shake.update(dt)
        im = self.im
        app = self.app
        im.enabled = not self.paused and self.complete_timer is None
        events = im.update(app.pointer, app.now, dt)
        app.hand_input.drag_active = im.dragging
        for ev in events:
            self._feedback(ev)

        if self.hint_on and self.hints_left is not None:
            self.hint_timer += dt
            if self.hint_timer >= HINT_AUTO_HIDE_S:
                self.hint_on = False
                self._build_buttons()

        if self.complete_timer is None and self.board.is_complete() and not im.dragging:
            self._on_complete()
        elif self.complete_timer is not None:
            self.complete_timer += dt
            if self.complete_timer > 1.6 and im.settled():
                self.app.switch(GameState.VICTORY, stats=im.stats, best=self._new_best)

    def _on_complete(self) -> None:
        self.complete_timer = 0.0
        self.hint_on = False
        stats = self.im.stats
        stats.finish()
        sess = self.app.session
        self._new_best = self.app.stats_store.record(sess.difficulty, sess.jigsaw, stats.elapsed)
        self.app.sound.play("complete")
        cx, cy = self._board_center()
        for i in range(5):
            self.app.particles.burst(cx + (i - 2) * 110, cy, n=40, speed=420)
        self.app.flash((160, 255, 220), 0.6)

    def _feedback(self, ev) -> None:
        app = self.app
        piece = ev.piece
        if ev.kind == "grab":
            app.sound.play("pick")
            return
        if ev.kind == "denied":
            app.sound.play("wrong", 0.4)
            self.fx.add(RectPulse(0.4, rect=self._slot_rect(piece.slot), color=Colors.GREEN, fill=False))
            self.fx.add(FloatingText(0.8, text="Locked", pos=self._slot_center(piece.slot),
                                     color=Colors.GREEN, font=Fonts.get(18, bold=True), rise=24))
            return
        res = ev.result
        if res.outcome == DropOutcome.CORRECT:
            app.sound.play("correct")
            self._celebrate_slot(piece.slot)
        elif res.outcome == DropOutcome.SWAPPED:
            app.sound.play("move")
            self.fx.add(RectPulse(0.45, rect=self._slot_rect(piece.slot), color=Colors.RED, fill=False))
        elif res.outcome == DropOutcome.REJECTED:
            app.sound.play("wrong")
            self.shake = Shake(0.35, 7)
            self.fx.add(FloatingText(0.8, text="Not there", pos=self._screen_of_piece(piece),
                                     color=Colors.RED, font=Fonts.get(20, bold=True), rise=26))
        else:
            app.sound.play("move", 0.5)
        if res.displaced_correct and res.displaced is not None:
            self._celebrate_slot(res.displaced.slot, delay_sound=True)

    def _celebrate_slot(self, slot, delay_sound: bool = False) -> None:
        r = self._slot_rect(slot)
        self.fx.add(RectPulse(0.6, rect=r, color=Colors.GREEN))
        self.fx.add(FloatingText(0.9, text="Perfect!", pos=r.center, color=Colors.GREEN,
                                 font=Fonts.get(20, bold=True), rise=30))
        self.app.particles.burst(*r.center, n=18, speed=200,
                                 colors=[Colors.GREEN, Colors.CYAN, Colors.WHITE], gravity=300, life=0.8)
        if delay_sound:
            self.app.sound.play("correct", 0.7)

    # ------------------------------------------------------------------ #
    # Geometry helpers
    # ------------------------------------------------------------------ #
    def _board_center(self) -> tuple[float, float]:
        return (self.board_origin[0] + self.board.size / 2, self.board_origin[1] + self.board.size / 2)

    def _slot_rect(self, slot) -> pygame.Rect:
        x, y = self.board.slot_origin(slot)
        t = self.board.tile
        return pygame.Rect(self.board_origin[0] + x, self.board_origin[1] + y, t, t)

    def _slot_center(self, slot) -> tuple[float, float]:
        return self._slot_rect(slot).center

    def _screen_of_piece(self, piece: PuzzlePiece) -> tuple[float, float]:
        t = self.board.tile
        return (self.board_origin[0] + piece.pos[0] + t / 2, self.board_origin[1] + piece.pos[1] + t / 2)

    # ------------------------------------------------------------------ #
    # Drawing
    # ------------------------------------------------------------------ #
    def draw(self, screen: pygame.Surface) -> None:
        self._draw_header(screen)
        self._draw_board(screen)
        self._draw_sidebar(screen)
        self.fx.draw(screen)
        if self.paused:
            self._draw_pause(screen)
        self.buttons.draw(screen)

    def _draw_header(self, screen: pygame.Surface) -> None:
        screen.blit(glow_text("GESTURE PUZZLE", 30, Colors.WHITE, Colors.CYAN, spacing=4), (BOARD_POS[0] - 16, 14))
        sess = self.app.session
        d = self.app.settings.difficulty_preset
        tag = f"{d.label.upper()} · {d.grid}×{d.grid} · {'JIGSAW' if sess.jigsaw else 'CLASSIC'}"
        draw_text(screen, tag, (BOARD_POS[0] + 2, 64), 15, Colors.PURPLE, bold=True, spacing=2)
        # Progress bar above the board
        done, total = self.board.correct_count(), len(self.board.pieces)
        bar = pygame.Rect(BOARD_POS[0], 88, BOARD_SIZE, 10)
        pygame.draw.rect(screen, (255, 255, 255, 20), bar, border_radius=5)
        pygame.draw.rect(screen, (40, 50, 90), bar, border_radius=5)
        fill = bar.copy()
        fill.w = int(bar.w * done / total)
        if fill.w > 0:
            pygame.draw.rect(screen, Colors.CYAN if done < total else Colors.GREEN, fill, border_radius=5)
        draw_text(screen, f"PUZZLE COMPLETION: {done} / {total}", (BOARD_POS[0] + BOARD_SIZE, 64), 15,
                  Colors.TEXT, bold=True, anchor="topright")

    def _draw_board(self, screen: pygame.Surface) -> None:
        board, im, sprites = self.board, self.im, self.sprites
        ox = self.board_origin[0] + self.shake.offset
        oy = self.board_origin[1]
        frame = pygame.Rect(ox, oy, board.size, board.size)
        draw_panel(screen, frame.inflate(20, 20), glow=(*Colors.CYAN, 50 if self.complete_timer is None else 120))
        screen.blit(self._grid_surf, frame)

        def moving(p: PuzzlePiece) -> bool:
            return tuple(p.pos) != board.slot_origin(p.slot)

        order = sorted(board.pieces, key=lambda p: (p is im.held, moving(p), not p.is_placed))
        gap = 0 if (board.jigsaw or self.complete_timer is not None) else 1
        for p in order:
            if p is im.held:
                continue
            surf = sprites.normal[p.id]
            x, y = ox + p.pos[0] - p.pad, oy + p.pos[1] - p.pad
            if moving(p):
                screen.blit(sprites.shadow[p.id], (x - 12 + 4, y - 12 + 8))
            if gap:
                screen.blit(surf, (x + gap, y + gap), area=pygame.Rect(gap, gap, surf.get_width() - 2 * gap,
                                                                       surf.get_height() - 2 * gap))
            else:
                screen.blit(surf, (x, y))

        # Hover highlight
        if im.hover is not None and not self.paused and im.enabled:
            r = self._slot_rect(im.hover.slot).move(self.shake.offset, 0)
            col = Colors.GREEN if im.hover.locked else Colors.CYAN
            pygame.draw.rect(screen, col, r, 2, border_radius=4)

        if self.hint_on:
            screen.blit(self._ghost, frame)

        # Held piece on top: lifted, with a shadow and a glow outline
        p = im.held
        if p is not None:
            surf = sprites.lifted[p.id]
            nw, nh = sprites.normal[p.id].get_size()
            dx, dy = (surf.get_width() - nw) / 2, (surf.get_height() - nh) / 2
            x, y = ox + p.pos[0] - p.pad - dx, oy + p.pos[1] - p.pad - dy
            screen.blit(sprites.shadow[p.id], (x - 12 + 10, y - 12 + 16))
            screen.blit(surf, (x, y))
            if not board.jigsaw:
                pulse = 0.5 + 0.5 * math.sin(self.t * 8)
                col = (int(255 * pulse), 80 + int(150 * (1 - pulse)), 255)
                pygame.draw.rect(screen, col, pygame.Rect(x, y, surf.get_width(), surf.get_height()), 3,
                                 border_radius=3)
            # Show where it would land
            t = board.tile
            cx, cy = p.pos[0] + t / 2, p.pos[1] + t / 2
            target = board.slot_at(cx, cy)
            if target is not None:
                pygame.draw.rect(screen, Colors.PINK, self._slot_rect(target).move(self.shake.offset, 0), 2,
                                 border_radius=4)

    def _draw_sidebar(self, screen: pygame.Surface) -> None:
        app = self.app
        stats = self.im.stats
        x, w = SIDEBAR_X, SIDEBAR_W
        # Stats card
        card = pygame.Rect(x, BOARD_POS[1] - 10, w, 196)
        draw_panel(screen, card)
        done, total = self.board.correct_count(), len(self.board.pieces)
        pct = int(round(100 * done / total))
        draw_text(screen, f"{pct}%", (x + 24, card.y + 16), 54, Colors.CYAN, bold=True)
        draw_text(screen, "complete", (x + 26, card.y + 82), 15, Colors.TEXT_DIM)
        cells = [("TIME", format_time(stats.elapsed)), ("MOVES", str(stats.moves)),
                 ("ACCURACY", f"{int(stats.accuracy * 100)}%"),
                 ("CORRECT", f"{done}/{total}")]
        for i, (k, v) in enumerate(cells):
            cx = x + 190 + (i % 2) * 160
            cy = card.y + 18 + (i // 2) * 60
            draw_text(screen, k, (cx, cy), 13, Colors.TEXT_DIM, bold=True, spacing=2)
            draw_text(screen, v, (cx, cy + 18), 28, Colors.TEXT, bold=True, mono=True)
        best = app.stats_store.best_time(app.session.difficulty, app.session.jigsaw)
        lock = "locked when correct" if self.board.lock_correct else "unlocked"
        mode = "wrong drops bounce" if self.board.strict else "wrong drops swap"
        foot = f"Best {format_time(best) if best else '--:--'} · tiles {lock} · {mode}"
        draw_text(screen, foot, (x + 24, card.bottom - 30), 13, Colors.TEXT_DIM)

        # Camera card
        cam = pygame.Rect(x, card.bottom + 14, w, 330)
        draw_panel(screen, cam)
        view = pygame.Rect(cam.x + 16, cam.y + 16, w - 32, int((w - 32) * 9 / 16))
        pygame.draw.rect(screen, (0, 0, 0), view, border_radius=8)
        if not draw_camera_view(app, screen, view, active_region=True):
            msg = "Mouse mode" if not app.use_camera else app.camera.status.label
            draw_text(screen, msg, view.center, 18, Colors.TEXT_DIM, anchor="center")
        if self.hint_on and self._thumb is not None:
            tr = self._thumb.get_rect(topright=(view.right - 8, view.y + 8))
            screen.blit(self._thumb, tr)
            pygame.draw.rect(screen, Colors.AMBER, tr, 2)
        y = view.bottom + 12
        h = app.hand
        src = app.pointer.source
        if src == "hand":
            state = "PINCHING — drag the tile" if h.pinching else "Pinch to grab a tile"
            col = Colors.PINK if h.pinching else Colors.CYAN
        elif src == "mouse":
            state, col = "Mouse control (fallback)", Colors.AMBER
        else:
            state, col = "Show your hand to the camera", Colors.TEXT_DIM
        draw_text(screen, state, (view.x, y), 18, col, bold=True)
        draw_text(screen, f"Gesture: {h.gesture.label}", (view.right, y + 2), 15, Colors.TEXT_DIM,
                  anchor="topright")
        draw_text(screen, "Fist: pause · Two fingers: hint · Thumbs up: cheer", (view.x, y + 28), 13,
                  Colors.TEXT_DIM)

    def _draw_pause(self, screen: pygame.Surface) -> None:
        veil = pygame.Surface((BOARD_SIZE + 40, BOARD_SIZE + 40), pygame.SRCALPHA)
        veil.fill((6, 8, 20, 200))
        screen.blit(veil, (BOARD_POS[0] - 20, BOARD_POS[1] - 20))
        cx = BOARD_POS[0] + BOARD_SIZE // 2
        title = glow_text("PAUSED", 56, Colors.WHITE, Colors.PURPLE, spacing=8)
        screen.blit(title, title.get_rect(center=(cx, 270)))
        draw_text(screen, "Open palm: resume  ·  Hold fist again: restart", (cx, 330), 16,
                  Colors.TEXT_DIM, anchor="center")
