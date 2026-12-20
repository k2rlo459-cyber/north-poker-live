# NORTH POKER AI - one-file Android build
# Run with Pydroid 3. Kivy must be installed.
# Карты выбираются касанием по слотам, вводить обозначения вручную не нужно.

import random
import itertools
import json
import os
from collections import Counter
from datetime import datetime

APP_DIR = os.path.dirname(os.path.abspath(__file__))
HISTORY_FILE = os.path.join(APP_DIR, "north_poker_history.json")
SETTINGS_FILE = os.path.join(APP_DIR, "north_poker_settings.json")

RANKS = "23456789TJQKA"
SUITS = "cdhs"
RANK_VALUE = {r: i + 2 for i, r in enumerate(RANKS)}

# Beginner-friendly starting ranges. These are practical presets, NOT solver/GTO ranges.
RANGES = {
    "UTG": "77+ AJs+ KQs AQo+",
    "MP":  "66+ ATs+ KJs+ QJs JTs AJo+ KQo",
    "CO":  "55+ A8s+ KTs+ QTs+ JTs T9s 98s ATo+ KJo+ QJo",
    "BTN": "22+ A2s+ K2s+ Q5s+ J7s+ T7s+ 97s+ 86s+ 75s+ 65s 54s A2o+ K8o+ Q9o+ J9o+ T9o",
    "SB":  "22+ A2s+ K5s+ Q8s+ J8s+ T8s+ 98s 87s 76s A2o+ K9o+ QTo+ JTo",
    "BB":  "22+ A2s+ K2s+ Q4s+ J6s+ T6s+ 96s+ 85s+ 74s+ 64s+ 54s A2o+ K7o+ Q8o+ J8o+ T8o+"
}

def parse_cards(text, allowed_counts=None):
    text = text.strip().replace(",", " ")
    if not text:
        cards = []
    else:
        parts = text.split()
        cards = []
        for p in parts:
            p = p.strip()
            if len(p) != 2:
                raise ValueError("Карта должна быть вида As, Kh, 7d.")
            rank, suit = p[0].upper(), p[1].lower()
            if rank not in RANKS or suit not in SUITS:
                raise ValueError("Неверная карта: " + p)
            cards.append(rank + suit)
    if allowed_counts is not None and len(cards) not in allowed_counts:
        raise ValueError("Нужно карт: " + ", ".join(map(str, allowed_counts)))
    if len(set(cards)) != len(cards):
        raise ValueError("Одна и та же карта указана дважды.")
    return cards

def expand_range(spec):
    """Expand a compact range string into all two-card combinations."""
    result = []
    for token in spec.split():
        token = token.upper()
        if len(token) < 2:
            continue
        a, b = token[0], token[1]
        if a not in RANKS or b not in RANKS:
            continue
        va, vb = RANK_VALUE[a], RANK_VALUE[b]
        if a == b:
            if len(token) == 3 and token[2] == "+":
                for v in range(va, 15):
                    r = RANKS[v - 2]
                    result.extend([(r+s1, r+s2) for i, s1 in enumerate(SUITS) for s2 in SUITS[i+1:]])
            else:
                result.extend([(a+s1, a+s2) for i, s1 in enumerate(SUITS) for s2 in SUITS[i+1:]])
            continue

        high, low = (a, b) if va > vb else (b, a)
        suited = token.endswith("S")
        offsuit = token.endswith("O")
        plus = token.endswith("+")
        if plus:
            # ATo+ means ATo, AJo, AQo, AKo; K9s+ means K9s through KQs.
            low_value = RANK_VALUE[low]
            for lv in range(low_value, RANK_VALUE[high]):
                lrank = RANKS[lv - 2]
                for s1 in SUITS:
                    for s2 in SUITS:
                        if s1 == s2:
                            if not offsuit:
                                result.append((high+s1, lrank+s2))
                        elif not suited:
                            result.append((high+s1, lrank+s2))
        else:
            for s1 in SUITS:
                for s2 in SUITS:
                    if suited and s1 == s2:
                        result.append((high+s1, low+s2))
                    elif offsuit and s1 != s2:
                        result.append((high+s1, low+s2))
    # Remove duplicates and impossible pairs
    clean = []
    seen = set()
    for hand in result:
        if hand[0] == hand[1]:
            continue
        key = tuple(sorted(hand))
        if key not in seen:
            seen.add(key)
            clean.append(hand)
    return clean

def five_card_rank(cards):
    vals = sorted((RANK_VALUE[c[0]] for c in cards), reverse=True)
    counts = Counter(vals)
    groups = sorted(counts.items(), key=lambda x: (x[1], x[0]), reverse=True)
    flush = len({c[1] for c in cards}) == 1
    unique = sorted(set(vals), reverse=True)
    straight_high = 0
    if len(unique) == 5:
        if unique[0] - unique[-1] == 4:
            straight_high = unique[0]
        elif unique == [14, 5, 4, 3, 2]:
            straight_high = 5
    if flush and straight_high:
        return (8, straight_high)
    if groups[0][1] == 4:
        return (7, groups[0][0], groups[1][0])
    if groups[0][1] == 3 and groups[1][1] == 2:
        return (6, groups[0][0], groups[1][0])
    if flush:
        return (5, *vals)
    if straight_high:
        return (4, straight_high)
    if groups[0][1] == 3:
        kickers = sorted([v for v in vals if v != groups[0][0]], reverse=True)
        return (3, groups[0][0], *kickers)
    if groups[0][1] == 2 and groups[1][1] == 2:
        pairs = sorted([groups[0][0], groups[1][0]], reverse=True)
        kicker = max(v for v in vals if v not in pairs)
        return (2, *pairs, kicker)
    if groups[0][1] == 2:
        kickers = sorted([v for v in vals if v != groups[0][0]], reverse=True)
        return (1, groups[0][0], *kickers)
    return (0, *vals)

def best_rank(cards):
    return max(five_card_rank(combo) for combo in itertools.combinations(cards, 5))

def equity(hero, board, villain_range, simulations=1200):
    known = set(hero + board)
    deck = [r+s for r in RANKS for s in SUITS if r+s not in known]
    combos = [h for h in villain_range if h[0] not in known and h[1] not in known]
    if not combos:
        raise ValueError("В выбранном диапазоне не осталось доступных комбинаций.")
    wins = ties = 0
    need_board = 5 - len(board)
    for _ in range(simulations):
        villain = random.choice(combos)
        dead = known | set(villain)
        available = [c for c in deck if c not in dead]
        runout = random.sample(available, need_board)
        final_board = board + runout
        hr = best_rank(hero + final_board)
        vr = best_rank(list(villain) + final_board)
        if hr > vr:
            wins += 1
        elif hr == vr:
            ties += 1
    return (wins + ties * 0.5) / simulations, len(combos)

def hand_notation(cards):
    a, b = sorted([cards[0][0], cards[1][0]], key=lambda r: RANK_VALUE[r], reverse=True)
    if a == b:
        return a + b
    return a + b + ("s" if cards[0][1] == cards[1][1] else "o")

def preflop_hint(cards, position, stack):
    note = hand_notation(cards)
    pair = note[0] == note[1]
    premium = (pair and RANK_VALUE[note[0]] >= 10) or note in ("AKs", "AKo", "AQs", "AQo", "KQs")
    playable = premium or (pair and RANK_VALUE[note[0]] >= 7) or note in (
        "AJs", "ATs", "KJs", "KTs", "QJs", "JTs", "T9s", "98s",
        "AJo", "KQo", "QJo", "A9s", "A8s", "A7s", "A6s", "A5s"
    )
    if stack <= 10:
        advice = "Короткий стек: проверь Push/Fold. Решение зависит от позиции и числа игроков."
    elif premium:
        advice = "Сильная стартовая рука. Обычно открываем рейзом; против рейза рассматриваем 3-bet."
    elif playable and position in ("CO", "BTN", "SB", "BB"):
        advice = "Играбельная рука для поздней позиции. Учитывай действия до тебя."
    elif playable:
        advice = "Пограничная/играбельная рука. В ранней позиции играй осторожно."
    else:
        advice = "По упрощённой модели чаще подходит для фолда, особенно из ранней позиции."
    return note, advice

def load_settings():
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}

def save_settings(values):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(values, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

def load_history():
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []

def save_history(item):
    data = load_history()
    data.append(item)
    data = data[-300:]
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

try:
    from kivy.app import App
    from kivy.metrics import dp
    from kivy.uix.boxlayout import BoxLayout
    from kivy.uix.gridlayout import GridLayout
    from kivy.uix.label import Label
    from kivy.uix.textinput import TextInput
    from kivy.uix.button import Button
    from kivy.uix.spinner import Spinner
    from kivy.uix.scrollview import ScrollView
    from kivy.uix.popup import Popup
    from kivy.core.window import Window
except Exception as e:
    raise SystemExit("Не найден Kivy. Установи Kivy в Pydroid 3 и запусти файл снова.\n" + str(e))

class NorthPokerApp(App):
    def build(self):
        Window.clearcolor = (0.035, 0.055, 0.09, 1)
        root = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(7))
        title = Label(text="[b]NORTH POKER AI[/b]  ♠", markup=True, font_size="23sp",
                      size_hint_y=None, height=dp(42), color=(0.35, 0.72, 1, 1))
        root.add_widget(title)
        scroll = ScrollView()
        body = BoxLayout(orientation="vertical", spacing=dp(8), size_hint_y=None)
        body.bind(minimum_height=body.setter("height"))
        scroll.add_widget(body)
        root.add_widget(scroll)

        self.hero_cards = []
        self.board_cards = []
        self.hero_buttons = self.card_slots(body, "ТВОИ КАРТЫ", self.hero_cards, 2)
        self.board_buttons = self.card_slots(body, "БОРД", self.board_cards, 5)
        self.position = self.spinner(body, "Твоя позиция", ["UTG", "MP", "CO", "BTN", "SB", "BB"], "BTN")
        self.villain_position = self.spinner(body, "Диапазон соперника", ["UTG", "MP", "CO", "BTN", "SB", "BB"], "BB")
        self.pot = self.field(body, "Банк до твоего решения (BB)", "10")
        self.call = self.field(body, "Сколько нужно доставить (BB)", "3")
        self.stack = self.field(body, "Твой стек (BB)", "60")
        self.blinds = self.field(body, "Блайнды SB / BB (BB)", "0.5 / 1")
        self.ante = self.field(body, "Анте за игрока (BB)", "0")
        self.sims = self.spinner(body, "Точность расчёта", ["500", "1200", "2500", "5000"], "1200")
        self.restore_settings()

        btn = Button(text="РАССЧИТАТЬ РАЗДАЧУ", size_hint_y=None, height=dp(52),
                     background_normal="", background_color=(0.08, 0.36, 0.68, 1),
                     color=(1, 1, 1, 1), font_size="17sp")
        btn.bind(on_release=self.analyze)
        body.add_widget(btn)

        extra = GridLayout(cols=2, spacing=dp(6), size_hint_y=None, height=dp(46))
        range_btn = Button(text="МОЙ ДИАПАЗОН", background_normal="",
                           background_color=(0.12, 0.22, 0.34, 1))
        range_btn.bind(on_release=self.show_range)
        push_btn = Button(text="PUSH / FOLD", background_normal="",
                          background_color=(0.12, 0.22, 0.34, 1))
        push_btn.bind(on_release=self.show_push_fold)
        extra.add_widget(range_btn)
        extra.add_widget(push_btn)
        body.add_widget(extra)

        self.result = Label(text="Введи карты и нажми «Рассчитать раздачу».",
                            markup=True, size_hint_y=None, height=dp(170),
                            halign="left", valign="top", color=(0.9, 0.94, 1, 1))
        self.result.bind(texture_size=lambda inst, val: setattr(inst, "height", max(dp(170), val[1]+dp(20))))
        body.add_widget(self.result)

        history_btn = Button(text="ПОСЛЕДНИЕ РАЗДАЧИ", size_hint_y=None, height=dp(44),
                             background_normal="", background_color=(0.12, 0.18, 0.27, 1))
        history_btn.bind(on_release=self.show_history)
        body.add_widget(history_btn)
        note = Label(text="Подсказки учебные. Диапазоны упрощённые, не GTO.",
                     size_hint_y=None, height=dp(35), font_size="12sp",
                     color=(0.65, 0.72, 0.82, 1))
        body.add_widget(note)
        return root

    def card_slots(self, parent, caption, cards, count):
        box = BoxLayout(orientation="vertical", size_hint_y=None,
                        height=dp(76 if count == 2 else 108), spacing=dp(3))
        box.add_widget(Label(text=caption, size_hint_y=None, height=dp(23),
                             halign="left", color=(0.75, 0.83, 0.94, 1)))
        row = GridLayout(cols=count, spacing=dp(5), size_hint_y=None,
                         height=dp(48 if count == 2 else 46))
        buttons = []
        for i in range(count):
            b = Button(text="+" if i >= len(cards) else cards[i],
                       background_normal="", background_color=(0.09, 0.18, 0.29, 1),
                       color=(1, 1, 1, 1), font_size="17sp")
            b.bind(on_release=lambda inst, idx=i, target=cards, btns=buttons:
                   self.open_card_picker(target, idx, btns))
            row.add_widget(b)
            buttons.append(b)
        box.add_widget(row)
        parent.add_widget(box)
        return buttons

    def open_card_picker(self, target, index, buttons):
        popup_box = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(6))
        title = Label(text="Выбери достоинство и масть", size_hint_y=None, height=dp(32))
        popup_box.add_widget(title)
        ranks = GridLayout(cols=7, spacing=dp(4), size_hint_y=None, height=dp(190))
        suits = [("♣", "c"), ("♦", "d"), ("♥", "h"), ("♠", "s")]
        chosen_rank = {"value": "A"}
        for r in reversed(RANKS):
            rb = Button(text=r, background_normal="", background_color=(0.12, 0.2, 0.31, 1))
            rb.bind(on_release=lambda inst, val=r: chosen_rank.update(value=val))
            ranks.add_widget(rb)
        popup_box.add_widget(ranks)
        suit_grid = GridLayout(cols=4, spacing=dp(5), size_hint_y=None, height=dp(58))
        holder = {}
        popup = Popup(title="Выбор карты", content=popup_box, size_hint=(0.94, 0.52))
        for symbol, suit in suits:
            sb = Button(text=symbol, font_size="25sp", background_normal="",
                        background_color=(0.12, 0.2, 0.31, 1))
            def choose(instance, s=suit):
                card = chosen_rank["value"] + s
                all_used = set(self.hero_cards + self.board_cards)
                slot = min(index, len(target))
                old = target[slot] if slot < len(target) else None
                if old:
                    all_used.discard(old)
                if card in all_used:
                    title.text = "Эта карта уже выбрана!"
                    return
                if slot < len(target):
                    target[slot] = card
                else:
                    target.append(card)
                buttons[slot].text = card
                popup.dismiss()
            sb.bind(on_release=choose)
            suit_grid.add_widget(sb)
        popup_box.add_widget(suit_grid)
        clear_btn = Button(text="Очистить слот", size_hint_y=None, height=dp(42),
                           background_normal="", background_color=(0.35, 0.12, 0.15, 1))
        def clear_slot(*_):
            if index < len(target):
                target.pop(index)
                for j, b in enumerate(buttons):
                    b.text = target[j] if j < len(target) else "+"
            popup.dismiss()
        clear_btn.bind(on_release=clear_slot)
        popup_box.add_widget(clear_btn)
        popup.open()

    def field(self, parent, caption, default):
        box = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(66), spacing=dp(2))
        box.add_widget(Label(text=caption, size_hint_y=None, height=dp(24),
                             halign="left", color=(0.75, 0.83, 0.94, 1)))
        inp = TextInput(text=default, multiline=False, size_hint_y=None, height=dp(40),
                        background_color=(0.09, 0.13, 0.2, 1), foreground_color=(1, 1, 1, 1),
                        cursor_color=(0.3, 0.7, 1, 1), padding=(dp(9), dp(8)))
        box.add_widget(inp)
        parent.add_widget(box)
        return inp

    def spinner(self, parent, caption, values, default):
        box = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(66), spacing=dp(2))
        box.add_widget(Label(text=caption, size_hint_y=None, height=dp(24),
                             halign="left", color=(0.75, 0.83, 0.94, 1)))
        sp = Spinner(text=default, values=values, size_hint_y=None, height=dp(40),
                     background_normal="", background_color=(0.09, 0.18, 0.29, 1),
                     color=(1, 1, 1, 1))
        box.add_widget(sp)
        parent.add_widget(box)
        return sp

    def restore_settings(self):
        data = load_settings()
        for key, widget in (("pot", self.pot), ("call", self.call),
                            ("stack", self.stack), ("blinds", self.blinds),
                            ("ante", self.ante)):
            if key in data:
                widget.text = str(data[key])
        if data.get("position") in self.position.values:
            self.position.text = data["position"]
        if data.get("villain_position") in self.villain_position.values:
            self.villain_position.text = data["villain_position"]

    def show_range(self, *_):
        pos = self.position.text
        self.result.text = (
            f"[b]Открытие из {pos}[/b]\\n{RANGES[pos]}\\n\\n"
            "Учебный диапазон для MTT 8-max, не точная GTO-таблица. "
            "Учитывай стек, анте, оппонентов и действия до тебя."
        )

    def show_push_fold(self, *_):
        try:
            stack = float(self.stack.text.replace(",", "."))
            pos = self.position.text
            if stack <= 5:
                advice = "Очень короткий стек: часто рассматриваем push/fold. Диапазон зависит от позиции и анте."
            elif stack <= 10:
                advice = "Короткий стек: изучай push/fold, но не выставляйся автоматически любой рукой."
            elif stack <= 15:
                advice = "Пограничная зона: решение между небольшим рейзом и пушем зависит от ситуации."
            else:
                advice = "При таком стеке обычно важнее open-raise, 3-bet и постфлоп."
            self.result.text = (
                f"[b]PUSH / FOLD | {pos} | {stack:g} BB[/b]\\n{advice}\\n\\n"
                "Это ориентир, а не команда на выставление. Для точных решений нужны "
                "число игроков, анте, выплаты и диапазоны колла."
            )
        except Exception as e:
            self.result.text = "[color=ff7777]Ошибка: " + str(e) + "[/color]"

    def analyze(self, *_):
        try:
            hero = list(self.hero_cards)
            board = list(self.board_cards)
            if len(hero) != 2:
                raise ValueError("Выбери две свои карты.")
            if len(board) not in (0, 3, 4, 5):
                raise ValueError("На борде должно быть 0, 3, 4 или 5 карт.")
            if len(set(hero + board)) != len(hero) + len(board):
                raise ValueError("Карты героя и борда не должны повторяться.")
            pot = float(self.pot.text.replace(",", "."))
            call = float(self.call.text.replace(",", "."))
            stack = float(self.stack.text.replace(",", "."))
            ante = float(self.ante.text.replace(",", "."))
            if min(pot, call, stack, ante) < 0:
                raise ValueError("Числа не могут быть отрицательными.")
            sims = int(self.sims.text)
            vpos = self.villain_position.text
            vrange = expand_range(RANGES[vpos])
            eq, combo_count = equity(hero, board, vrange, sims)
            notation, preflop = preflop_hint(hero, self.position.text, stack)
            save_settings({
                "pot": self.pot.text, "call": self.call.text, "stack": self.stack.text,
                "blinds": self.blinds.text, "ante": self.ante.text,
                "position": self.position.text, "villain_position": self.villain_position.text
            })
            pot_odds = call / (pot + call) if pot + call > 0 else 0
            edge = eq - pot_odds
            if call == 0:
                advice = "Можно чекнуть или поставить. Смотри на текстуру борда и диапазоны."
            elif edge >= 0.08:
                advice = "По эквити колл выглядит прибыльным. Рассмотри также рейз, если есть вэлью."
            elif edge >= 0:
                advice = "Пограничный колл. Учитывай позицию, будущие улицы и размер ставки."
            else:
                advice = "По базовому расчёту колл невыгоден. Фолд чаще будет разумным."
            if stack <= call:
                advice += " Внимание: колл почти или полностью выставляет стек."
            text = (
                f"[b]Эквити против {vpos}: {eq*100:.1f}%[/b]\n"
                f"Комбинаций диапазона доступно: {combo_count}\n"
                f"Pot Odds: {pot_odds*100:.1f}%\n"
                f"Преимущество эквити над Pot Odds: {edge*100:+.1f} п.п.\n"
                f"Твоя позиция: {self.position.text} | Стек: {stack:g} BB\n\n"
                f"[b]Подсказка:[/b] {advice}\n\n"
                f"[i]Расчёт Монте-Карло: {sims} симуляций. Это оценка, а не гарантия.[/i]"
            )
            self.result.text = text
            save_history({
                "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "hero": hero, "board": board, "position": self.position.text,
                "villain": vpos, "equity": round(eq, 4),
                "pot_odds": round(pot_odds, 4), "advice": advice
            })
        except Exception as e:
            self.result.text = "[color=ff7777][b]Ошибка:[/b] " + str(e) + "[/color]"

    def show_history(self, *_):
        data = load_history()
        if not data:
            self.result.text = "История пока пустая. Сначала рассчитай раздачу."
            return
        lines = ["[b]Последние раздачи[/b]"]
        for item in reversed(data[-10:]):
            lines.append(
                f"{item.get('date','')} | {' '.join(item.get('hero',[]))} "
                f"| {item.get('position','')} vs {item.get('villain','')} "
                f"| эквити {item.get('equity',0)*100:.1f}%"
            )
        self.result.text = "\n".join(lines)

if __name__ == "__main__":
    NorthPokerApp().run()
